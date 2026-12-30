"""Decentralization Report API.

Serves the computed report as JSON for explorers to embed. Read-only, CORS-open,
versioned under /v1.

Reads go through the persistent store (CONCEPT §5.1), not a rebuild-per-request:

  * a SEALED epoch is served straight from disk — immutable, no RPC call, and
    available for *any* epoch we ever computed, not just the last snapshot;
  * the LIVE (current) epoch is refreshed from the RPC when the stored copy is
    older than QDR_LIVE_MAX_AGE seconds, so the running epoch is always current
    without hammering the RPC once per request.

If the store is empty (fresh install) and the RPC is unreachable, the bundled
an empty store answers 503 rather than serving example figures, so nothing this
API returns is ever anything but measured.

Run:
    pip install -r requirements.txt
    uvicorn api.server:app --reload --port 8000

Then e.g. GET http://localhost:8000/v1/report/latest
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path

try:
    from fastapi import FastAPI, HTTPException, Query, Request
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
    from fastapi.staticfiles import StaticFiles
except ImportError as e:  # pragma: no cover
    raise SystemExit("Install deps first: pip install -r requirements.txt") from e

from qdr import __version__ as QDR_VERSION
from qdr import pipeline
from qdr.client import CachedClient, QubicRPCError
from qdr.clustering import load_registry
from qdr.store import STATUS_SEALED, Store

ROOT = Path(__file__).resolve().parent.parent
# Defined here rather than next to the static mount below: the "/" and icon
# routes near the top of the file serve files out of it too.
DASHBOARD_DIR = ROOT / "dashboard"

# How stale the live epoch may get before a request triggers a recompute.
LIVE_MAX_AGE_S = int(os.environ.get("QDR_LIVE_MAX_AGE", "300"))

# An epoch is a week (Wednesday 12:00 UTC to Wednesday 12:00 UTC, see
# qdr.dating.epoch_start), but its tick COUNT varies a lot (1.08M-2.29M over epochs
# 223-229). The expected tick count is context only; this constant is its fallback.
TYPICAL_EPOCH_TICKS = int(os.environ.get("QDR_EPOCH_TICKS", "1400000"))

app = FastAPI(
    title="Qubic Decentralization Report API",
    version=QDR_VERSION,
    description=(
        "Read-only JSON API measuring how decentralized Qubic's 676 Computors are.\n\n"
        "CORS is open, everything is versioned under `/v1`, and every response names its "
        "inputs so consumers can show provenance.\n\n"
        "**History is persistent.** Closed epochs are sealed and served from the store; "
        "the current epoch is recomputed live. Each response carries `status` "
        "(`sealed` / `partial` / `live`), `computed_at` and `code_version`.\n\n"
        "**On-chain linkage is the primary attribution layer** — `unattributed` means the "
        "ledger showed no link, not that no self-report exists. See `linkage_coverage` on "
        "every report for how much of the network is actually resolved.\n\n"
        "The reference dashboard is served at [`/dashboard/`](/dashboard/)."
    ),
    openapi_tags=[
        {"name": "report", "description": "Per-epoch decentralization reports and snapshots."},
        {"name": "metrics", "description": "Concentration indices over time, for charts."},
        {"name": "burn", "description": "Burned supply: the official total, and a per-day "
                                        "measurement counted from a Bob node's logs."},
        {"name": "price", "description": "Market price, read once a minute from Qubic's own "
                                         "RPC. Stored as intervals — one row per price "
                                         "*change*, carrying how long it held and how many "
                                         "readings confirm it — so a series must be drawn as "
                                         "steps. No trading volume: the RPC publishes none, "
                                         "and sourcing it from an exchange would breach "
                                         "their terms."},
        {"name": "ticks", "description": "Every tick as it is produced, relayed from a Bob "
                                         "node and condensed: leader, transactions, burns, "
                                         "mining solutions, contract calls. Live only — "
                                         "nothing here is stored."},
        {"name": "service", "description": "Index, health and store status."},
    ],
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

_store: Store | None = None


def get_store() -> Store:
    """Lazily open the store; one connection for the process (WAL, thread-safe)."""
    global _store
    if _store is None:
        _store = Store()
    return _store


def get_client() -> CachedClient | None:
    """An RPC client, or None when the network is unavailable.

    Returning None (instead of raising) is what lets every endpoint degrade to
    store-only mode cleanly.
    """
    try:
        return CachedClient()
    except Exception:
        return None


# There is deliberately no sample fallback. Example figures that are shaped like
# real ones are indistinguishable from measurements once rendered, and this report
# is read as a statement about the network. An empty store is a normal state (a
# fresh deployment, before the ingest worker's first pass) and is reported as such:
# 503 with a reason, so the dashboard can say "building" instead of showing numbers
# nobody measured.
def _no_data(what: str) -> HTTPException:
    return HTTPException(
        status_code=503,
        detail=(f"no {what} yet — the store is still being filled. "
                "Run scripts/ingest.py (the ingest service does this automatically)."),
    )


@app.on_event("startup")
def _warm_mining():
    """Start the first node read now, so the first visitor does not wait for it."""
    with _mining_lock:
        _start_mining_read()


@app.on_event("shutdown")
def _close_store() -> None:
    global _store
    if _store is not None:
        _store.close()
        _store = None


# A link crawler reads the body it is given and does not reliably follow a
# redirect. "/" answered 307 with an empty body, so a shared report.qubic.tools
# previewed as a naked link on X while /dashboard/ previewed correctly.
#
# Serving the dashboard's own index at "/" fixes that without a second copy of
# the meta tags: it is the same file, and its og:url points at /dashboard/, so
# the canonical address stays one URL. Browsers still get the redirect, because
# the dashboard's relative asset paths (./theme.css) only resolve under
# /dashboard/ — a human served index.html at "/" would see an unstyled page.
#
# The crawlers are matched by User-Agent. That is a weak signal in general, but
# the failure mode here is harmless in both directions: an unrecognised crawler
# gets today's behaviour, and a human misread as a crawler gets a page whose
# markup is correct and whose stylesheet 404s on one request.
_CRAWLERS = (
    "twitterbot", "facebookexternalhit", "telegrambot", "discordbot", "slackbot",
    "whatsapp", "linkedinbot", "mastodon", "embedly", "redditbot", "skypeuripreview",
    "bingbot", "googlebot", "applebot", "pinterest", "vkshare", "opengraph",
)


@app.get("/", include_in_schema=False)
def root(request: Request):
    ua = request.headers.get("user-agent", "").lower()
    if any(bot in ua for bot in _CRAWLERS):
        page = DASHBOARD_DIR / "index.html"
        if page.exists():
            return FileResponse(page, media_type="text/html")
    # convenience: send humans to the bundled dashboard, which will fetch the API
    return RedirectResponse(url="/dashboard/")


# The share card lives on the dashboard pages, but people paste the bare domain.
# A 307 with an empty body is all a link crawler got from "/", and an empty body
# has no meta tags — so X, Telegram and Discord rendered report.qubic.tools as a
# naked link while /dashboard/ previewed correctly. These three paths are what
# crawlers ask for before the page itself, and answering them from the root
# means the card works whichever form of the URL someone shares.
#
# They are aliases, not copies: each returns the same file the dashboard serves.
@app.get("/favicon.ico", include_in_schema=False)
@app.get("/apple-touch-icon.png", include_in_schema=False)
@app.get("/manifest.webmanifest", include_in_schema=False)
def _root_icon(request: Request):
    name = request.url.path.lstrip("/")
    asset = DASHBOARD_DIR / "assets" / name
    if not asset.exists():
        raise HTTPException(status_code=404, detail=f"{name} is not built; run scripts/build_icons.py")
    return FileResponse(asset)


@app.get("/how-it-works", include_in_schema=False)
def how_it_works():
    """Clean URL for the generated concept page (built by scripts/build_how_it_works.py)."""
    page = DASHBOARD_DIR / "how-it-works.html"
    if not page.exists():
        raise HTTPException(
            status_code=404,
            detail="how-it-works.html has not been generated; "
                   "run: python scripts/build_how_it_works.py",
        )
    return FileResponse(page, media_type="text/html")


@app.get("/api", tags=["service"], summary="Endpoint index")
def api_index():
    return {
        "service": "Qubic Decentralization Report API",
        "version": app.version,
        "endpoints": [
            "/v1/report/latest",
            "/v1/report/{epoch}",
            "/v1/report/{epoch}/versions",
            "/v1/clusters/{epoch}",
            "/v1/epochs",
            "/v1/metrics/timeseries",
            "/v1/burn/latest",
            "/v1/burn/series",
            "/v1/burn/contracts",
            "/v1/burn/coverage",
            "/v1/report/{epoch}/snapshot.json",
            "/v1/dashboard-data",
            "/v1/store",
            "/v1/pulse",
            # The page that consumes this is deliberately unlisted; the data behind
            # it is not secret, so the endpoint is indexed like any other.
            "/v1/mining",
            "/v1/mining/series",
            "/v1/btc",
            "/v1/btc/summary",
            "/v1/btc/overview",
            "/v1/ticks/stream",
            "/v1/ticks/recent",
            "/v1/ticks/{tick}",
            "/v1/price/latest",
            "/v1/price/now",
            "/v1/price/series",
            "/v1/price/change",
            "/v1/price/at",
            "/v1/price/average",
            "/v1/price/trendlines",
            "/v1/price/days",
            "/v1/price/coverage",
            "/v1/price/epochs",
            "/health",
        ],
        "dashboard": "/dashboard/",
        "how_it_works": "/how-it-works",
        "docs": "/docs",
    }


@app.get("/health", tags=["service"], summary="Liveness probe")
def health():
    """Liveness probe for Docker/orchestrators. Deliberately does no RPC call —
    it answers whether the process serves, not whether upstream data is fresh.

    A store that cannot be read is reported as such. This used to swallow the
    exception and answer `stored_reports: 0`, which is what an empty store on a
    fresh deployment also looks like — so a read-only volume was indistinguishable
    from "the backfill has not finished yet", and the dashboard showed its
    "building" notice for a deployment that was never going to fill.
    """
    store_error = None
    stored = 0
    degraded_store = False
    try:
        store = get_store()
        stored = store.report_count()
        degraded_store = getattr(store, "is_degraded", False)
    except Exception as e:                      # noqa: BLE001 - reported, not raised
        store_error = f"{type(e).__name__}: {e}"
    ok = store_error is None and not degraded_store
    body = {"status": "ok" if ok else "degraded",
            "version": app.version,
            "stored_reports": stored}
    if store_error:
        body["store_error"] = store_error
    if degraded_store:
        # Serving from a throwaway path is not a healthy state, even though every
        # endpoint answers: history dies on restart. Say so where orchestrators look.
        body["store_error"] = ("data volume unusable; running on a temporary "
                               "in-container store — see /v1/diagnostics")
    return body


def _probe_store() -> dict:
    """What the store can tell us, or why it cannot."""
    try:
        store = get_store()
    except Exception as e:                      # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    out: dict = {"ok": True}
    if getattr(store, "is_degraded", False):
        out["degraded"] = True
        out["configured_path"] = str(store.configured_path)
        out["actual_path"] = str(store.path)
        out["degraded_reason"] = store.degraded_reason
    try:
        out["stats"] = store.stats()
    except Exception as e:                      # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}",
                "db": str(getattr(store, "path", "?"))}
    try:
        out["epochs"] = store.list_epochs(limit=30)
    except Exception as e:                      # noqa: BLE001
        out["epochs_error"] = f"{type(e).__name__}: {e}"
    return out


def _probe_writable() -> dict:
    """Can the ingest actually write? A read-only volume is the failure that
    looks exactly like an empty one from the outside."""
    data_dir = Path(os.environ.get("DATA_DIR", "/data"))
    probe = data_dir / ".write-probe"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return {"ok": True, "path": str(data_dir)}
    except Exception as e:                      # noqa: BLE001
        return {"ok": False, "path": str(data_dir),
                "error": f"{type(e).__name__}: {e}"}


def _probe_rpc() -> dict:
    """Can this host reach the RPC the report is built from?

    Deliberately a plain one-shot request rather than the ingest's client: that
    one retries five times with a backoff, which is right for an ingest riding
    out a blip and wrong here — a diagnostics page must answer fastest exactly
    when the network is the thing that is broken.
    """
    base = os.environ.get("QUBIC_RPC_BASE", "https://rpc.qubic.org").rstrip("/")
    try:
        import requests
        r = requests.get(f"{base}/v1/tick-info", timeout=5)
        r.raise_for_status()
        tick = (r.json() or {}).get("tickInfo", {})
        return {"ok": True, "base": base,
                "epoch": tick.get("epoch"), "tick": tick.get("tick")}
    except Exception as e:                      # noqa: BLE001
        return {"ok": False, "base": base, "error": f"{type(e).__name__}: {e}"}


@app.get("/v1/diagnostics", tags=["service"], summary="Why is the report empty?")
def diagnostics():
    """One call that answers "is it building, or is it broken?".

    The dashboard shows the same "still building" notice whether the ingest is
    mid-backfill or cannot write at all, and from a browser there is no way to
    tell those apart. This checks the three things that actually differ: can the
    store be read, can the volume be written, and is the RPC reachable.
    """
    store = _probe_store()
    writable = _probe_writable()
    rpc = _probe_rpc()

    stats = store.get("stats") or {}
    sealed = stats.get("sealed", 0)
    problems: list[str] = []
    if store.get("degraded"):
        problems.append(
            "The configured data directory could not be used, so the store fell "
            f"back to {store['actual_path']} inside the container "
            f"({store['degraded_reason']}). The report works, but history is lost "
            "on every restart. The mounted volume needs to be writable by uid "
            "10001 — on the host: chown -R 10001:10001 the mounted directory."
        )
    if not store["ok"]:
        problems.append(
            "The store cannot be read. If this says 'readonly database' or "
            "'unable to open', the /data volume is not writable by the container "
            "user (uid 10001). A host bind mount needs 'chown -R 10001:10001'; "
            "a named volume gets this right by itself."
        )
    if not writable["ok"]:
        problems.append(
            "The data volume is not writable, so the ingest cannot store anything "
            "it fetches. Same fix as above: chown the mounted directory to uid 10001."
        )
    if not rpc["ok"]:
        problems.append(
            "The RPC is unreachable from this host, so there is nothing to ingest. "
            "Check outbound HTTPS and QUBIC_RPC_BASE."
        )
    if sealed == 0 and not _log_file().exists():
        # No sealed epoch AND no worker log: nothing is filling the store. On a
        # deployment that runs the image directly this used to be invisible —
        # the API is its own healthy service, and the ingest simply was not
        # there. QDR_ROLE=both (the default) runs it in this container.
        problems.append(
            "The ingest worker has not run: there is no worker log. Nothing is "
            "filling the store, so the report will stay empty indefinitely. This "
            "container runs the worker unless QDR_ROLE is set to 'api' — check "
            f"that variable (currently {os.environ.get('QDR_ROLE', 'both')!r})."
        )
    elif not problems and sealed == 0:
        problems.append(
            "No sealed epoch yet. The first backfill takes a few minutes; the "
            "report appears once at least one epoch is sealed."
        )

    return {
        "version": app.version,
        "healthy": not problems,
        "store": store,
        "writable": writable,
        "rpc": rpc,
        "problems": problems,
        "log": f"/v1/log  ({_LOG_FILE})",
    }


_LOG_FILE = Path(os.environ.get(
    "QDR_LOG_FILE", str(Path(os.environ.get("DATA_DIR", "/data")) / "worker.log")))
# The worker moves its log to the same fallback the store uses when DATA_DIR is
# unwritable. Reading only the configured path would hide the log in exactly the
# situation it is needed, so fall back the same way the writer did.
_LOG_FALLBACK = Path(tempfile.gettempdir()) / "qdr-fallback" / "worker.log"


def _log_file() -> Path:
    if _LOG_FILE.exists():
        return _LOG_FILE
    return _LOG_FALLBACK if _LOG_FALLBACK.exists() else _LOG_FILE


@app.get("/v1/log", tags=["service"], summary="Tail of the ingest worker log")
def worker_log(lines: int = Query(200, ge=1, le=2000)):
    """The ingest worker's own output, so an operator can see what it is doing
    without shell access to the host. The worker tees stdout here; `docker
    compose logs` remains the complete record."""
    log_file = _log_file()
    if not log_file.exists():
        return {"path": str(log_file), "exists": False, "lines": [],
                "note": ("No log yet. The ingest service writes this on start — "
                         "if it stays missing, that service is not running.")}
    try:
        text = log_file.read_text(encoding="utf-8", errors="replace")
    except Exception as e:                      # noqa: BLE001
        return {"path": str(log_file), "exists": True, "lines": [],
                "error": f"{type(e).__name__}: {e}"}
    tail = text.splitlines()[-lines:]
    return {"path": str(log_file), "exists": True,
            "mtime": int(log_file.stat().st_mtime), "lines": tail}


# The live pulse is cached for a few seconds: many dashboards may poll it, but
# the upstream only moves ~1.6 ticks/s, so re-fetching per request is pointless.
_pulse_cache: dict = {"at": 0.0, "data": None}
PULSE_TTL_S = float(os.environ.get("QDR_PULSE_TTL", "10"))


@app.get("/v1/pulse", tags=["service"], summary="Live state of the running epoch")
def pulse():
    """Fast-moving network state, for a live view that updates every few seconds.

    Deliberately separate from the report: ticks advance continuously, but the
    computor list, revenue and clustering only change at an epoch boundary
    (weekly, Wednesday 12:00 UTC). Poll this often; poll `/v1/report/latest` slowly.

    `epoch_progress` is 0..1 through the current epoch by wall clock — an epoch is
    a week, not a tick count — and `epoch_ends_at` is the nominal end (unix s).
    """
    import time as _t
    now = _t.time()
    if _pulse_cache["data"] and now - _pulse_cache["at"] < PULSE_TTL_S:
        return _pulse_cache["data"]

    client = get_client()
    if client is None:
        raise HTTPException(status_code=503, detail="RPC unreachable")
    try:
        data = client.network_pulse()
    except Exception as e:
        # serve the last good pulse rather than failing a polling dashboard
        if _pulse_cache["data"]:
            stale = dict(_pulse_cache["data"])
            stale["stale"] = True
            return stale
        raise HTTPException(status_code=503, detail=f"pulse unavailable: {e}")

    from qdr import dating
    data["epoch_progress"] = round(dating.epoch_progress(data["epoch"], now), 4)
    data["epoch_ends_at"] = dating.epoch_start(data["epoch"] + 1)
    data["served_at"] = int(now)
    _pulse_cache.update(at=now, data=data)
    return data


# Mining state is read from a Qubic node's peer port, not the RPC, and those are
# other people's nodes. A TTL well above the page's poll interval keeps many viewers
# collapsed into one query every MINING_TTL_S, however many browsers are watching.
#
# A read can take a minute or more while nodes are silent (each silent question costs
# its full timeout), so no visitor waits for it: one background thread reads, and until
# it is done everybody gets the last state. `job` in the cache is the running read.
_mining_cache: dict = {"at": 0.0, "data": None, "prev_count": None, "prev_at": 0.0}
MINING_TTL_S = float(os.environ.get("QDR_MINING_TTL", "30"))
# How long a request waits for a running read before it takes the last state instead.
MINING_WAIT_S = 2.0
# ... and how long when there is no last state yet (right after a start).
MINING_FIRST_WAIT_S = 20.0
# From this age on the last state is marked as `stale`. Well above one normal round
# (the TTL, a slow read and a page's poll interval).
MINING_STALE_S = 180.0
_mining_lock = threading.Lock()


@app.get("/v1/mining", tags=["service"], summary="Live ant-colony mining state from a node")
def mining():
    """What the mining algorithm is doing right now, straight off a Qubic node.

    None of this exists on the public RPC: the ant-colony queries live on the
    peer-to-peer port (21841). Every read used here is unsigned and public.

    Since epoch 240 the task is the live BTC feed (qdr/antask.py): `task` says
    how far it has grown (`shift_limit`) and whether its targets hash to the
    node's `dataHash`. The hour-by-hour view is /v1/btc.

    `next_refresh_in` tells the page when this server will actually go back to a
    node, so a live view can count down to real new data instead of polling blind.
    """
    out = dict(_mining_bundle())
    out.pop("btc", None)
    return out


def _start_mining_read() -> tuple[dict, dict]:
    """The cache and its running node read; starts one if none runs. Hold _mining_lock."""
    cache = _mining_cache
    job = cache.get("job")
    if job is None:
        job = {"done": threading.Event(), "error": None}
        threading.Thread(target=_run_mining_read, args=(cache, job),
                         name="mining-read", daemon=True).start()
        cache["job"] = job
    return cache, job


def _run_mining_read(cache: dict, job: dict) -> None:
    """One node read into the cache. A failed one leaves the last state in place."""
    try:
        _read_mining(cache)
    except Exception as e:
        job["error"] = e
    finally:
        with _mining_lock:
            cache["job"] = None
        job["done"].set()


def _mining_bundle() -> dict:
    """The cached node read behind /v1/mining and /v1/btc, refreshed every MINING_TTL_S.

    Never waits long for a node: see the note at _mining_cache.
    """
    import time as _t
    with _mining_lock:
        cache = _mining_cache
        had = cache["data"]
        if had and _t.time() - cache["at"] < MINING_TTL_S:
            job = None
        else:
            cache, job = _start_mining_read()
    if job is not None:
        job["done"].wait(MINING_WAIT_S if had else MINING_FIRST_WAIT_S)

    with _mining_lock:
        data, at = cache["data"], cache["at"]
    if not data:
        why = (job or {}).get("error") or "the first reading is still running"
        raise HTTPException(status_code=503, detail=f"mining state unavailable: {why}")
    out = dict(data)
    age = _t.time() - at
    if age < MINING_TTL_S:
        out["next_refresh_in"] = max(0, round(MINING_TTL_S - age))
        return out
    # The last state, while the read is still running or because it failed.
    out["next_refresh_in"] = 5
    if age > MINING_STALE_S or (job or {}).get("error"):
        out["stale"] = True
    return out


def _read_mining(cache: dict) -> None:
    """Ask the nodes and put the result into `cache`. Runs in the background thread."""
    import time as _t
    from qdr import antnode
    data = antnode.collect()
    # When the read ended, not when it began: a read slower than the TTL would
    # otherwise be out of date the moment it arrives.
    now = _t.time()

    # The progress bar runs on the wall clock: an epoch is a week (Wednesday 12:00
    # UTC to Wednesday 12:00 UTC), while its tick count varies a lot. The expected
    # tick count stays in the payload as context only; it comes from the RPC, not
    # the node, and a missing value costs nothing but that context.
    ep_no = (data.get("epoch") or {}).get("epoch")
    if data.get("status") == "live" and ep_no:
        from qdr import dating
        data["epoch"]["progress"] = round(dating.epoch_progress(int(ep_no), now), 4)
        data["epoch"]["ends_at"] = dating.epoch_start(int(ep_no) + 1)
    if data.get("status") == "live":
        expected = TYPICAL_EPOCH_TICKS
        client = get_client()
        if client is not None:
            try:
                expected = client._expected_epoch_ticks(TYPICAL_EPOCH_TICKS)
            except Exception:
                pass
        data.setdefault("epoch", {})["expected_ticks"] = expected

    # Growth rate, measured rather than assumed. Preferably from the stored
    # samples: that is a trend over ~15 minutes and it is right immediately after
    # a restart, whereas the in-process pair below is a single 30s interval that
    # starts empty on every deploy. The pair is kept as the fallback for when the
    # ingest worker is not running (a plain `docker run` of the API alone).
    count = (data.get("colony") or {}).get("solution_count")
    epoch_no = (data.get("epoch") or {}).get("epoch")
    if data.get("status") == "live" and count is not None:
        rate = None
        if epoch_no:
            try:
                rate = pipeline.mining_growth(get_store(), int(epoch_no))
            except Exception:
                rate = None
        if rate is not None:
            data["colony"]["delta_per_min"] = rate
            data["colony"]["delta_source"] = "stored"
        else:
            prev, prev_at = cache["prev_count"], cache["prev_at"]
            if prev is not None and count >= prev and now > prev_at:
                elapsed_min = (now - prev_at) / 60.0
                if elapsed_min > 0:
                    data["colony"]["delta_per_min"] = round((count - prev) / elapsed_min, 1)
                    data["colony"]["delta_source"] = "live"
        cache.update(prev_count=count, prev_at=now)

    with _mining_lock:
        cache.update(at=now, data=data)


# -- BTC feed ----------------------------------------------------------------
# The hours the ant colony is graded on, and the colony's call for each
# (docs/CONCEPT_BTC_PREDICTION.de.md). Live part from the same cached node read
# as /v1/mining; calls, verdicts and the record of earlier hours from the store,
# which the ingest worker fills (qdr/colony.py rebuilds the networks). Direction
# only: no price leaves this server (tests/test_btc.py pins that).
@app.get("/v1/btc", tags=["service"], summary="The live BTC hours, the colony's calls and their hit rate")
def btc(compact: bool = Query(False, description="Only the epoch's live hours, the current call "
                                                  "and the headline rates -- for the ticks "
                                                  "terminal's one-line summary.")):
    """Hourly BTC direction as the network's task holds it, and how the colony called it.

    `hours` ends with the epoch's live hours (`live: true`), stored on-chain
    through the Price oracle since the epoch began, each with the colony's `call`
    and `hit` when one was recorded; before them, the last hours of the year-long
    first frame. `call` is the colony's call for the hour still to come: the
    output of the best network, rebuilt from public data and checked against the
    error the node logged, written down before the hour existed. Until there is
    one it says why. `stats` are hit rates over the last 6 and 24 hours, per day
    and per epoch, each beside what "always up" and "same as the hour before"
    would have scored on the same hours. `record` is every live hour kept.

    Since v0.17.0 two rules call every hour (docs/CONCEPT_BTC_RANKING.de.md):
    "accuracy" -- the rebuilt network with the best record on the recent hours
    it could not have known -- and "score" -- the best-score network. `call`,
    the hours and the rates follow the accuracy rule where it has a call;
    `call.rules` shows both, `call.selection` the ranking, `stats.rules` both
    rates on the same hours. A "?" call is an abstention: `hit` stays null.
    `call.selection.board` is the best computors: one row per rebuilt identity
    (its best network), with its verdict per hour of the window in `strip`
    ("1" hit, "0" miss, "?" abstention, "." not counted) and the 95 % interval
    of its hit rate (`wilson`, `wilson_high`); `hours` and `always_up` are the
    window's hours and what always calling up scored on them; `ahead` per row is
    its call for the hour under way and the next one (null past the 168 slots).

    `prediction` is the network's own phase since v1.314.0 (epoch 241): in
    `training` until enough computors have qualified (226 in v1.314.0, the first
    one since v1.315.0, epoch 242), then `prediction`, when the core counts each
    identity's hits itself (core doc 2.4a).

    `official` is that count, read from the nodes after every deadline
    (message 84 for every computor and every candidate that published a
    solution) and set beside ours, never mixed in. The core's deadline is the
    node's `deadline_s` before the hour ends: 9 minutes into the hour in epoch
    242, its start from epoch 243 (v1.316.0); ours is fixed before that.
    `ranking` is the core's computor ranking now, `hours` every closed hour with
    the computors' vote, the answer of the core's #1 (once one has 50 correct
    hours) and `leader24` -- the identity, computor or candidate, with the most
    correct hours over the last 24 counted hours (our reading of CFB's
    announcement of 2026-12-06; the core does not compute it). `stats` has each
    and ours on the same hours, `check` how many identities' counters the
    rebuild reproduces (docs/CONCEPT_BTC_RANKING.md sections 12 and 14).

    `standstill: true` marks an hour the network stood still through (its price
    was stored in a burst after the restart); it counts in no rate or window
    here (CFB, 2026-12-26). `official.standstill` lists the epoch's; the core's
    own `ranking` still contains them.

    `tracker` is the computors' warning signs (docs/CONCEPT_BTC_TRACKER.md),
    read from the PRED_ANS logs after every hour: per computor its hit rates over
    the last 24, 48 and 100 counted hours, the error of the network answering
    now, its best error now and 24 hours ago, its solutions in the last 24 hours
    and the new networks seen with how many answered the open hours as before,
    with `flags` (`weak_net`: answering with more errors than a candidate may,
    `no_new_24h`, `resent`); for the whole network `fresh` (hit rate of answers
    from a solution in the hour before the deadline, 1-23 hours and 24+ hours
    before) and `streak` (do the best 1 % of the last X hours get the next hour
    right?). Warning signs, never a verdict.
    """
    import time as _t

    store = get_store()
    now = int(_t.time())
    view = _btc_calls_view(store, now)
    record = None if compact else {"epochs": store.btc_epochs(),
                                   "hours": _with_calls(_with_change(store.btc_hours(limit=BTC_RECORD_HOURS)), view)}
    try:
        data = _mining_bundle()
    except HTTPException:
        data = None
    if not data or data.get("status") != "live":
        return {"status": "unavailable", "reason": (data or {}).get("reason") or "no node answered",
                "record": record, "call": _current_call(store, view, None),
                "stats": view["stats"] if not compact else _headline(view["stats"]),
                "official": None if compact else _official(store, view, None, now),
                "tracker": None if compact else _tracker(store)}
    task = data.get("task") or {}
    btc_part = data.get("btc") or {}
    hours = [h for h in btc_part.get("hours") or [] if h.get("live") or not compact]
    next_hour = (task.get("oracle") or {}).get("next_hour")
    return {
        "status": "live",
        "stale": bool(data.get("stale")),
        "fetched_at": data.get("fetched_at"),
        "next_refresh_in": data.get("next_refresh_in"),
        "epoch": data.get("epoch"),
        "node": {"ip": (data.get("node") or {}).get("ip")},
        "task": {k: task.get(k) for k in (
            "hash_verified", "data_hash", "source_ref", "window_width", "shift_limit",
            "shift_cap", "advance_threshold", "base_hour", "base_at", "anchor_tick")},
        "oracle": task.get("oracle"),
        "colony": data.get("colony"),
        # The core's own prediction phase (v1.314.0+, message 82): training or
        # prediction, and how many computors have qualified. None before epoch
        # 241 or when no node answered.
        "prediction": data.get("prediction"),
        "hours": _with_calls(hours, view),
        "call": _current_call(store, view, next_hour),
        "stats": _headline(view["stats"]) if compact else view["stats"],
        "record": record,
        # The core's official count beside ours (qdr/prediction.py): its
        # ranking, each closed hour's leader answer and computor vote, rates.
        "official": None if compact else _official(store, view, next_hour, now),
        # The computors' warning signs (qdr/tracker.py), computed by the worker.
        "tracker": None if compact else _tracker(store),
        "price_source": antask_price_source(),
    }


_official_cache: dict = {}
_official_lock = threading.Lock()      # one rebuild at a time; the others wait for it


def _official(store, view: dict, next_hour, now: int) -> Optional[dict]:
    """The core's own count (v1.314.0+), rebuilt from the stored message-84
    reads; cached until a new read, a new hour or a minute has passed."""
    from qdr import prediction

    rd = store.prediction_read()
    if rd is None:
        return None
    hours = store.btc_hours(epoch=int(rd["epoch"]))
    key = (rd["read_at"], len(hours), next_hour, len(view["by_hour"]))
    with _official_lock:
        hit = _official_cache.get("v")
        if hit and hit[0] == key and now - hit[1] < 60:
            return hit[2]
        try:
            out = prediction.view(store, hours, view["by_hour"], int(next_hour) if next_hour else None, now)
        except Exception as e:      # never let the official count take the page down
            out = {"error": str(e)[:200]}
        _official_cache["v"] = (key, now, out)
        return out


@app.get("/v1/btc/summary", tags=["service"], summary="The colony's BTC calls in a few lines")
def btc_summary():
    """Everything a small screen needs, nothing more: the next hour and its call,
    the last twelve hours with direction, call and verdict, and the hit rates.

    Directions are words (`up`, `down`, `unsure`), times are unix seconds of the
    hour's start and end. Made for e-ink readers and widgets; CORS is open.
    """
    full = btc(compact=False)
    hours = [h for h in (full.get("hours") or []) if h.get("live")]
    word = {0: "down", 1: "up", 2: "unsure"}
    last = [{"from": h["at"] - 3600, "to": h["at"], "dir": "up" if h["up"] else "down",
             "price": h.get("price"), "change_pct": h.get("change_pct"),
             "call": word.get(h.get("call")) if h.get("call") is not None else None,
             "hit": h.get("hit")} for h in hours[-12:]]
    call = full.get("call") or {}
    nxt = None
    oracle = full.get("oracle") or {}
    if oracle.get("next_at"):
        run, up = call.get("running") or {}, call.get("upcoming") or {}
        nxt = {"from": oracle["next_at"] - 3600, "to": oracle["next_at"], "due_at": oracle.get("next_due_at"),
               "call": word.get(run.get("call")) if run else None,
               "upcoming": {"from": oracle["next_at"], "to": oracle["next_at"] + 3600,
                            "call": word.get(up.get("call")) if up else None}}
    stats = full.get("stats") or {}
    return {
        "status": full.get("status"),
        "epoch": (full.get("epoch") or {}).get("epoch"),
        "updated_at": full.get("fetched_at"),
        "next": nxt,
        "call_status": call.get("reason") if not call.get("available") else "available",
        "last": last,
        "rates": {k: stats.get(k) for k in ("h6", "h24", "today", "epoch")},
        "coin_toss": 0.5,
        "price_source": antask_price_source(),
    }


@app.get("/v1/btc/overview", tags=["service"], summary="BTC per hour, day, epoch or month, with the colony's hit rate")
def btc_overview(
    group: str = Query("day", pattern="^(hour|day|epoch|month)$",
                       description="hour: the hours of one UTC day; day, epoch, month: aggregates"),
    day: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$",
                               description="For group=hour: the UTC day (YYYY-MM-DD); default the latest"),
):
    """Every recorded live hour with the oracle's BTC price, its move, the
    colony's call and whether it hit -- by hour, or summed per UTC day, epoch
    or month. Calls count only if fixed before their hour began. Prices are
    Binance BTC/USDT as Qubic's Price oracle stored them on-chain
    (`price_source`); hours recorded before 2026-11-18 may have none."""
    import time as _t
    from qdr import antask

    store = get_store()
    now = int(_t.time())
    view = _btc_calls_view(store, now)
    hourly = []
    for h in _with_calls(_with_change(store.btc_hours()), view):
        start = antask.hour_at(h["hour"]) - 3600
        hourly.append({
            "hour": h["hour"], "from": start, "to": start + 3600, "epoch": h["epoch"],
            "day": _t_day(start), "month": _t_day(start)[:7],
            "prev_price": h.get("prev_price"), "price": h.get("price"),
            "change_pct": h.get("change_pct"), "up": bool(h["up"]), "call": h.get("call"), "hit": h.get("hit"),
            "standstill": bool(h.get("standstill")),
        })
    days = sorted({r["day"] for r in hourly})
    out = {"group": group, "days": days, "price_source": antask.PRICE_SOURCE, "coin_toss": 0.5}
    if group == "hour":
        d = day or (days[-1] if days else None)
        out["day"] = d
        out["rows"] = [r for r in hourly if r["day"] == d][::-1]
        return out
    key = {"day": "day", "epoch": "epoch", "month": "month"}[group]
    groups: dict = {}
    for r in hourly:
        groups.setdefault(r[key], []).append(r)
    by_hour = {r["hour"]: r for r in hourly}
    rows = []
    for k, rs in groups.items():
        prices = [r["price"] for r in rs if r["price"] is not None]
        before = by_hour.get(rs[0]["hour"] - 1)
        open_ = before["price"] if before and before["price"] is not None else (prices[0] if prices else None)
        close = prices[-1] if prices else None
        judged = [r for r in rs if r["hit"] is not None]
        hits = sum(1 for r in judged if r["hit"])
        rows.append({
            key: k, "from": rs[0]["from"], "to": rs[-1]["to"], "hours": len(rs),
            "ups": sum(1 for r in rs if r["up"]), "downs": sum(1 for r in rs if not r["up"]),
            "open": open_, "close": close, "high": max(prices) if prices else None,
            "low": min(prices) if prices else None,
            "change_pct": round((close / open_ - 1) * 100, 3) if open_ and close else None,
            "calls": len(judged), "hits": hits,
            "rate": round(hits / len(judged), 4) if judged else None,
        })
    out["rows"] = sorted(rows, key=lambda r: r["from"], reverse=True)
    return out


def antask_price_source() -> str:
    from qdr import antask
    return antask.PRICE_SOURCE


def _with_change(hours: list) -> list:
    """Stored hours with `prev_price` (the stored hour before's close, i.e. this
    hour's opening price) and `change_pct` against it, when both have a price."""
    out, prev = [], None
    for h in hours:
        row = dict(h)
        if (prev is not None and prev["hour"] == h["hour"] - 1 and prev.get("price")
                and h.get("price")):
            row["prev_price"] = prev["price"]
            row["change_pct"] = round((h["price"] / prev["price"] - 1) * 100, 3)
        out.append(row)
        prev = h
    return out


# Four epochs of live hours at most; an epoch adds up to 168.
BTC_RECORD_HOURS = 4 * 168
_COLONY_REASONS = {
    "no-replayer": "The replayer that rebuilds the colony's networks is not installed here.",
    "catching-up": "The best network's lineage is still being rebuilt; its first call follows.",
    "mismatch": "A rebuilt network did not reproduce the error the node logged, so no call is shown.",
    "no-solutions": "No accepted mining solution yet this epoch.",
    "bob-behind": "No Bob node has reached this epoch yet, so its solutions cannot be read; retried every minute.",
    "lineage-incomplete": "Part of the best network's lineage is missing from the logs.",
    "anchor-unavailable": "No node served the tick data a rebuild needs; retried every minute.",
    "replayer-failed": "The replayer stopped; see tracker_detail (exit code, CPU, memory limit).",
}


def _tracker(store) -> Optional[dict]:
    """The computors' warning signs (qdr/tracker.py) with the link directions
    of the colony's rebuilt networks (qdr/colony.py, CFB 2026-12-24) as `links`."""
    tracker = store.tracker_status()
    links = (store.colony_status() or {}).get("links")
    if links is None:
        return tracker
    return dict(tracker or {}, links=links)


def _btc_calls_view(store, now: int) -> dict:
    from qdr import antask, colony

    # Only calls fixed before their hour began count: the hour's move was not
    # under way yet. (Calls recorded mid-hour by v0.16.0-v0.16.4 are left out.)
    def in_time(rows):
        return [c for c in rows if int(c["made_at"]) < antask.hour_at(int(c["hour"])) - antask.HOUR_S]

    # Two rules, two records (docs/CONCEPT_BTC_RANKING.de.md): "score" -- the
    # best-score network, since v0.16.0 -- and "accuracy" -- the network that
    # predicted best, since v0.17.0 (CFB). The page's call and rates are the
    # accuracy rule's where it has a call, the score rule's before that.
    #
    # An hour the network stood still in counts nowhere, called or not (CFB,
    # 2026-12-26: "Exclude missing hours from any result").
    hours = store.btc_hours()
    gone = antask.standstill_hours(hours)

    def judged_calls(rows, rule):
        return {c["hour"]: dict(c, rule=rule, **({"hit": None, "abstained": False} if c["hour"] in gone else {}))
                for c in colony.judge(in_time(rows))}

    by_score = judged_calls(store.btc_calls(), "score")
    by_acc = judged_calls(store.btc_calls_accuracy(), "accuracy")
    by_hour = {**by_score, **by_acc}
    judged = [by_hour[h] for h in sorted(by_hour)]

    def block(cs):
        out = colony.rate(cs)
        out["baselines"] = colony.baselines(hours, cs)
        st = colony.streak(cs)
        # What a coin toss reaches by luck alone: with the same number of
        # calls, and over a whole epoch of 168 hours.
        st["coin_same"] = colony.run_chance(out["calls"], st["longest"]) if st["longest"] else None
        st["coin_epoch"] = colony.run_chance(168, st["longest"]) if st["longest"] else None
        out["streak"] = st
        return out

    def at(c):
        return antask.hour_at(c["hour"])

    days: dict = {}
    for c in judged:
        days.setdefault(_t_day(at(c) - 3600), []).append(c)
    epochs: dict = {}
    for c in judged:
        epochs.setdefault(int(c["epoch"]), []).append(c)
    latest_epoch = max(epochs) if epochs else None
    today = _t_day(now)
    stats = {
        "h6": block([c for c in judged if at(c) > now - 6 * 3600]),
        "h24": block([c for c in judged if at(c) > now - 24 * 3600]),
        "today": block(days.get(today, [])),
        "epoch": block(epochs.get(latest_epoch, [])) if latest_epoch else colony.rate([]),
        "days": [dict(block(v), day=k) for k, v in sorted(days.items())][-14:],
        "epochs": [dict(block(v), epoch=k) for k, v in sorted(epochs.items())],
        "coin_toss": 0.5,
        "rules": _rules_compared(by_score, by_acc),
    }
    return {"by_hour": by_hour, "by_score": by_score, "by_acc": by_acc, "stats": stats, "standstill": gone}


def _rules_compared(by_score: dict, by_acc: dict) -> Optional[dict]:
    """Score rule against accuracy rule, on exactly the same hours: those both
    called, since the accuracy rule's first call. `measured` and `fallback`
    split the accuracy rule's calls by whether a record chose the network."""
    from qdr import colony

    if not by_acc:
        return None
    both = sorted(h for h in by_acc if h in by_score)
    acc = [by_acc[h] for h in sorted(by_acc)]
    return {
        "since_hour": min(by_acc),
        "hours": len(both),
        "score": colony.rate([by_score[h] for h in both]),
        "accuracy": colony.rate([by_acc[h] for h in both]),
        "measured": colony.rate([c for c in acc if not c.get("fallback")]),
        "fallback": colony.rate([c for c in acc if c.get("fallback")]),
    }


def _t_day(ts: int) -> str:
    import datetime as _dt
    return _dt.datetime.fromtimestamp(int(ts), _dt.timezone.utc).strftime("%Y-%m-%d")


def _headline(stats: dict) -> dict:
    return {k: stats.get(k) for k in ("h6", "h24", "today", "epoch", "coin_toss")}


def _with_calls(hours: list, view: dict) -> list:
    """The hours with the colony's call and verdict. `standstill`: the network
    stood still through this hour, so it counts in no result."""
    from qdr import antask

    gone = view["standstill"] | antask.standstill_hours([h for h in hours if h.get("live", True)])
    out = []
    for h in hours:
        c = view["by_hour"].get(h["hour"])
        row = dict(h)
        if h["hour"] in gone:
            row["standstill"] = True
        if c is not None:
            row["call"] = int(c["call"])
            row["rule"] = c.get("rule")
            # Stored record rows are live hours by definition and carry no flag.
            # "?" is an abstention: no verdict (CFB, 2026-11-24).
            if row.get("live", True):
                if h["hour"] in gone:
                    row["hit"] = None
                elif int(c["call"]) == 2:
                    row["hit"], row["abstained"] = None, True
                else:
                    row["hit"] = int(c["call"]) == int(bool(h["up"]))
        out.append(row)
    return out


def _call_row(c: Optional[dict]) -> Optional[dict]:
    if c is None:
        return None
    out = {"hour": c["hour"], "call": int(c["call"]), "made_at": c["made_at"], "rule": c.get("rule"),
           "network": {"tick": c["net_tick"], "index": c["net_index"], "identity_key": c["pubkey"],
                       "error": c["net_error"], "shift": c["net_shift"]}}
    if c.get("rule") == "accuracy":
        out["fallback"] = bool(c.get("fallback"))
        if not c.get("fallback"):
            out["network"]["record"] = {"hits": c.get("net_hits"), "decided": c.get("net_decided"),
                                        "abstained": c.get("net_abstained")}
    return out


def _current_call(store, view: dict, next_hour) -> dict:
    """The colony's calls around now: `running` for the hour under way (judged
    when the oracle stores it), `upcoming` for the hour after (fixed before it
    begins). The top-level hour/call mirror `upcoming`, else `running`.
    While the lineage is still being rebuilt, `progress` says how far."""
    status = store.colony_status() or {}
    running = _call_row(view["by_hour"].get(int(next_hour))) if next_hour else None
    upcoming = _call_row(view["by_hour"].get(int(next_hour) + 1)) if next_hour else None
    progress = None
    if status.get("lineage"):
        left = max(0, int(status["lineage"]) - int(status.get("depth") or 0))
        progress = {"done": status.get("depth"), "total": status["lineage"],
                    "eta_s": round(left * float(status.get("walk_s") or 15.0))}
    c = upcoming or running
    # Both rules side by side, and how the accuracy rule chose (CFB, 2026-11-24).
    rules = {name: {"running": _call_row(src.get(int(next_hour))) if next_hour else None,
                    "upcoming": _call_row(src.get(int(next_hour) + 1)) if next_hour else None}
             for name, src in (("score", view["by_score"]), ("accuracy", view["by_acc"]))}
    selection = dict(status.get("selection") or {}, ranking=status.get("ranking") or [],
                     lines=status.get("lines") or [], board=status.get("board")) if status.get("selection") else None
    network = None
    if status.get("network"):
        n = status["network"]
        network = {"tick": n.get("tick"), "index": n.get("tx_index"), "identity_key": n.get("pubkey"),
                   "error": n.get("error"), "shift": n.get("shift")}
    if c is not None:
        return dict(c, available=True, running=running, upcoming=upcoming,
                    tracker=status.get("state"), progress=progress, rules=rules, selection=selection)
    state = status.get("state") or "no-tracker"
    return {"available": False, "reason": state,
            "detail": _COLONY_REASONS.get(state, "The ingest worker has not reported on the colony yet."),
            "network": network, "tracker_updated_at": status.get("updated_at"),
            "running": None, "upcoming": None, "progress": progress, "rules": rules, "selection": selection,
            "tracker_detail": {k: status.get(k) for k in ("detail", "replayer", "cpu_avx2", "memory_limit_mb")
                               if status.get(k) is not None} or None}


# The stored mining history. Sampling is the ingest worker's job; this only
# reads what it wrote, so the endpoint costs one indexed query and never a node
# call. Cached briefly because a new sample can only appear every 30s anyway.
_mining_series_cache: dict = {}
MINING_SERIES_TTL_S = float(os.environ.get("QDR_MINING_SERIES_TTL", "20"))

# Ceiling on points returned. An epoch at a 30s cadence holds ~12,700 samples;
# sending them all would cost a megabyte to draw a line a few hundred pixels
# wide, so the series is thinned server-side to this many evenly spaced points.
MINING_MAX_POINTS = 500


@app.get("/v1/mining/series", tags=["service"],
         summary="Stored history of live mining state")
def mining_series(
    epoch: int | None = Query(None, description="Which epoch. Omitted: the most "
                                                "recent one sampled."),
    points: int = Query(MINING_MAX_POINTS, ge=2, le=MINING_MAX_POINTS,
                        description="Maximum points to return; the series is "
                                    "thinned evenly to fit."),
    window: int | None = Query(None, ge=60,
                               description="Only the last N seconds, instead of "
                                           "the whole epoch."),
):
    """What the colony has been doing over the running epoch, as measured.

    Every point was sampled from a node — there is no interpolation and no
    back-fill before the first sample, because mining state is not replayable:
    a reading not taken cannot be reconstructed afterwards.

    Raw samples are kept for the last two epochs only. `epochs` carries the
    permanent one-row-per-epoch summary, which outlives that window.
    """
    import time as _t

    store = get_store()
    key = (epoch, points, window)
    hit = _mining_series_cache.get(key)
    now = _t.time()
    if hit and now - hit["at"] < MINING_SERIES_TTL_S:
        return hit["data"]

    target = epoch
    if target is None:
        latest = store.latest_mining_sample()
        if latest is None:
            raise _no_data("mining history")
        target = latest["epoch"]

    since = int(now) - window if window else None
    rows = store.mining_series(epoch=target, since=since)
    if not rows:
        raise _no_data("mining history")

    # Even thinning, with the last row always kept: the newest point is the one
    # the live poll will append to, and a gap there would show as a jump.
    total = len(rows)
    if total > points:
        step = total / float(points)
        picked = [rows[int(i * step)] for i in range(points)]
        if picked[-1]["at"] != rows[-1]["at"]:
            picked[-1] = rows[-1]
        rows = picked

    data = {
        "epoch": target,
        "series": [
            {"at": r["at"], "tick": r["tick"],
             "solution_count": r["solution_count"],
             "threshold": r["threshold"],
             "free_ann_slots": r["free_ann_slots"],
             "peers_responding": r["peers_responding"]}
            for r in rows
        ],
        "points": len(rows),
        "sampled_total": total,
        "first_at": rows[0]["at"],
        "last_at": rows[-1]["at"],
        "interval_s": pipeline.MINING_SAMPLE_INTERVAL_S,
        "growth_per_min": pipeline.mining_growth(store, target),
        "epochs": store.mining_epochs(limit=50),
        "measured": True,
    }
    _mining_series_cache.clear()      # one shape of this query is enough to hold
    _mining_series_cache[key] = {"at": now, "data": data}
    return data


# -- live ticks ------------------------------------------------------------
# One upstream connection to a Bob node, condensed and fanned out (qdr/tickstream);
# a node that stops making progress is replaced by the next one in QDR_BOB_URLS.
# The hub is created on first use and closes its upstream by itself once nobody
# has watched for QDR_TICKS_IDLE seconds, so an unwatched page costs the node
# nothing.
_tick_hub = None
_tick_detail_cache = None   # OrderedDict[int, dict], created on first use
TICK_DETAIL_CACHE = 200
# A status event this often keeps proxies from timing the stream out and lets the
# page tell "quiet" from "gone".
TICKS_HEARTBEAT_S = 15.0
# Each stream ends after this long and the browser's EventSource reconnects with
# Last-Event-ID, resuming from the buffer without a gap. Bounding the lifetime is
# what guarantees a stream whose reader vanished without a word is released.
TICKS_STREAM_MAX_S = float(os.environ.get("QDR_TICKS_STREAM_MAX", "600"))


def _tick_leaders(epoch: int) -> list:
    """Index → {id, cluster} for one epoch's computors.

    The order comes from Bob (`qubic_getComputors`): a tick names its leader by
    index, and only the ordered list turns that into an identity. The cluster is
    read from the stored report of that epoch — a read, never a recompute — and
    stays None for an unattributed computor, which is what the report says too.
    """
    from qdr import tickstream
    ids: list = []
    # Any node will do — the list is the same everywhere — and the public RPC
    # when none answers: one request per epoch, well inside its rate limit.
    for url in get_tick_hub().bob_urls:
        try:
            ids = tickstream.BobRPC(url, timeout=30).computors(epoch)
        except Exception:
            continue
        if ids:
            break
    if not ids:
        ids = tickstream.network_computors(epoch)
    labels: dict[str, str] = {}
    try:
        store = get_store()
        rep = store.get_report(epoch) or store.latest_report(settled_only=False)
        for c in (rep or {}).get("clusters") or []:
            if c.get("confidence") == "unattributed":
                continue
            for ident in c.get("computors") or []:
                labels[ident] = c.get("label")
    except Exception:
        pass        # names only; the identity stands on its own
    return [{"id": i, "cluster": labels.get(i)} for i in ids]


def get_tick_hub():
    global _tick_hub
    if _tick_hub is None:
        from qdr import contracts, tickstream
        _tick_hub = tickstream.TickHub(urls=tickstream.bob_urls(),
                                       contracts_fn=contracts.by_address,
                                       leaders_fn=_tick_leaders)
    return _tick_hub


def _sse(event: str, data: dict, event_id: int | None = None) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


@app.get("/v1/ticks/stream", tags=["ticks"], summary="Live ticks as Server-Sent Events")
async def ticks_stream(
    request: Request,
    after: int | None = Query(None, description="Resume after this tick. The "
                                                "Last-Event-ID header does the same."),
):
    """Every tick as it is produced, condensed to what the ticks page shows.

    Events: `tick` (id = tick number, so a reconnecting EventSource resumes from
    the buffer by itself), and `status` at the start and with every 15 s
    heartbeat. A browser that cannot hold a stream polls `/v1/ticks/recent`
    instead and gets the same objects.
    """
    import asyncio
    from fastapi.responses import StreamingResponse

    hub = get_tick_hub()
    await hub.ensure_running()
    last_id = request.headers.get("last-event-id")
    if last_id and last_id.isdigit():
        after = int(last_id)
    # Subscribe before reading the backlog, so no tick falls between the two;
    # the page drops the duplicate that this can produce.
    q = hub.subscribe()

    async def gen():
        import time as _t
        ends = _t.monotonic() + TICKS_STREAM_MAX_S
        try:
            yield "retry: 3000\n\n"
            yield _sse("status", hub.status())
            backlog = hub.recent(after=after, limit=60 if after else 12)
            for s in backlog:
                yield _sse("tick", s, s["tick"])
            while _t.monotonic() < ends:
                wait = max(0.05, min(TICKS_HEARTBEAT_S, ends - _t.monotonic()))
                try:
                    s = await asyncio.wait_for(q.get(), timeout=wait)
                    yield _sse("tick", s, s["tick"])
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        break
                    yield _sse("status", hub.status())
        finally:
            hub.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        # nginx and friends buffer responses by default, which turns a stream
        # into one late lump. The page falls back to polling if it hears nothing
        # for 10 s, but this keeps it from having to.
        "X-Accel-Buffering": "no",
    })


@app.get("/v1/ticks/recent", tags=["ticks"], summary="Recent ticks, for polling")
async def ticks_recent(
    after: int | None = Query(None, description="Only ticks newer than this."),
    limit: int = Query(30, ge=1, le=300),
):
    """The stream's content as a plain list — for watches, old browsers and any
    network path that buffers streams. Oldest first. The first call after a quiet
    period starts the upstream, so it may come back empty; ask again."""
    hub = get_tick_hub()
    await hub.ensure_running()
    return {"ticks": hub.recent(after=after, limit=limit), "status": hub.status()}


@app.get("/v1/ticks/{tick}", tags=["ticks"], summary="One tick in full")
async def tick_detail(tick: int):
    """Every transaction and event of one tick.

    Recent ticks come from the relay's buffer and cost the node nothing. Older
    ones — and ticks the fallback feed knew by number only — are read from the
    Bob nodes on demand — which only works inside the running epoch,
    because Bob does not keep tick logs for closed ones (DATA_SOURCES §7.2).
    """
    import asyncio
    from collections import OrderedDict
    global _tick_detail_cache

    hub = get_tick_hub()
    hit = hub.detail(tick)
    if hit is not None:
        return hit
    if _tick_detail_cache is None:
        _tick_detail_cache = OrderedDict()
    if tick in _tick_detail_cache:
        return _tick_detail_cache[tick]
    from qdr import contracts
    try:
        detail = await asyncio.to_thread(hub.fetch_detail, tick, contracts.by_address())
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"tick {tick} unavailable: {e}")
    if not detail.get("tick"):
        raise HTTPException(status_code=404, detail=f"tick {tick} not known to the node")
    _tick_detail_cache[tick] = detail
    while len(_tick_detail_cache) > TICK_DETAIL_CACHE:
        _tick_detail_cache.popitem(last=False)
    return detail


# -- market price ----------------------------------------------------------
# Cached like the pulse: the upstream refreshes once a minute, so a request
# arriving between two worker passes can be served the same answer.
_price_cache: dict = {"at": 0.0, "data": None}
PRICE_TTL_S = float(os.environ.get("QDR_PRICE_TTL", "15"))

_price_series_cache: dict = {}
PRICE_SERIES_TTL_S = float(os.environ.get("QDR_PRICE_SERIES_TTL", "20"))

# Ceiling on points returned. Rows are written per price CHANGE rather than per
# poll, so a day is typically a few hundred -- but a volatile stretch can be
# denser, and a chart a thousand pixels wide cannot use more than this.
PRICE_MAX_POINTS = 1500


@app.get("/v1/price/latest", tags=["price"],
         summary="Market price, and how long it has stood")
def price_latest():
    """Headline market figures, as measured.

    Read from Qubic's own `/v1/latest-stats` once a minute. Exchange APIs are
    deliberately not used: MEXC's terms prohibit republishing their market data
    without written consent, and Qubic's RPC carries a price it is licensed to
    publish. `source` names that chain, so a reader can see where the number
    comes from.

    There is no trading volume here, because the RPC publishes none.

    `held_for_s` and `polls` are what make a flat price readable: "unchanged for
    12 minutes across 12 readings" is a measurement, whereas "unchanged" alone
    could equally mean nobody looked.

    `next_refresh_in` tells the page when a NEW reading can exist, so a live
    view can count down to real data instead of polling blind. It follows the
    worker, not this server's cache: the sampler stores minute-aligned readings
    (`at = now // 60 * 60`), so the next one lands on the next minute boundary.
    The server cache is 15s and would count down to the same number four times a
    minute, three of them to nothing new.
    """
    import time as _t

    now = _t.time()
    if _price_cache["data"] and now - _price_cache["at"] < PRICE_TTL_S:
        return dict(_price_cache["data"], next_refresh_in=_price_next_refresh_in(now))

    store = get_store()
    data = pipeline.price_summary(store)
    if data.get("status") == "no data":
        raise _no_data("market price")
    data["measured"] = True
    _price_cache.update({"at": now, "data": data})
    return dict(data, next_refresh_in=_price_next_refresh_in(now))


@app.get("/v1/price/now", tags=["price"],
         summary="The last price, and nothing else")
def price_now():
    """The current price in the smallest honest payload.

    `/v1/price/latest` answers the same question with roughly 1.5 KB of
    context -- coverage, change over four windows, the source chain. That is the
    right answer for a page being built; it is the wrong one for a ticker
    polling every minute, a status bar, or a widget that wants a number and a
    timestamp.

    What stays, and why none of it is padding:

      * `price` -- the figure itself, USD per QU.
      * `at` / `age_s` -- when it was measured. A price without a time is not a
        measurement, and a consumer that cannot see staleness will render a
        stopped worker as a live quote.
      * `held_for_s` -- how long it has stood. On this market a flat number is
        the normal case, and this is what separates "steady" from "nobody is
        looking".
      * `status` -- `live` or `stale`, already decided here so a caller does not
        have to pick a threshold of its own.

    Deliberately absent: trading volume, which the RPC does not publish and
    which this project will not source elsewhere. No field here is ever
    computed from an exchange feed.

    Same reading, same cache and same minute cadence as `/v1/price/latest` --
    this is a narrower view of one measurement, not a second measurement.
    """
    import time as _t

    now = _t.time()
    if _price_cache["data"] and now - _price_cache["at"] < PRICE_TTL_S:
        data = _price_cache["data"]
    else:
        store = get_store()
        data = pipeline.price_summary(store)
        if data.get("status") == "no data":
            raise _no_data("market price")
        data["measured"] = True
        _price_cache.update({"at": now, "data": data})

    return {
        "price": data.get("price"),
        "at": data.get("at"),
        "age_s": data.get("age_s"),
        "held_for_s": data.get("held_for_s"),
        "status": data.get("status"),
        "quote": "USD per QU",
        "next_refresh_in": _price_next_refresh_in(now),
        "measured": True,
    }


def _price_next_refresh_in(now: float) -> int:
    """Seconds until the sampler can have written a new reading.

    The worker aligns to the minute and then needs a moment for the RPC call and
    the write, so the countdown targets the next boundary plus a small grace.
    Without that grace the page would fetch exactly at :00 and reliably read the
    previous minute, making every other refresh look like a price that held.
    """
    interval = pipeline.PRICE_SAMPLE_INTERVAL_S
    grace = 5
    return max(1, round(interval - (now % interval) + grace))


@app.get("/v1/price/series", tags=["price"], summary="Price over time")
def price_series(
    resolution: str = Query("point", pattern="^(point|hour)$",
                            description="'point' is one row per price change, "
                                        "each carrying the interval it held for. "
                                        "'hour' is the permanent hourly summary."),
    window: int | None = Query(None, ge=60,
                               description="Only the last N seconds."),
    points: int = Query(PRICE_MAX_POINTS, ge=2, le=PRICE_MAX_POINTS,
                        description="Maximum points; the series is thinned "
                                    "evenly to fit."),
):
    """Stored price history, oldest first.

    **Each point is an interval, not a sample.** `at` is when the price was
    first seen, `until` when it was last confirmed, `polls` how many readings
    stand behind it. A chart draws these as STEPS: the price held that value
    throughout, so interpolating between two points would invent motion that did
    not happen.

    A window returns intervals that overlap it, including one that began before
    it and still stands -- otherwise the chart would have no value at its left
    edge.

    Nothing is interpolated and nothing is backfilled: this data has no history
    before the worker's first run, because the RPC serves only "now".
    """
    import time as _t

    store = get_store()
    key = (resolution, window, points)
    hit = _price_series_cache.get(key)
    now = _t.time()
    if hit and now - hit["at"] < PRICE_SERIES_TTL_S:
        return hit["data"]

    since = int(now) - window if window else None
    rows = store.price_series(resolution=resolution, since=since)
    if not rows:
        raise _no_data("price history")

    total = len(rows)
    # Even thinning, with the last row always kept: the newest interval is the
    # one still being extended, and dropping it would show as a stalled chart.
    if total > points:
        step = total / float(points)
        picked = [rows[int(i * step)] for i in range(points)]
        if picked[-1]["at"] != rows[-1]["at"]:
            picked[-1] = rows[-1]
        rows = picked

    if resolution == "hour":
        series = [{"at": r["at"], "o": r["open"], "h": r["high"], "l": r["low"],
                   "c": r["close"], "avg": r["avg_price"],
                   "cap": r["market_cap"], "moves": r["moves"],
                   "polls": r["polls"]}
                  for r in rows]
    else:
        series = [{"at": r["at"], "until": r["until"], "price": r["price"],
                   "cap": r["market_cap"], "polls": r["polls"]}
                  for r in rows]

    data = {
        "resolution": resolution,
        "series": series,
        "points": len(series),
        "stored_total": total,
        "coverage": store.price_coverage(),
        "interval_s": pipeline.PRICE_SAMPLE_INTERVAL_S,
        "source": {
            "endpoint": "/v1/latest-stats",
            "provider": "Qubic RPC",
            "upstream": "CoinGecko, via Qubic's stats service",
        },
        # Says outright how this must be drawn, so a consumer cannot reasonably
        # smooth a step series into a curve and call it our data.
        "draw": "step",
        "measured": True,
    }
    _price_series_cache.clear()
    _price_series_cache[key] = {"at": now, "data": data}
    return data


# Windows offered by /v1/price/change. A fixed set rather than a free-form
# number so the answer is cacheable, and so every caller quoting "24h" means the
# same 24 hours.
_PRICE_WINDOWS = {"1h": 3600, "24h": 86400, "7d": 604800, "30d": 2592000}


@app.get("/v1/price/change", tags=["price"], summary="Movement over a window")
def price_change(
    window: str = Query("24h", pattern="^(1h|24h|7d|30d)$",
                        description="Which window to measure over."),
):
    """How far the price moved over one window, from stored readings only.

    The cheap endpoint: a bot or a widget wanting "-3.2% today" gets it without
    pulling the series.

    `coverage_pct` travels with the figure deliberately. It is how continuously
    the window was actually watched, and a change measured across a window we
    sampled a third of is a weaker claim than one we watched throughout — so the
    number that tells them apart is not optional here.

    A window holding fewer than two prices answers 503 rather than 0%: a single
    standing price cannot evidence a change, and reporting none would claim a
    stability nobody measured.
    """
    ch = pipeline.price_change(get_store(), window_s=_PRICE_WINDOWS[window])
    if not ch:
        raise _no_data(f"price change over {window}")
    return {"window": window, "change": ch,
            "source": pipeline.price_source(), "measured": True}


@app.get("/v1/price/at", tags=["price"], summary="The price at a point in time")
def price_at(
    t: int = Query(..., description="Unix seconds. The interval covering this "
                                    "moment is returned."),
):
    """What the price was at one moment — "what was QU worth when this epoch closed?"

    This falls out of the interval shape for free: exactly one row can satisfy
    `at <= t <= until`, so the answer is a lookup rather than a hunt for the
    nearest sample.

    A moment we did not observe answers 503, never the closest reading. The
    honest answer for an unwatched stretch is that we do not know; handing back
    a figure measured an hour either side would dress a guess as a measurement.
    """
    store = get_store()
    row = store.price_at(int(t))
    if not row:
        # Distinguished from an empty store on purpose: "we never sampled that
        # moment" and "the worker has not started" are different facts, and
        # _no_data's "still being filled" would be a false explanation for a
        # store that holds plenty of history either side of `t`.
        cov = store.price_coverage()["point"]
        if cov["points"]:
            raise HTTPException(
                status_code=503,
                detail=(f"the price at {t} was not observed. Readings cover "
                        f"{cov['first_at']}..{cov['last_at']}; a moment inside "
                        "that range fell in a gap between polls. No nearby "
                        "reading is substituted, because that would report a "
                        "price nobody measured."),
            )
        raise _no_data(f"price at {t}")
    return {
        "asked_at": int(t),
        "price": row["price"],
        "market_cap": row["market_cap"],
        "circulating": row["circulating"],
        "epoch": row["epoch"],
        # The interval behind the answer, so a caller can see how close the
        # reading actually sits to the moment they asked about.
        "interval": {"at": row["at"], "until": row["until"],
                     "polls": row["polls"],
                     "held_for_s": int(row["until"]) - int(row["at"])},
        "source": pipeline.price_source(),
        "measured": True,
    }


@app.get("/v1/price/coverage", tags=["price"],
         summary="How continuously the price was observed")
def price_coverage():
    """What the price store holds, and how well it was watched.

    Its own endpoint because with step data this is not a footnote: a flat line
    means "steady" only if somebody was looking, and `point.poll_ratio` (polls
    against elapsed minutes, so below 1.0 means gaps) is the only thing that
    separates that from a sampler which stopped. Anyone drawing this data needs
    it, and anyone republishing a figure from it should quote it.
    """
    cov = get_store().price_coverage()
    if not cov["point"]["points"] and not cov["hour"]["hours"]:
        raise _no_data("price coverage")
    return {**cov, "source": pipeline.price_source(), "measured": True}


_price_days_cache: dict = {}
PRICE_DAYS_TTL_S = float(os.environ.get("QDR_PRICE_DAYS_TTL", "300"))


@app.get("/v1/price/days", tags=["price"],
         summary="One row per day: up, down, or not watched")
def price_days(
    days: int = Query(365, ge=1, le=1200,
                      description="How many days back to return."),
):
    """Daily closes and the move from the day before, for a calendar view.

    Built on the permanent hourly summary, so it keeps its reach after price
    points are pruned.

    **A day with no reading is not a flat day.** It is returned with
    `change_pct: null` and `state: "unwatched"` rather than 0, because a
    calendar that paints an unobserved day in the neutral colour is making a
    claim about a day nobody measured -- and on a grid of 365 squares that lie
    is invisible. The states are `up`, `down`, `flat` (measured, and genuinely
    unchanged) and `unwatched`.

    `hours` travels with every row for the same reason: a day seen for three
    hours produced a real close, but it is not the same evidence as a day seen
    for all 24, and a consumer may want to shade it differently.

    The first day on record has no predecessor, so its `change_pct` is null
    too -- with `state: "first"`, to distinguish "nothing to compare against"
    from "nobody looked".
    """
    import time as _t

    store = get_store()
    now = _t.time()
    hit = _price_days_cache.get(days)
    if hit and now - hit["at"] < PRICE_DAYS_TTL_S:
        return hit["data"]

    # One extra day of lookback so the oldest requested day can be compared
    # against its predecessor rather than reported as "first".
    rows = store.price_days(days=days + 1)
    if not rows:
        raise _no_data("price history")

    # A day needs a majority of its hours to carry a close worth comparing.
    MIN_HOURS = 12
    by_day = {r["at"]: r for r in rows}

    out = []
    prev_close = None
    first_at = rows[0]["at"]
    last_at = rows[-1]["at"]
    day = first_at
    while day <= last_at:
        r = by_day.get(day)
        if r is None or r["hours"] < MIN_HOURS:
            # Explicitly a hole, not a zero. See the docstring.
            out.append({"at": day, "close": None, "change_pct": None,
                        "hours": r["hours"] if r else 0, "state": "unwatched"})
            day += 86400
            continue
        if prev_close is None:
            out.append({"at": day, "close": r["avg_price"], "change_pct": None,
                        "hours": r["hours"], "state": "first"})
        else:
            pct = (r["avg_price"] - prev_close) / prev_close * 100.0
            state = "flat" if pct == 0 else ("up" if pct > 0 else "down")
            out.append({"at": day, "close": r["avg_price"],
                        "change_pct": round(pct, 4),
                        "hours": r["hours"], "state": state})
        prev_close = r["avg_price"]
        day += 86400

    out = out[-days:]
    measured = [d for d in out if d["change_pct"] is not None]
    data = {
        "days": len(out),
        "series": out,
        "min_hours_per_day": MIN_HOURS,
        "summary": {
            "up": sum(1 for d in out if d["state"] == "up"),
            "down": sum(1 for d in out if d["state"] == "down"),
            "flat": sum(1 for d in out if d["state"] == "flat"),
            "unwatched": sum(1 for d in out if d["state"] == "unwatched"),
            "best": max((d["change_pct"] for d in measured), default=None),
            "worst": min((d["change_pct"] for d in measured), default=None),
        },
        "coverage": store.price_coverage(),
        "source": pipeline.price_source(),
        "measured": True,
    }
    _price_days_cache.clear()
    _price_days_cache[days] = {"at": now, "data": data}
    return data


_price_avg_cache: dict = {}
PRICE_AVG_TTL_S = float(os.environ.get("QDR_PRICE_AVG_TTL", "300"))


@app.get("/v1/price/average", tags=["price"],
         summary="Moving average over daily prices")
def price_average(
    days: int = Query(50, ge=2, le=365,
                      description="Length of the moving-average window, in "
                                  "UTC days. 50 is the default the chart draws."),
    span: int = Query(120, ge=2, le=800,
                      description="How many days of output to return, each "
                                  "carrying the average ending on that day."),
):
    """A simple moving average of the daily price, and how much of it is real.

    Built on the permanent hourly summary rather than on price points: points
    are pruned to a rolling window, so an average over tens of days would
    otherwise shorten its own reach as history aged.

    **This data has no backfill.** The RPC serves only "now", so the record
    begins when the worker first ran. A 50-day average therefore does not exist
    on a young deployment, and this endpoint will not manufacture one from the
    seven days it happens to have: `ready` is false until a full window is on
    record, `days_on_record` says how far it has got, and every point carries
    the `window_days` actually behind it. A consumer that ignores all three and
    plots the series anyway is plotting an average of whatever was available,
    which is not the average it asked for.

    A day needs a majority of its 24 hours on record to count toward a window.
    Days below that are skipped rather than averaged in at a price built from a
    handful of hours -- a thinly observed day is not a cheap day.
    """
    import time as _t

    store = get_store()
    key = (days, span)
    now = _t.time()
    hit = _price_avg_cache.get(key)
    if hit and now - hit["at"] < PRICE_AVG_TTL_S:
        return hit["data"]

    # Enough days to produce `span` outputs, each needing `days` of lookback.
    rows = store.price_days(days=span + days)
    if not rows:
        raise _no_data("price history")

    # A day counts toward a window only if most of it was watched. The newest
    # day is still running and is excluded for the same reason -- a half day
    # would drag the average toward whatever the morning did.
    MIN_HOURS = 12
    usable = [r for r in rows if r["hours"] >= MIN_HOURS]
    today = (int(now) // 86400) * 86400
    usable = [r for r in usable if r["at"] < today]

    series = []
    for i, r in enumerate(usable):
        window = usable[max(0, i - days + 1):i + 1]
        series.append({
            "at": r["at"],
            "price": r["avg_price"],
            "sma": sum(w["avg_price"] for w in window) / len(window),
            # How many days actually stand behind this point. Below `days` it is
            # a shorter average wearing the same name, and saying so is the only
            # way a chart can draw it differently or not at all.
            "window_days": len(window),
            "complete": 1 if len(window) >= days else 0,
        })
    series = series[-span:]

    on_record = len(usable)
    return_data = {
        "days": days,
        "series": series,
        "points": len(series),
        "days_on_record": on_record,
        "days_needed": max(0, days - on_record),
        # The one flag a caller should branch on before drawing anything.
        "ready": on_record >= days,
        "min_hours_per_day": MIN_HOURS,
        "coverage": store.price_coverage(),
        "source": pipeline.price_source(),
        "draw": "line",
        "measured": True,
    }
    _price_avg_cache.clear()
    _price_avg_cache[key] = {"at": now, "data": return_data}
    return return_data


_price_trend_cache: dict = {}
PRICE_TREND_TTL_S = float(os.environ.get("QDR_PRICE_TREND_TTL", "60"))


@app.get("/v1/price/trendlines", tags=["price"],
         summary="Resistance and support lines, and the archive of past ones")
def price_trendlines(
    scale: str = Query("hour", pattern="^(short|hour|day)$",
                       description="'short' (hourly bars, 48 h search) for a "
                                   "24 h chart, 'hour' (hourly, 14 days) for "
                                   "7 d, 'day' (daily bars, all) for the "
                                   "whole record."),
    status: str = Query("active", pattern="^(active|all)$",
                        description="'active' for the lines that hold now, "
                                    "'all' to include broken and replaced "
                                    "ones -- the archive."),
    since: int | None = Query(None, ge=0,
                              description="Only lines still standing at this "
                                          "unix second or ended after it."),
    limit: int = Query(50, ge=1, le=500),
):
    """Trend lines as the worker set them (docs/CONCEPT_TRENDLINES.de.md).

    Each line is two **anchors** -- `(t1, p1)` and `(t2, p2)`, both swing points
    of the bars -- and is drawn as the straight line through them, extended to
    now: `p(t) = p1 + (p2 - p1)·(t - t1)/(t2 - t1)`. Anchors never move. A line
    ends as `broken` (two closes beyond it; `ended_at` is the first) or
    `replaced` (a new swing made a better one; `replaced_by` names it).

    `channel` holds the parallel and mid line when resistance and support run
    roughly parallel. They are derived from the active pair on every request
    and never stored. `shape` names what the pair forms.

    **No backfill.** Lines exist from `recording_since` on, and `ready` is
    false until the scale has `bars_needed` bars on record: a line drawn from
    fewer would be a guess. These lines are geometry, not a forecast.
    """
    import time as _t

    key = (scale, status, since, limit)
    now = _t.time()
    hit = _price_trend_cache.get(key)
    if hit and now - hit["at"] < PRICE_TREND_TTL_S:
        return hit["data"]
    data = pipeline.build_trendlines(get_store(), scale, status=status,
                                     since=since, limit=limit)
    if not data["bars_on_record"]:
        raise _no_data("price history")
    if len(_price_trend_cache) > 64:
        _price_trend_cache.clear()
    _price_trend_cache[key] = {"at": now, "data": data}
    return data


_payout_study_cache: dict = {"at": 0.0, "key": None, "data": None}
PAYOUT_STUDY_TTL_S = float(os.environ.get("QDR_PAYOUT_STUDY_TTL", "60"))


@app.get("/v1/price/epochs", tags=["price"],
         summary="What the price did around each epoch payout")
def price_epochs(
    window: int = Query(pipeline.PAYOUT_STUDY_WINDOW_S, ge=600, le=172_800,
                        description="Seconds either side of the boundary to "
                                    "compare. Default 12h."),
    limit: int = Query(12, ge=1, le=60,
                       description="How many recent boundaries to return."),
):
    """The question only this project can ask.

    Once a week, when the epoch turns (Wednesday 12:00 UTC), the protocol pays 676 computors at once — measured from our
    own sealed reports, ~180 billion QU per epoch since the epoch-227 halving.
    Those payouts are protocol emission: they are **not transfers**, and the
    public RPC does not carry them at all. Deriving them from a Bob node's
    end-epoch log is what lets this endpoint line a payout up against a price
    series nobody else has at this resolution either.

    **It reports; it does not conclude.** Each case carries the change measured
    across the window *and* how much of that window was actually sampled. A
    boundary observed on only one side returns `change_pct: null` with a reason
    rather than a figure derived from the nearest reading. Until
    `conclusive` is true the answer is "not enough boundaries yet", and
    `epochs_needed` says how many more.

    Boundaries come from our own readings — the minute the epoch number changed
    — so `boundary_within_s` states how precisely that moment was pinned.
    """
    import time as _t

    store = get_store()
    key = (window, limit)
    now = _t.time()
    if (_payout_study_cache["data"] and _payout_study_cache["key"] == key
            and now - _payout_study_cache["at"] < PAYOUT_STUDY_TTL_S):
        return _payout_study_cache["data"]

    study = pipeline.epoch_payout_study(store, window_s=window, limit=limit)
    # No boundary observed yet is the normal state of a young deployment, and
    # the study already says so in its own terms: `cases: []`, `conclusive:
    # false`, and `epochs_needed` counting down. That is an answer, not a
    # failure, so it is served as one.
    #
    # It used to raise 503 like the genuinely unfilled reads do. That was wrong
    # twice over: it threw away a well-formed result, and every browser logs a
    # 503 to the console as a red error, so a correctly-behaving young
    # deployment looked broken to anyone who opened devtools. A read that has
    # nothing to report yet still answers; only a read that cannot answer at
    # all raises.
    data = {**study, "source": pipeline.price_source(), "measured": True}
    _payout_study_cache.update({"at": now, "key": key, "data": data})
    return data


# The burn figures move on the epoch clock (the official counter) and on the
# worker's scan cadence (our measurement). Neither changes per request, so the
# headline is cached like the pulse is.
_burn_cache: dict = {"at": 0.0, "data": None}
BURN_TTL_S = float(os.environ.get("QDR_BURN_TTL", "15"))


@app.get("/v1/burn/latest", tags=["burn"], summary="Burned supply: official total and measured rate")
def burn_latest():
    """Headline burn figures.

    `burned_total` is the official cumulative counter — the same figure
    explorer.qubic.org publishes, and the only one directly comparable to it.
    Everything at finer resolution than an epoch is measured by this project from
    a Bob node's logs, and is reported under `measured` rather than mixed in:
    the official counter is an epoch aggregate and does not move between epoch
    boundaries (measured 2026-09-19 over 375 ticks), so a per-day figure cannot
    come from it.

    `coverage` compares what we counted against the counter's own step. A ratio
    below 1.0 means a burn category the scan does not recognise yet, and is
    published rather than hidden.
    """
    import time as _t
    now = _t.time()
    if _burn_cache["data"] and now - _burn_cache["at"] < BURN_TTL_S:
        return _burn_cache["data"]
    data = pipeline.build_burn_latest(get_store())
    if data is None:
        raise _no_data("burn data")
    _burn_cache.update(at=now, data=data)
    return data


@app.get("/v1/burn/series", tags=["burn"], summary="Burned supply over time")
def burn_series(
    by: str = Query("day", pattern="^(day|epoch|year)$",
                    description="Grouping: day, epoch or year."),
    limit: int = Query(pipeline.DEFAULT_BURN_DAYS, ge=1, le=2000,
                       description="How many of the most recent periods to return. "
                                   "History only grows, so this is windowed by default."),
):
    """The stored burn history, grouped by day, epoch or year.

    Every point carries `measured: true` — this series contains only what was
    counted from events. `first_measured_day` marks where our measurement begins;
    there is deliberately no interpolated history before it, because the official
    counter only steps once per epoch and smoothing that into daily values would
    present an invented curve as a measurement.
    """
    ts = pipeline.build_burn_series(get_store(), by=by, limit=limit)
    if not ts["series"]:
        raise _no_data("burn series")
    return ts


@app.get("/v1/burn/contracts", tags=["burn"], summary="Burns attributed to a contract")
def burn_contracts(epoch: int | None = Query(None, description="Restrict to one epoch.")):
    """Burns carrying a `contractIndexBurnedFor`, summed per contract index.

    These are reported separately from the transfer burns, never summed with
    them: they are a different kind of event (BURNING, not a QU_TRANSFER to a
    burn sink), and summing two different things into one figure would be wrong
    regardless of their relative size. That size is not fixed — measured over
    2026-09-16..20 the contract burns ran ~60x ABOVE the transfer burns in the
    same window, the reverse of what an earlier note here assumed — which is
    another reason the page states its measured window rather than implying the
    total covers the chain's history.

    Each row carries the contract's NAME, resolved against the registry Qubic
    publishes and the official explorer itself renders
    (`static.qubic.org/v1/general/data/smart_contracts.json`). New contracts
    therefore appear by name without a change here. An index the registry does
    not list is returned with `known: false` and no name, so the page shows the
    bare index rather than a guess.
    """
    # An empty result is an ANSWER here, not a missing service: measured across
    # epochs 225-228, contract burns appear only in the end-epoch logs, so a
    # store that has been scanning mid-epoch ticks for days legitimately holds
    # none. 503 would be wrong twice over — it claims the data is not ready when
    # it is, and it puts a red error in the browser console for a normal state.
    # (Contrast /v1/burn/latest, where an empty store genuinely has nothing to
    # say and 503 is the honest answer.)
    from qdr import contracts

    totals = get_store().burn_by_contract(epoch)
    grand = sum(totals.values()) or 1
    rows = []
    for k, v in sorted(totals.items(), key=lambda kv: -kv[1]):
        idx = int(k) if k.lstrip("-").isdigit() else k
        row = {"index": idx, "burned": v, "share": round(v / grand, 6)}
        # describe() never raises and never invents: an unlisted index comes back
        # known=false with no name, and the page falls back to the index.
        row.update({key: val for key, val in contracts.describe(idx).items()
                    if key in ("name", "label", "address", "known")})
        rows.append(row)
    # The window is not decoration: without it this total reads as a lifetime
    # figure and gets compared against the header's cumulative counter, which
    # covers the chain since genesis. It covers the days we have scanned.
    window = get_store().burn_contract_window(epoch)
    _official_row = get_store().latest_burn_total()
    official = (_official_row or {}).get("burned_total")
    return {"epoch": epoch, "total": sum(totals.values()), "by_contract": rows,
            "window": window,
            # Published so the page can state the ratio rather than let a reader
            # assume one. None when the official counter has not been sampled.
            "official_total": official,
            "registry": {
                "source": contracts.REGISTRY_URL,
                "contracts_known": len(contracts.registry()),
            }}


@app.get("/v1/burn/coverage", tags=["burn"], summary="Measured burns vs. the official counter")
def burn_coverage():
    """Per-epoch reconciliation of our event count against `burnedQus` steps.

    This is the honest answer to "is this measurement complete?". Published for
    the same reason `linkage_coverage: 0` is: a silent undercount is the failure
    mode worth engineering against.
    """
    return pipeline.burn_coverage(get_store())


@app.get("/v1/store", tags=["service"], summary="What the store holds")
def store_status():
    """Store contents: how many epochs are sealed, partial, and on record.

    This is the honest answer to "is this history complete?" — a partial count
    above zero means some epochs could not be derived exhaustively yet.
    """
    return get_store().stats()


@app.get("/v1/epochs", tags=["report"], summary="Epochs on record and their status")
def epochs():
    return {"epochs": get_store().list_epochs()}


@app.get("/v1/report/latest", tags=["report"], summary="Report for the current epoch")
def report_latest():
    """The running epoch, refreshed from the chain when the stored copy is stale."""
    store = get_store()
    rep = pipeline.get_report(store, None, client=get_client(),
                              registry=load_registry(), max_live_age_s=LIVE_MAX_AGE_S,
                              allow_write=False)
    if rep is None:
        raise _no_data("report")
    return rep


@app.get("/v1/report/{epoch}", tags=["report"], summary="Report for a specific epoch")
def report_epoch(epoch: int):
    """A sealed epoch comes from the store untouched; a live/missing one is built."""
    store = get_store()
    rep = pipeline.get_report(store, epoch, client=get_client(),
                              registry=load_registry(), max_live_age_s=LIVE_MAX_AGE_S,
                              allow_write=False)
    if rep is None:
        raise HTTPException(status_code=404, detail=f"epoch {epoch} not available")
    return rep


@app.get("/v1/report/{epoch}/versions", tags=["report"],
         summary="Every computation on record for an epoch")
def report_versions(epoch: int):
    """Why did this number change? Each recompute under a new code version is kept
    beside the one it replaced, rather than overwriting it."""
    versions = get_store().report_versions(epoch)
    if not versions:
        raise HTTPException(status_code=404, detail=f"no computations stored for epoch {epoch}")
    return {"epoch": epoch, "versions": versions}


@app.get("/v1/clusters/{epoch}", tags=["report"], summary="Operator clusters for an epoch")
def clusters_epoch(epoch: int):
    rep = report_epoch(epoch)
    return {
        "epoch": rep["epoch"],
        "status": rep.get("status"),
        "linkage_coverage": rep.get("linkage_coverage"),
        "declared_vs_detected": rep.get("declared_vs_detected"),
        "clusters": rep["clusters"],
    }


@app.get("/v1/metrics/timeseries", tags=["metrics"], summary="Concentration indices across epochs")
def metrics_timeseries(
    include_partial: bool = Query(
        False, description="Include epochs whose revenue derivation was incomplete. "
                           "Off by default: an under-counted epoch shows as a bogus "
                           "decentralization spike."
    ),
    epochs: int = Query(
        pipeline.DEFAULT_TIMESERIES_EPOCHS, ge=1, le=1000,
        description="How many of the most recent epochs to return. History grows "
                    "without bound, so the response is windowed by default."
    ),
):
    store = get_store()
    ts = pipeline.build_timeseries(store, include_partial=include_partial, limit=epochs)
    if not ts["series"]:
        raise _no_data("timeseries")
    return ts


@app.get("/v1/report/{epoch}/snapshot.json", tags=["report"], summary="Frozen archivable snapshot")
def snapshot(epoch: int):
    return JSONResponse(report_epoch(epoch))



@app.get("/v1/dashboard-data", tags=["metrics"], summary="One bundle for the dashboard SPA")
def dashboard_data():
    """One bundle for the SPA: latest report + timeseries + per-epoch bubbles."""
    store = get_store()
    # No refresh here. The bundle is assembled from settled epochs, so recomputing
    # the running one changed nothing it uses — while writing to a store the
    # ingest worker owns. One writer, many readers.
    bundle = pipeline.build_dashboard_bundle(store)
    if bundle.get("report"):
        return bundle
    raise _no_data("report")


class _RevalidatingStatics(StaticFiles):
    """StaticFiles that tells the browser to check back before reusing a file.

    Starlette sends only ETag and Last-Modified, and no Cache-Control. A browser
    that gets no instruction is free to invent its own freshness window, and it
    does: the file is then reused for hours without a request reaching us. That
    was survivable while every page carried its own CSS inline, because the HTML
    came fresh each time. Now that the design lives in dashboard/theme.css, a
    stale copy of that one file strips the styling off pages whose markup already
    expects it — the tiles lose their card, their rail and their type scale, and
    the page looks broken rather than merely old.

    `no-cache` is not "do not cache": it stores the file and revalidates it, so a
    304 still costs no bytes. It only removes the browser's licence to skip
    asking. The pages link theme.css with a ?v=<hash> that changes whenever the
    file does, which handles proxies in between that ignore this header.
    """

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers.setdefault("Cache-Control", "no-cache")
        return resp


# Serve the reference dashboard as static files at /dashboard (mounted last so the
# /v1 API routes above always take precedence). When opened via http the dashboard
# fetches this same origin's /v1/dashboard-data automatically.
if DASHBOARD_DIR.exists():
    app.mount("/dashboard", _RevalidatingStatics(directory=str(DASHBOARD_DIR), html=True), name="dashboard")

_EXAMPLES = ROOT / "examples"
if _EXAMPLES.exists():
    app.mount("/examples", _RevalidatingStatics(directory=str(_EXAMPLES), html=True), name="examples")
