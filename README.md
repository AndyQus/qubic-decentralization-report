# Qubic Decentralization Report

> ## 📄 Start here: the concept
>
> **[`docs/CONCEPT.md`](docs/CONCEPT.md) (English) · [`docs/CONCEPT.de.md`](docs/CONCEPT.de.md) (Deutsch)**
>
> **User guide (German): [`docs/BENUTZERHANDBUCH.md`](docs/BENUTZERHANDBUCH.md)** — what each page shows, how to use it, FAQ, troubleshooting, glossary.
>
> The concept is the heart of this project — it explains *what* is measured, *why* those
> metrics, and *how* slots are attributed to operators (and where that attribution stops
> being provable). Read it before the code: everything here implements that document.
> Both language versions are kept in sync — any change to one is mirrored in the other.

![Dashboard preview](docs/preview_dashboard.png)

A tool that measures **how decentralized Qubic actually is** and publishes the result as an
API that explorers can embed, plus a reference dashboard.

It answers the request made by CFB in `#computor-operator`: a report showing **revenue
metrics and their dynamics** and **clustering with the number of computors in each
cluster** — built on Qubic's **self-reporting** anti-Sybil approach and extended with
on-chain and behavioral signals to quantify concentration/collusion among the 676
Computors.

It has since grown two further measurements, both of figures the public RPC does not
publish at the resolution they need, and each with its own page:

| Page | Question it answers | Why it exists |
|---|---|---|
| **Report** (`/`) | How concentrated is the network, per epoch and over time? | The original request. |
| **Burn** (`/dashboard/burn.html`) | How much QU is burned per day, and by which contract? | The RPC's `burnedQus` is a cumulative epoch aggregate — it does not move between boundaries, so it cannot answer "today". This counts the burn events themselves. |
| **Mining Live** (`/dashboard/mining.html`) | What does the ant colony look like right now? | Live mining state is served from a node's peer port, not the RPC, and a node only answers for *now* — a reading not taken is gone. |
| **Ticks Live** (`/dashboard/ticks.html`) | What is the network doing this second? | Every tick flies in as a cube — number, leader, transactions, burns, mining solutions, contract calls — relayed from a Bob node's WebSocket. Nothing is stored: it is the network as it happens. The successor of *Qubic Star Rain*, rebuilt to run on phones and, in a reduced form, on a watch. |
| **BTC** (`/dashboard/btc.html`) | Which way did Bitcoin go this hour, and what does the ant colony do with it? | Since epoch 240 the mining task is the real hourly BTC direction, stored on-chain through Qubic's Price oracle and readable from a node's peer port. Each hour as it arrives, the colony's activity, and a record per epoch. Hourly BTC price and move as Qubic's Price oracle stored them on-chain (source Binance, attributed). The colony's call for each hour is rebuilt from public data (`tools/replayer`, qubic/core's own reference scorer, every walk checked against the error the node logged), fixed before the hour exists and judged after — hit rates for 6 h, 24 h, per day and per epoch. Which network calls is decided by its forecast record, not its score (since v0.17.0, on advice of Qubic's founder Come-from-Beyond): the best lineages of several identities are rebuilt, every rebuilt network is judged on the last 48 hours it could not have known, and the one with the highest lower bound of its hit rate calls; until one has 12 judged hours, the best-score network calls. Both rules are recorded every hour and compared on the page; "?" is an abstention. Beside them, never mixed in: the core's own official count (every computor and, from epoch 243, every candidate), the computors' vote, the official #1 and the 24-hour leader. A panel "Warning signs" shows per computor whether it trains, gets better and answers with a weak network, and for the whole network whether late answers or recent records tell anything (`docs/CONCEPT_BTC_TRACKER.md`). Changes asked for by the community are listed at the bottom of the page and below ("BTC page: changes"). See `docs/CONCEPT_BTC_RANKING.md` (English) and `docs/CONCEPT_BTC_RANKING.de.md` (German). |
| **Price** (`/dashboard/price.html`) | What does the price do around the computor payouts? | The payouts are protocol emission, so the public RPC carries no trace of them — this project derives them from a Bob node's end-epoch log, and is therefore the only place they can be lined up against a measured price series. |
| **How it works** (`/how-it-works`) | What is measured, and how? | Generated from `docs/CONCEPT*.md` at build time, so the page cannot disagree with the concept it was built from. |

**Run it** (details under [Docker](#docker--publishing)). Two services share one volume:
the ingest worker writes the store, the API serves it.

```bash
docker compose up -d
docker compose logs -f qubic_decentralization_report_ingest   # watch the first backfill
```

The API alone starts too, but without the worker nothing fills the store and the page
stays on "building the report" — the worker is what makes it self-updating.

### What works today, and what is still open

| | |
|---|---|
| ✅ **Revenue per computor slot** | From a Bob node's end-epoch log. Epochs 220-230 sealed, 676/676 computors paid in each — the public RPC does not expose these payouts at all (they are protocol emission, not transfers). |
| ✅ **Concentration metrics + dynamics** | Gini, HHI, Nakamoto ⅓/½, top-N share, per epoch and over time. |
| ✅ **Keeps itself current** | The worker backfills on first start, seals each epoch as it closes, and re-derives any epoch an older code version computed — a deploy retires the figures it corrects. |
| ✅ **Burned supply, per day and per contract** | Counted from a Bob node's tick logs, because the RPC's `burnedQus` only steps once per epoch. Backfills the days before the worker existed by dating past ticks from measurement. Measured 2026-09-17: 194,520,597 QU of contract burns in one day, dominated by QEarn. |
| ✅ **Live mining state, with history** | The colony's figures come from a node's peer port and are not replayable, so the worker samples them on a timer and keeps a rolling two-epoch window. |
| ✅ **Honest about its limits** | No sample data, ever. An unfilled store answers 503 and the page says it is building. Every figure is labelled for what it measures — a partial day says so, and the chart refuses to aggregate one into a period. |
| 🔶 **Operator attribution: 0%** | **The one thing still missing, and it needs the community, not more code.** See below. |
| 🔶 **Explorer embedding** | Widget, iframe and raw API are shipped (`docs/EMBEDDING.md`); no explorer has adopted it yet. |

### The open question: who operates the 676 slots?

CFB's request was clustering — "number of computors in each cluster". The machinery for
that is built and runs on every epoch. It currently produces **one cluster: 676
unattributed slots**, because neither attribution layer can resolve anything:

- **On-chain linkage** finds nothing provable. Every computor is credited by the same
  null address (protocol emission, not a wallet), and their outgoing transfers are
  uniformly 1,000,000 QU burns to that same address. No transfer graph links two
  computors, so the ledger discloses no ownership. Reported as `linkage_coverage: 0`
  rather than dressed up as independence.
- **Self-reporting** — CFB's own anti-Sybil point, "let's use it to the fullest" — is
  empty: no pool has declared its slots yet.

So the report currently measures revenue **per slot**, and says so on every figure
("slots, not operators"). A Nakamoto coefficient of 222 means 222 of 676 *slots*, not 222
independent operators; where one operator holds several, the real concentration is higher.

Ready-to-post announcement text for `#computor-operator` — long and short — is in
[`docs/ANNOUNCEMENT.md`](docs/ANNOUNCEMENT.md).

**This is the finding, not a gap in the tool.** It measures that self-reporting adoption is
currently zero, and it is the infrastructure for changing that: a pool opens a pull request
against [`data/self_reporting/pools.json`](data/self_reporting/pools.json), and the
operator view — treemap, per-operator table, operator-level Nakamoto — turns itself on for
that pool with no code change. Git history is the audit trail.

## How the pieces fit together

```
  Data sources                Tool (this repo)                 Consumers
  ────────────                ────────────────                 ─────────
  Qubic RPC 2.0        ┐                       ┌── store ──┐
  Pool self-reporting  ├──▶ ingest → analyze ──▶│  sealed   │──▶ JSON API ──▶ Explorers
  On-chain ledger      ┘        │               │  history  │        │        (embed it)
  (behavioral signals)          │               └───────────┘        │
                                └── reference dashboard (animated + DE/EN + dark/light)

  Closed epochs are computed once and SEALED in the store; the running epoch is
  recomputed live. History survives restarts and RPC outages.
```

**We are the data provider.** The tool computes the report and serves it as an API.
**Explorers are the consumers** — they call the API and display the report on their sites.
The dashboard in this repo is our own reference front-end (and the home of the animated
views).

## Repository layout

```
docs/         Concept, data-source mapping, API spec, CORE_RELEASES (what changed per qubic/core release), BENUTZERHANDBUCH (user guide)
api/          The service that serves the computed report (JSON)
analysis/     Revenue-metrics and clustering engines
data/         Cached raw pulls (data/raw), the store (qdr.db; the ant colony's solutions per epoch in qdr-ants-e<epoch>.db) + the self-reporting registry
dashboard/    Reference front-end: charts, animations, DE/EN i18n, dark/light
dashboard/assets/  Logo, favicons, PWA icons, share card (committed, see below)
scripts/      CLI: ingest worker, build reports, validate the registry, verify the dashboard
tests/        Metric + report unit tests
Dockerfile, docker-compose.yaml, .env.example
```

## Naming, logo and share cards

The application is **Qubic Report** — that is the PWA name, the home-screen
label and the `og:site_name` on every page. It has several pages, of which the
decentralization report is one.

**"Qubic Decentralization Report" is the name of that one page**, plus the
`how-it-works` page that explains the concept by name. It is deliberately *not*
in the header of `burn`, `price`, `mining` or `log`; those read
"Verbrannte Supply · Qubic Report" and so on. `tests/test_branding.py` enforces
this in both directions, so a rename cannot silently drift back.

### The logo

`dashboard/assets/icon.svg` is the Qubic logomark — literally the first path of
Qubic's own wordmark, two bars in a 14.0035 × 24 box — cut out of the violet→cyan
gradient (`--gradient` in `theme.css`) that the header already used as its icon
tile. The gradient, not Qubic orange, is what makes it *this project's* mark:
this is a community report, not an official Qubic product, and it should not
present itself as one.

In the header and footer the same shape is drawn with a CSS mask rather than an
`<img>`, so it costs no request and inherits the gradient automatically.

### Rebuilding the icons

```bash
python scripts/build_icons.py            # renders the PNGs + favicon.ico
python scripts/build_icons.py --verify   # checks them without rebuilding
```

**The PNGs are committed on purpose.** The runtime image has neither Pillow nor
an SVG renderer (`requirements.txt` is three packages), and the only deployment
path is pushing an image to Docker Hub — so anything that must exist at runtime
has to exist before the build. `scripts/build_icons.py` needs Pillow and is a
development tool only.

Rebuild them whenever `icon.svg` or `og-image.svg` changes, and commit the
result.

### Why sharing the bare domain works

X, Telegram and Discord read the body they are served and do not reliably follow
redirects. `https://report.qubic.tools/` answers `307 → /dashboard/` with an
empty body, which previewed as a naked link. `api/server.py` therefore serves
`index.html` directly at `/` **for known crawler user-agents** while humans still
get the redirect (the dashboard's relative asset paths only resolve under
`/dashboard/`). `og:url` points at `/dashboard/` either way, so there is still
one canonical address.

After changing a share card, re-scrape it — the platforms cache aggressively:
<https://cards-dev.twitter.com/validator>, <https://developers.facebook.com/tools/debug/>.

```bash
python -m uvicorn api.server:app --port 8077
python scripts/verify_branding.py http://127.0.0.1:8077
```

## Dashboard requirements (front-end)

- Layout inspired by existing Qubic community apps (e.g. *Qubic Dividends*).
- Dark / light mode toggle, dark by default.
- German / English language switch, English by default.
- Both choices persisted in `localStorage` (with a safe fallback if storage is blocked).
- Animations only where motion carries meaning (cluster evolution, Nakamoto timeline,
  fund-flow graph) — see `docs/CONCEPT.md` §6.

## Quickstart

```
pip install -r requirements.txt

# 1) run the tests
python3 -m pytest tests/ -q

# 2) sample data (no live RPC needed) -> api/sample/ + dashboard/data.js
python3 scripts/generate_sample.py

# 2b) LIVE data (run where rpc.qubic.org is reachable) -> store + snapshots
python3 scripts/build_report.py --check         # test connectivity
python3 scripts/ingest.py --snapshot            # balance snapshots (fallback revenue)
python3 scripts/build_report.py                 # last 9 epochs into the store

# 2c) keep it current (production): snapshot + refresh + seal epochs as they close
python3 scripts/ingest.py --watch               # <- the one you actually run
python3 scripts/ingest.py --status              # what the store holds
python3 scripts/ingest.py --backfill 30         # fill history

# 3) view it
#   a) just open dashboard/index.html  (bundled sample data)
#   b) or serve API + dashboard together:
uvicorn api.server:app --port 8000
#      then open http://localhost:8000/  (dashboard auto-fetches the live API)
```

### In VS Code (F5)

Press **F5** → *Dashboard (Chrome · sample data)* opens it in Chrome instantly (no setup).
The *Dashboard + live API (Chrome)* config starts the API (`uvicorn`) first and opens the
live dashboard. Before its worker starts, `scripts/sync_from_live.py` copies the last
7 days of price and mining readings from the live deployment — the data a local
worker cannot fetch for hours the machine was off. *Dashboard + Live-Daten (Chrome · report.qubic.tools)* serves the local
pages on port 8001 and forwards every API call to the live deployment
(`scripts/dev_live_proxy.py`) — full history for frontend work, no local store, but
backend changes are not exercised. Tasks for install / tests / sample-data are in the Command Palette →
*Run Task*. (Configs live in `.vscode/`.)

> Note on live data: `rpc.qubic.org` must be reachable from wherever the API/`build_report`
> runs. It is blocked inside the Cowork sandbox, but works from a normal machine — so live
> pulls run fine in your own VS Code / on a server.

### API reference (Swagger)

The API is FastAPI, so the interactive docs come with it — no extra setup:

| URL | What |
|---|---|
| `http://localhost:8000/docs` | **Swagger UI** — every endpoint with *Try it out* |
| `http://localhost:8000/redoc` | ReDoc — the same spec, easier to read |
| `http://localhost:8000/openapi.json` | OpenAPI spec (import into Postman/Insomnia, generate clients) |
| `http://localhost:8000/api` | plain JSON index of the endpoints |

**The endpoints, grouped by what they answer:**

| Group | Endpoints |
|---|---|
| **Report** | `/v1/report/latest`, `/v1/report/{epoch}`, `/v1/report/{epoch}/versions`, `/v1/report/{epoch}/snapshot.json`, `/v1/epochs`, `/v1/clusters/{epoch}` |
| **Metrics** | `/v1/metrics/timeseries`, `/v1/dashboard-data` |
| **Burn** | `/v1/burn/latest`, `/v1/burn/series?by=day\|epoch\|year`, `/v1/burn/contracts`, `/v1/burn/coverage` |
| **Mining** | `/v1/mining` (live reading), `/v1/mining/series` (stored history), `/v1/btc` (the BTC hours the task is built from, the colony's calls with ✓/✗, hit rates, the stored record, both rules' calls and the ranking of rebuilt networks by record), `/v1/btc/summary` (the same in a few lines, for e-ink readers and widgets), `/v1/btc/overview?group=hour|day|epoch|month` (BTC price, move and the colony's hit rate per period) |
| **Ticks** | `/v1/ticks/stream` (Server-Sent Events), `/v1/ticks/recent?after=` (the same, for polling), `/v1/ticks/{tick}` (one tick in full) |
| **Service** | `/v1/pulse`, `/v1/store`, `/v1/diagnostics` (*why is the report empty?*), `/v1/log` (worker tail), `/health` |

Every endpoint answers `503` rather than inventing a figure the store cannot back
(`tests/test_burn_page.py`, `tests/test_mining.py`). The API also never *writes*:
one writer, many readers — a rule with a history, since an API process running an
older build used to recompute epochs on request and overwrite the worker's
corrections behind its back (`tests/test_api_is_read_only.py`).

### Embedding in an explorer

A one-line widget, an iframe, or the raw JSON API — see [`docs/EMBEDDING.md`](docs/EMBEDDING.md)
and the live demo at `examples/embed-example.html` (or `http://localhost:8000/examples/embed-example.html`).


## Docker / Publishing

```bash
docker build -t andyqus/qubic_decentralization_report:latest .
docker push andyqus/qubic_decentralization_report:latest
```

The image bundles the API, the dashboard and the embed example, so one container
serves everything on port `8000`. It needs **no secrets** — the report is built purely
from public RPC data. The RPC cache lives in the volume under `/data`.

### Deployment for admins (Docker)

**1. Pull the image**

```bash
docker pull andyqus/qubic_decentralization_report:latest
```

(Alternatively build it yourself: `docker build -t andyqus/qubic_decentralization_report:latest .`)

**2. Put `docker-compose.yaml` + `.env.example` on the server**

Both files are in the repo and must reside in the same directory on the server.

**3. Optional settings** – there are **no mandatory secrets**: the report reads public RPC
data only, and has no login, no database and no uploads. Create the `.env` only if you
want to deviate from the defaults:

```bash
cp .env.example .env
```

```env
QUBIC_RPC_BASE=https://rpc.qubic.org
#QDR_REGISTRY=/data/pools.json
```

**4. Start**

```bash
docker compose up -d
```

Then open `http://<host>:8000/` — the dashboard is served directly and fetches the API
next to it. Health check: `http://<host>:8000/health`.

**5. HTTPS via reverse proxy** – explorers embed the widget from HTTPS pages, so the API
must be reachable over HTTPS too (a browser blocks mixed content otherwise). Minimal
Caddy setup next to the compose file:

```caddyfile
# /etc/caddy/Caddyfile
report.example.org {
    encode gzip
    reverse_proxy localhost:8000
}
```

```bash
sudo apt install -y caddy          # Debian/Ubuntu
sudo systemctl reload caddy        # certificate is obtained automatically
```

Caddy handles the Let's Encrypt certificate on its own. With nginx use a normal
`proxy_pass http://127.0.0.1:8000;` plus certbot.

The ticks page streams (`/v1/ticks/stream`, Server-Sent Events). The API sends
`X-Accel-Buffering: no`, which nginx honours; a proxy that buffers anyway does not
break the page — it hears nothing for 12 s and switches to polling
`/v1/ticks/recent` by itself.

**6. Keep it updated**

```bash
docker compose pull && docker compose up -d
docker image prune -f              # remove the superseded image
```

**Important for operation:**

- **One writer, many readers.** Only the ingest worker writes to the store; the
  API is a pure reader and never recomputes on request. That separation is load-
  bearing: an API process running an older build would otherwise rebuild epochs
  behind the worker's back and stamp them with its own `code_version`, undoing
  corrections the worker had just applied.
- **Two services, one volume.** `qubic_decentralization_report` serves the API and
  dashboard; `qubic_decentralization_report_ingest` keeps the store current — it
  backfills history on first start, refreshes the running epoch every
  `QDR_INGEST_INTERVAL` seconds, and seals each epoch as it closes. The API only ever
  reads what the worker writes, so without the worker the report never advances.
- **Network access:** both containers must reach `rpc.qubic.org` (or whatever
  `QUBIC_RPC_BASE` points at), and the worker additionally reaches `QDR_BOB_URL` for
  the epoch-end payouts. There is **no sample fallback**: figures shaped like real
  measurements are indistinguishable from them once rendered, and this report is read
  as a statement about the network. An unfilled store answers `503` and the dashboard
  says it is still building — it never shows a number nobody measured.
- **A deploy corrects itself.** Sealed epochs are normally immutable, but a fix
  that changes a published figure makes the epochs computed before it wrong, not
  done. Every worker start compares each epoch's `code_version` against the
  running code and re-derives whatever disagrees, so shipping new code is all it
  takes to retire the numbers it corrects — no `--force` by hand, nothing stale
  left on the page. The superseded computation is kept beside the new one
  (reports are keyed by `(epoch, code_version)`), so a changed number has a
  recorded before and after. Run it manually with
  `python scripts/ingest.py --refresh-stale`.
- **First start** takes a few minutes: the worker seals `QDR_BACKFILL_EPOCHS` (default
  10) epochs before the dashboard has anything to show. Watch it with
  `docker compose logs -f qubic_decentralization_report_ingest`.
- **Persistent data** lives in the named volume `qdr-data` → `/data`: the RPC cache and
  the SQLite store of sealed epochs. Inspect it with `docker volume inspect qdr-data`.
  Sealed epochs are re-derivable from a Bob node, so a backup is nice-to-have rather
  than critical — but re-deriving costs a backfill.
- The app listens on port `8000` inside the container (mapped to host `8000`). A reverse
  proxy (e.g. Caddy/Nginx) for HTTPS belongs in front of it, especially since explorers
  embedding the widget will load it over HTTPS.
- **CORS is open (`*`) by design** — the point is for third-party explorers to embed the
  report. The API is read-only (`GET` only), so there is nothing to protect against
  writes; do put a rate limit in the reverse proxy if you expose it publicly.
- **The registry** (`data/self_reporting/pools.json`) is baked into the image. To run
  your own without rebuilding, mount it and set `QDR_REGISTRY` — see the commented
  lines in `docker-compose.yaml`.
- The container runs as a **non-root user** (uid 10001). The named volume above gets the
  correct ownership automatically. If you switch to a host bind mount instead, run
  `sudo chown -R 10001:10001 <path>` once, otherwise the cache cannot be written.

## Configuration (environment variables)

| Variable | Purpose | Default |
|----------|---------|---------|
| `QUBIC_RPC_BASE` | Qubic RPC endpoint the report is built from | https://rpc.qubic.org |
| `DATA_DIR` | Storage for the RPC cache (`$DATA_DIR/raw`) | (local: `data/raw`) |
| `QDR_REGISTRY` | Path to the self-reporting registry | bundled `data/self_reporting/pools.json` |
| `QUBIC_ARBITRATOR` | Arbitrator identity used for revenue derivation | built-in default (**unverified** — run `ingest.py --verify-arbitrator`) |
| `QDR_DB` | Persistent store holding sealed epochs and history | `$DATA_DIR/qdr.db` (local: `data/qdr.db`) |
| `QDR_LIVE_MAX_AGE` | Seconds the running epoch may be stale before a request recomputes it | `300` |
| `QDR_BOB_URL` | Bob node carrying the epoch-end payouts (use your own node) | `https://bob.qubic.li/qubic` |
| `QDR_PULSE_TTL` | Seconds the live pulse is cached | `10` |
| `QDR_BOB_WS` | Bob WebSocket for the ticks page | derived from `QDR_BOB_URL` (`https://h/qubic` → `wss://h/ws/qubic`) |
| `QDR_BOB_URLS` | Bob nodes, preferred first. The ticks page replaces a node that freezes or falls behind; revenue, burns and the BTC tracker take the first one that has reached the epoch they need | `QDR_BOB_URL`, then `bob.qubic.li` and `bob.qubic.global` |
| `QDR_TICKS_BARE_WS` | Last resort when no Bob node delivers: tick numbers only (empty disables) | `wss://rt.qubic.li/live` |
| `QDR_TICKS_BUFFER` | Ticks kept in memory for late joiners and the detail view | `300` (~3 min) |
| `QDR_TICKS_IDLE` | Seconds without a viewer before the Bob connection is closed | `60` |
| `QDR_TICKS_STREAM_MAX` | Seconds one stream lives before the browser reconnects (and resumes) | `600` |
| `QDR_MINING_TTL` | Seconds a live mining reading is cached before the nodes are read again. The read runs in the background; until it is done, requests get the last reading | `30` |
| `QDR_MINING_SAMPLE_INTERVAL` | Seconds between mining samples written to the store by the ingest worker | `30` |
| `QDR_COLONY` | `0` switches off the colony tracker (rebuilding the ant colony's networks for the BTC calls). It holds a 512 MB pool and uses one CPU core for ~11 s per rebuilt solution; with four lineages that is up to ~30 min of one core per hour | `1` |
| `QDR_COLONY_WALKS` | Rebuilt solutions per tracker step for the best-score lineage (one step a minute) | `25` |
| `QDR_COLONY_LINES` | Lineages rebuilt per epoch: the best-score identity's and the next ones' (each identity's best tree). Every rebuilt network is a candidate for the accuracy rule | `4` |
| `QDR_COLONY_SIDE_WALKS` | Rebuilt solutions per step shared by the other lineages, a different one first each step | `10` |
| `QDR_COLONY_WALK_SECONDS`, `QDR_COLONY_SIDE_WALK_SECONDS` | Seconds of rebuilding per step after which no further solution is begun, for the best-score lineage and for the others (from epoch 246 one solution takes 10-30 s) | `300`, `120` |
| `QDR_COLONY_WINDOW_H` | Rolling window, in live hours, over which a network's forecast record is counted (CFB: not the whole epoch, models are retrained) | `48` |
| `QDR_COLONY_MIN_DECIDED` | Judged hours (hits + misses, abstentions not counted) a network needs before its record can choose it; until then the best-score network calls | `12` |
| `QDR_PREDICTION` | `0` switches off reading the core's official BTC count (message 84 for every computor and candidate, after each deadline) | `1` |
| `QDR_TRACKER` | `0` switches off the computors' warning signs (PRED_ANS logs read from a Bob node after every hour; on start the whole running epoch, about 25 minutes) | `1` |
| `QDR_PREDICTION_CANDIDATES` | Candidates (identities without a computor seat that published a solution this epoch) read besides the 676 computors, best score first | `2000` |
| `QDR_REPLAYER` | Path of the replayer binary (`tools/replayer`, built into the image); set, it is used for every epoch | by epoch: `/usr/local/bin/qdr-replay` from 246 on, `qdr-replay-lut` before |
| `QDR_BURN_BACKFILL_DAYS` | Days of burn history to count on start, from before the worker existed (see below) | `7` (one epoch; `0` disables) |
| `QDR_BURN_BACKFILL_CALLS` | Call budget for that backfill | `days x 300 + 100` (~270 calls buy one day) |
| `QDR_BURN_BACKFILL_INTERVAL` | Seconds between re-checks for a finished day that is still half-measured (an idle check costs no network call) | `3600` |

### Burn history: why the live scan alone cannot fill it

Tick logs carry no timestamp. The live scan therefore dates a burn by the moment
it watched it happen, which is only true near the chain head — so a fresh
deployment's burn series begins at its own cold start, and the burn page shows a
single partial day (the first pass covers ~10,000 ticks, roughly an hour, rather
than issuing ~1,400 heavy calls against a public node before the page shows
anything).

Older days are not lost, only unfilled: `/v1/ticks/{t}/tick-data` carries a real
wall-clock time, so a past tick can be dated by measurement rather than assumed
from a tick rate. The worker therefore keeps the last **4 days** (one epoch)
filled, and `QDR_BURN_BACKFILL_DAYS` changes or disables that:

```bash
docker run -e QDR_BURN_BACKFILL_DAYS=14 ...       # more history
docker run -e QDR_BURN_BACKFILL_DAYS=0 ...        # off
python scripts/ingest.py --burn-backfill --burn-backfill-days 4   # locally
```

It defaults to **on** despite costing a few hundred calls against a public node,
because the deployment this image serves is installed by a watcher that pulls the
image and sets no environment. An opt-in flag there could never be switched on,
and the burn page would stay at a single partial day permanently — a default
nobody can reach is not a choice. The cost is paid once per day of history, not
once per restart.

How much history is available at all is the node's decision, not this setting's:
measured 2026-09-20, `bob.qubic.li` retained **4.2 days** (its `initialTick` to
its current indexing tick). Asking for more is not an error — the window is
clamped to what the node still holds — but it cannot conjure ticks the node has
dropped.

A day of chain is ~134,000 ticks at the measured 1.55 ticks/s and one call
covers 500, so **a day costs ~270 calls**; the budget scales with the days asked
for unless `QDR_BURN_BACKFILL_CALLS` overrides it. A run that exhausts its budget
stops partway and is *not* recorded as done, so the next pass continues it.

It does not re-scan work already done, and it does not stop watching either.
Two questions, asked in that order:

- **"Is the last complete day in the report?"** — checked against the measurement
  itself: a day counts as done when its stored buckets cover ≥95% of that day's
  own measured tick span, the same threshold the chart uses for its `partial`
  flag, so the two can never disagree. Today is excluded, because it is still
  running and the live scan owns it.
- **"Did we already scan this stretch of chain?"** — a completed tick window is
  recorded in the store, so a host that reinstalls the image on every push does
  not re-scan the same ticks.

The day question has to come first, and not only for correctness: a new day lies
outside every recorded tick window, so the window marker alone would never notice
that midnight had turned the running day into a half-measured finished one. The
worker therefore re-checks every hour (`QDR_BURN_BACKFILL_INTERVAL`). An idle
check costs **one local SQLite query and no network call at all** — the gap check
runs before the tick window is resolved, which is itself ~20 RPC lookups.

A run that stopped early — at a gap Bob could not serve, or on its call budget —
is *not* recorded, so the next pass resumes it rather than leaving a silent hole.
`--burn-backfill-force` recounts a window already recorded as done, and
`--burn-status` prints what each day actually holds.

Until one whole day has been measured, the chart's Epoch and Year views stay
disabled: aggregating a partial day would draw an hour as though it were a full
period, and a bar is believed faster than the footnote under it is read.

### Mining history: why it is stored

Everything else in this report can be rebuilt from the chain. Live mining state
cannot: the colony figures are served from a node's peer port, not the RPC, and a
node answers what it looks like **right now**. A reading not taken is gone.

So the ingest worker samples it on a timer and writes it to the store, and the
mining page draws that stored series rather than whatever the browser happened to
see. Two consequences worth knowing:

* **Raw samples are windowed to the last two epochs** (~2 MB total, measured at
  0.8 MB per epoch). Two and not one, because `solution_count` resets to zero at
  an epoch boundary — a one-epoch window would delete the previous peak at exactly
  the moment the drop appears.
* **`mining_epochs` keeps one row per epoch forever** (~100 bytes per week):
  final count, peak, mean threshold. Pruning costs resolution, never history.
  Same split as `burn_buckets` (detail, windowed) and `burn_totals` (anchor,
  permanent).

Nothing is interpolated and nothing is back-filled before the first sample. A
gap in the curve is a gap in the measurement, and is shown as one.

## BTC page: changes

What people asked for in the Qubic community (Discord), what the page adapted on its own (for
example to a new qubic/core release; "Who" is then "This page"), and what came of it, oldest first. The same
list is at the bottom of the BTC page, in both languages. The reasons, with the quotes, are in
`docs/CONCEPT_BTC_RANKING.md` / `.de.md` (sections 1, 12, 13, 14, 15 and 16) and, for the warning signs,
`docs/CONCEPT_BTC_TRACKER.md` / `.de.md`.

**Per qubic/core release:** [`docs/CORE_RELEASES.md`](docs/CORE_RELEASES.md) /
[`.de.md`](docs/CORE_RELEASES.de.md) lists every core release since v1.314.0 — what changed in the
core, what this page changed for it, which of our versions did it, and what is checked for every new
release. Read it to see why the page was changed when.

### English

| Date | Who | Asked for | What came of it | Version |
|---|---|---|---|---|
| 2026-11-24 | Come-from-Beyond | The call should come from the network that predicts best, not the best score | Networks judged on hours they could not know, over a rolling 48-hour window (CFB: a number "from practice"); "?" is an abstention | v0.17.0 |
| 2026-11-25 | QubicChurch | Is the core's own count (v1.314.0) the official one? | Answered by explaining the core's count and how it differs from ours; no code change at that time | – |
| 2026-12-03 | Martis | A 55 % majority? Which hour are the calls for? | The core's official count beside our calls, never mixed in; the computor vote with "% agree" and the 55 % mark (from qubic.church, not a core rule) | v0.18.0, v0.18.1 |
| 2026-12-05 | neener neener, odbashWizard, QubicMaxi | A 24-hour window instead of 48 hours; an ensemble that can stay out; why the official #1 never made our calls | Recomputed on the official answers: 24 hours did worse than 48, ensembles showed no robust gain, so nothing was changed. The #1 was never among the networks this page rebuilds (they are picked by score) | – |
| 2026-12-05 | QubicChurch | The official #1 does not use the extra 9 minutes and also gets its "up" calls right | Checked: its up calls are right (12 of 17), and as far as we can see its answers were set in advance. Our earlier statement was corrected in public; its next 88 answers were stored for a test | – |
| 2026-12-06 | Come-from-Beyond | Epoch 243: answers 60 minutes before the result; the most accurate model of the last 24 hours instead of an ensemble; candidates included | The page follows the new deadline, reads candidates too, and shows the 24-hour leader beside the vote and the official #1 (our reading; the core does not compute it) | v0.19.0 |
| 2026-12-08 | Come-from-Beyond | Answered our questions on the 24-hour rule: ask the core devs where it is computed; a skipped prediction counts as wrong; a tie is decided by checking 25 hours, then 26, 27 … | Built into the 24-hour leader as he said. Where Qubic computes or publishes it is still open | v0.19.0 |
| 2026-12-08 | Come-from-Beyond | On our question to the core developers: the core sorts the networks by accuracy over the whole epoch; the last 24 hours are part of it, so the core's code can be used | So there is no separate 24-hour prediction to read. This page computes it from the core's own answers, as before; no code change | – |
| 2026-12-09 | Come-from-Beyond | Networks are retrained, so do not show accuracy over the whole epoch; take only the last 100 candles (hours) | A panel of its own, "The last 100 hours": the 10 best identities, computors and candidates, over the last 100 counted hours. Everything else on the page stays as it was | v0.20.0 |
| 2026-12-09 | Come-from-Beyond | Asked whether the prediction can then be used only from Sunday to Wednesday: "Yes, because we reset models. But after IPO it will be deployed for permanent retraining." IPO date asked: "14th April" | Noted: the models start anew every epoch (Wednesday), and the 100-hour window is full from about Sunday. To be checked again after the IPO; no code change | – |
| 2026-12-16 | This page (own adaptation) | Epoch 244 runs on qubic/core v1.317.1, which rebuilt the mining networks (PR #1104): 128 neurons instead of 1024, 2 neighbours instead of 3, every neuron starts at "unknown", neuron 0 is the output, only the wiring is mutated. Our rebuilt networks no longer matched the errors the nodes logged, so the page showed no call from the epoch change on (on purpose, rather than a wrong one) | The network rebuild (`tools/replayer`) follows v1.317.1 and again matches qubic/core's own reference values exactly. The official count, the vote and the 100-hour panel were not affected; the last hours before each epoch change still get no call (unchanged in the core) | v0.20.2 |
| 2026-12-16 | Come-from-Beyond | Replying to our post that the page shows calls again in epoch 244: "First 24 hours are just pretraining" | The first 24 hours of each epoch are marked as "pretraining": under the calls at the top and in the hour-by-hour tape (amber edge). Still shown and counted in the hit rates as before | v0.21.0 |
| 2026-12-23 | Come-from-Beyond | Heads-up for epoch 245: "next epoch we are testing a new design of Intelligent Tissue, your call selection methods may stop working" — "Even if they don't stop there may be a significant change in their efficiency" | Checked the same morning: the new design is qubic/core v1.318.0, released for epoch 245; the page was adapted before the epoch change (next row). Whether the hit rates change can only be seen in the data, from about Sunday | v0.22.0 |
| 2026-12-23 | This page (own adaptation) | Epoch 245 runs on qubic/core v1.318.0: (1) each step now updates the neurons one after another, so a neuron already sees the new value of a lower-numbered neighbour (PR #1109); (2) a candidate's network answers only with at most 4100 errors, computors still 8760; (3) when the candidates' places are full, a better candidate pushes out the worst one, which loses its counted hours (PR #1113). Without (1) the page would have shown no call from the epoch change on | The network rebuild (`tools/replayer`) follows v1.318.0 and matches qubic/core's new reference values exactly; the page names the candidates' threshold; a pushed-out candidate counts only up to its last hour in the core's table, the hours before stay as they were. Details: `docs/CORE_RELEASES.md` | v0.22.0 |
| 2026-12-23 | Come-from-Beyond, MrUnHappyX | MrUnHappyX asked how cheating computors are to be stopped. CFB: "Don't need to prevent cheating, BPP explorers should filter out cheaters"; "We cannot include anti-cheat into core code". Later: over a whole week a single model is near 50 %; "It's still unclear how long winning streaks are, 4 hours? 2 days?" | A panel of its own, "Warning signs", read from the core's PRED_ANS logs: per computor its hit rates over the last 24/48/100 hours, the error of the network answering now, whether it got better, its new solutions and networks, and notes (weak network, no new solution in 24 h, old network sent again). For the whole network: fresh against old answers and a streak test. Warning signs, never a verdict; nothing else on the page changes. Epoch 244: fresh 50.5 %, a day ahead 49.5 %; no streak carried into the next hour. Concept: `docs/CONCEPT_BTC_TRACKER.md` | v0.23.0 |
| 2026-12-24 | Come-from-Beyond, QubicChurch | CFB: "One of the ways to detect cheating models: almost all links from one neuron to another will be going to the neighbor with LOWER/HIGHER (depends on cheating method) index." QubicChurch checked 1172 models of epochs 239–245 and found links both ways, roughly half and half; CFB: "I don't see it, just saying it may be used to detect some cheating tricks". | Checked: the direction matters only since epoch 245. The best networks of the 25 best identities of epoch 245, rebuilt: 44.0–53.6 % of links to a lower index (mean 50.1 %), 0–5 of 256 to exactly k−1 / k+1 — like random wiring, nothing suspicious. Built: the "Warning signs" panel counts the links of every network the page rebuilds and notes ≥ 90 % in one direction. Concept: `docs/CONCEPT_BTC_TRACKER.md` §4b | v0.24.0 |
| 2026-12-26 | Come-from-Beyond, QubicChurch | CFB: "Let's use Intelligent Tissue for post-processing of computors' models answers and let that IT derive the calls"; later: "Computors produce raw data which need to be interpreted to generate colony's call. So far we have been using different formulas. I'm coding ANN now which will be doing that instead." For test training he asked for the answers of all 676 computors in hours 24–123 of epoch 244 and the real price moves of at least 0.5 %. QubicChurch delivered both tables the same morning. | Checked against our own copy of the core's logs (saved 23 Dec) and the prices stored on-chain: the price table matches in all 100 hours, and 14 computors without a network in both. 28 of the 100 hours moved by 0.5 % or more. Nothing to change on this page: the network that is to make the calls does not exist yet. | – |
| 2026-12-26 | Come-from-Beyond | "Exclude missing hours from any result, otherwise it will taint it making the result useless from scientific point of view" | Hours in which the network stood still no longer count in any hit rate, window or ranking computed here: our calls, the 48-hour choice of the network, the vote, the 24-hour leader, the last 100 hours and the warning signs. They are recognised by their price being stored less than 100 ticks after the hour before; on 25 Dec these are the 7 hours from 13:00 to 20:00 UTC. The hour-by-hour tape shows them hatched. The core's own ranking still contains them, because the core counted them. | v0.25.0 |
| 2026-12-26 | This page (own adaptation) | After the standstill of 25 Dec this page showed almost no calls, and on 26 Dec it did not answer for a while. | Cause: the server ran out of memory. The mining messages in the network's logs have grown so much that reading them for the burn page took up to 250 MB at a time, and the calls had to wait for it after every restart. Now the logs are read in small parts, the calls no longer wait, and the status check no longer counts millions of rows. No figure changes. The missed calls stay missing: a call is only valid if it was fixed before its hour. Links to a single panel now open in the right place. | v0.25.1 |
| 2026-12-26 | This page (own adaptation) | After v0.25.1 the calls and the warning signs were still missing, and the page stopped answering again. | Cause: one database question used the wrong index. For each of the 676 computors it read through all solutions of the epoch, millions of them, and everything else had to wait. The solutions now have a compact file of their own per epoch, and their sums are kept while storing. In a test with 1.7 million solutions the questions took hundredths of a second, and the database shrank from 468 to 112 MB. The results are the same. An epoch that is over is condensed, not deleted: every identity's best network and every network that answered an hour stay with their lineage and can be rebuilt, and every hour's answers stay too; until now both were deleted after two epochs. | v0.25.2 |
| 2026-12-26 | This page (own adaptation) | The database had grown to several gigabytes and the disk was filling up. | The balances of the computors are read every 5 minutes, and every reading had a row of its own although the balance rarely changes. Now equal readings share one row that says from when to when it was seen. No value is lost: in a test every single reading gave the same answer as before. The database also gives unused space back only if the disk has room for it. | v0.25.3 |
| 2026-12-28 | Come-from-Beyond | Announcement for epoch 246: "Next epoch we are testing extrapolation capability of the colony by disabling it on individual level" — "If colony doesn't possess extrapolation skill the predictions should collapse to coin flip" | Checked in qubic/core on 29 Dec, before the release: all neurons now compute the same (a + b) % 3, and only the wiring still differs (PR #1118). We take this to be what he means; the code gives no reason. The page was prepared for it (next entry). A hit rate near 50 % for a single network would be the expected result in this epoch. | v0.26.0 |
| 2026-12-29 | Come-from-Beyond | "You should change your BPP explorers to accommodate to another format of mining solutions. In a few epochs we are getting UP/DOWN/UNKNOWN instead of UP/DOWN." | Checked on 29 and 30 Dec: not in qubic/core yet. The page will be adapted once the rules are public. | – |
| 2026-12-30 | This page (own adaptation) | Epoch 246 runs on qubic/core v1.319.0: the networks lose their lookup tables, a solution walks 50,000 mutations instead of 1,000 and is accepted with at most 4110 errors instead of 4350, and a candidate answers with every accepted solution again. Without a change the page would show no call from the epoch change on, and rebuilding one solution with qubic/core's reference code would take over four minutes. | Adapted before the epoch change: the network rebuild (`tools/replayer`) knows the new design and tries 256 networks at once, which takes 10 to 30 seconds per solution on a desktop PC. It matches qubic/core's new reference values exactly, down to the network itself. The old rebuild stays in for the rest of epoch 245. The note "answers with more than 4100 errors" among the warning signs is gone from epoch 246 on, because candidates no longer have a limit of their own. Our call rule and the official count are unchanged. Details: `docs/CORE_RELEASES.md` | v0.26.0 |
| 2026-12-30 | Come-from-Beyond | On epoch 246, whose networks compute only linearly: he expects them to lose their extrapolation skill, and "if your explorers show anything far from 50% accuracy then there is an unidentified mechanism in your colony prediction formula which requires a closer look". | Checked: we ran coin-toss answers through this page's real formulas for 63 made-up epochs. All stayed at 50 %: the vote 49.8 %, the 24-hour leader 50.2 %, the official #1 51.0 %, our own call 50.8 %. So the formulas push the hit rate neither up nor down, and nothing was changed in them. With the roughly 160 calls of one epoch, luck alone gives anything from about 42 to 58 %. A list of the best is different: picked from hundreds of identities, the first of "The last 100 hours" reached about 67 % with coin tosses. That panel now says so. | v0.26.1 |
| 2026-12-30 | This page (own adaptation) | After the change to epoch 246 this page and the mining page took up to 98 seconds to load. | Cause: the page waited until Qubic nodes had answered, and several of them stayed silent. Now the server reads the nodes in the background and shows the last reading at once; if that is older than 3 minutes, the page says so. Nodes that have just answered are asked first. No figure changes. | v0.26.1 |

### Deutsch

| Datum | Wer | Gewünscht | Was daraus wurde | Version |
|---|---|---|---|---|
| 2026-11-24 | Come-from-Beyond | Der Tipp soll vom Netz kommen, das am besten vorhersagt, nicht vom besten Score | Netze werden auf Stunden bewertet, die sie nicht kennen konnten, über ein gleitendes 48-Stunden-Fenster (CFB: eine Zahl „aus der Praxis“); „?“ ist eine Enthaltung | v0.17.0 |
| 2026-11-25 | QubicChurch | Ist die eigene Zählung des Cores (v1.314.0) die offizielle? | Beantwortet mit einer Erklärung der Core-Zählung und wie sie sich von unserer unterscheidet; damals keine Code-Änderung | – |
| 2026-12-03 | Martis | Eine 55-%-Mehrheit? Für welche Stunde gelten die Tipps? | Die offizielle Zählung des Cores neben unseren Tipps, nie vermischt; die Computor-Abstimmung mit „% einig“ und der 55-%-Marke (von qubic.church, keine Regel des Cores) | v0.18.0, v0.18.1 |
| 2026-12-05 | neener neener, odbashWizard, QubicMaxi | 24-Stunden- statt 48-Stunden-Fenster; ein Ensemble, das aussetzen kann; warum die offizielle Nr. 1 bei uns nie tippte | Auf den offiziellen Antworten nachgerechnet: 24 Stunden schnitten schlechter ab als 48, Ensembles ohne belastbaren Vorteil, deshalb keine Änderung. Die Nr. 1 war nie unter den Netzen, die diese Seite nachbaut (sie werden nach Score ausgesucht) | – |
| 2026-12-05 | QubicChurch | Die offizielle Nr. 1 nutzt die zusätzlichen 9 Minuten nicht und trifft auch bei „rauf“ | Geprüft: Ihre Up-Tipps stimmen (12 von 17), und soweit wir sehen, standen ihre Antworten im Voraus fest. Unsere frühere Aussage wurde öffentlich korrigiert; ihre nächsten 88 Antworten wurden für einen Test gespeichert | – |
| 2026-12-06 | Come-from-Beyond | Epoche 243: Antworten 60 Minuten vor dem Ergebnis; das genaueste Modell der letzten 24 Stunden statt eines Ensembles; Kandidaten eingeschlossen | Die Seite folgt der neuen Frist, liest auch Kandidaten und zeigt den 24-Stunden-Besten neben der Abstimmung und der offiziellen Nr. 1 (unsere Umsetzung; der Core berechnet das nicht selbst) | v0.19.0 |
| 2026-12-08 | Come-from-Beyond | Beantwortete unsere Fragen zur 24-Stunden-Regel: wo sie berechnet wird, wissen die Core-Entwickler; eine ausgelassene Vorhersage zählt als falsch; bei Gleichstand 25 Stunden prüfen, dann 26, 27 … | So in den 24-Stunden-Besten eingebaut. Wo Qubic ihn berechnet oder veröffentlicht, ist noch offen | v0.19.0 |
| 2026-12-08 | Come-from-Beyond | Zu unserer Frage an die Core-Entwickler: Der Core sortiert die Netze nach Trefferquote über die ganze Epoche; die letzten 24 Stunden sind darin enthalten, also kann man den Code des Cores nutzen | Eine eigene 24-Stunden-Vorhersage zum Auslesen gibt es also nicht. Diese Seite berechnet sie wie bisher aus den Antworten des Cores; keine Code-Änderung | – |
| 2026-12-09 | Come-from-Beyond | Die Netze werden neu trainiert, deshalb keine Trefferquote über die ganze Epoche zeigen; nur die letzten 100 Kerzen (Stunden) nehmen | Ein eigenes Panel „Die letzten 100 Stunden“: die 10 besten Identitäten, Computors und Kandidaten, über die letzten 100 gezählten Stunden. Alles andere auf der Seite bleibt, wie es war | v0.20.0 |
| 2026-12-09 | Come-from-Beyond | Auf die Frage, ob man die Vorhersage dann nur von Sonntag bis Mittwoch nutzen kann: „Yes, because we reset models. But after IPO it will be deployed for permanent retraining.“ Auf die Frage nach dem IPO: „14th April“ | Vermerkt: Die Modelle beginnen jede Epoche (Mittwoch) neu, das 100-Stunden-Fenster ist ab etwa Sonntag voll. Nach dem IPO erneut prüfen; keine Code-Änderung | – |
| 2026-12-16 | Diese Seite (eigene Anpassung) | Epoche 244 läuft auf qubic/core v1.317.1, das die Mining-Netze umgebaut hat (PR #1104): 128 statt 1024 Neuronen, 2 statt 3 Nachbarn, alle Neuronen starten bei „unbekannt“, Neuron 0 ist die Ausgabe, verändert wird nur noch die Verdrahtung. Unsere nachgebauten Netze passten nicht mehr zu den Fehlerwerten der Knoten, deshalb zeigte die Seite seit dem Epochenwechsel keinen Tipp (mit Absicht, statt eines falschen) | Der Nachbau der Netze (`tools/replayer`) folgt v1.317.1 und trifft wieder genau die Referenzwerte von qubic/core. Offizielle Zählung, Abstimmung und 100-Stunden-Panel waren nicht betroffen; die letzten Stunden vor jedem Epochenwechsel bekommen weiterhin keinen Tipp (im Core unverändert) | v0.20.2 |
| 2026-12-16 | Come-from-Beyond | Als Antwort auf unseren Beitrag, dass die Seite in Epoche 244 wieder Tipps zeigt: „First 24 hours are just pretraining“ | Die ersten 24 Stunden jeder Epoche sind als „Vortraining“ markiert: unter den Tipps oben und im Stundenstreifen (oranger Rand). Weiterhin angezeigt und in den Trefferquoten gezählt wie bisher | v0.21.0 |
| 2026-12-23 | Come-from-Beyond | Vorwarnung für Epoche 245: „next epoch we are testing a new design of Intelligent Tissue, your call selection methods may stop working“ — „Even if they don't stop there may be a significant change in their efficiency“ | Am selben Morgen geprüft: Das neue Design ist qubic/core v1.318.0, veröffentlicht für Epoche 245; die Seite wurde vor dem Epochenwechsel angepasst (nächste Zeile). Ob sich die Trefferquoten ändern, zeigen erst die Daten, etwa ab Sonntag | v0.22.0 |
| 2026-12-23 | Diese Seite (eigene Anpassung) | Epoche 245 läuft auf qubic/core v1.318.0: (1) jeder Schritt aktualisiert die Neuronen jetzt nacheinander, ein Neuron sieht also schon den neuen Wert eines Nachbarn mit kleinerer Nummer (PR #1109); (2) das Netz eines Kandidaten antwortet nur noch mit höchstens 4100 Fehlern, Computoren weiter 8760; (3) sind die Plätze der Kandidaten voll, verdrängt ein besserer Kandidat den schlechtesten, der dabei seine gezählten Stunden verliert (PR #1113). Ohne (1) hätte die Seite ab dem Epochenwechsel keinen Tipp gezeigt | Der Nachbau der Netze (`tools/replayer`) folgt v1.318.0 und trifft die neuen Referenzwerte von qubic/core exakt; die Seite nennt die Schwelle der Kandidaten; ein verdrängter Kandidat zählt nur bis zu seiner letzten Stunde in der Tabelle des Cores, die Stunden davor bleiben, wie sie waren. Details: `docs/CORE_RELEASES.de.md` | v0.22.0 |
| 2026-12-23 | Come-from-Beyond, MrUnHappyX | MrUnHappyX fragte, wie schummelnde Computors gestoppt werden. CFB: „Don't need to prevent cheating, BPP explorers should filter out cheaters“; „We cannot include anti-cheat into core code“. Später: Über eine ganze Woche liegt ein einzelnes Modell bei etwa 50 %; „It's still unclear how long winning streaks are, 4 hours? 2 days?“ | Ein eigenes Panel „Warnzeichen“, gelesen aus den PRED_ANS-Logs des Cores: pro Computor die Trefferquoten über die letzten 24/48/100 Stunden, die Fehler des Netzes, das gerade antwortet, ob er besser wurde, seine neuen Lösungen und Netze, dazu Hinweise (schwaches Netz, keine neue Lösung in 24 h, altes Netz erneut geschickt). Für das ganze Netz: frische gegen alte Antworten und ein Strähnen-Test. Warnzeichen, nie ein Urteil; sonst ändert sich nichts auf der Seite. Epoche 244: frisch 50,5 %, einen Tag vorher 49,5 %; keine Strähne trug in die nächste Stunde. Konzept: `docs/CONCEPT_BTC_TRACKER.de.md` | v0.23.0 |
| 2026-12-24 | Come-from-Beyond, QubicChurch | CFB: „One of the ways to detect cheating models: almost all links from one neuron to another will be going to the neighbor with LOWER/HIGHER (depends on cheating method) index.“ QubicChurch prüfte 1172 Modelle der Epochen 239–245 und fand Verbindungen in beide Richtungen, etwa halb und halb; CFB: „I don't see it, just saying it may be used to detect some cheating tricks“. | Geprüft: Die Richtung zählt erst seit Epoche 245. Die besten Netze der 25 besten Identitäten von Epoche 245, nachgebaut: 44,0–53,6 % der Verbindungen zu kleinerer Nummer (Schnitt 50,1 %), 0–5 von 256 genau zu k−1 / k+1 — wie bei zufälliger Verdrahtung, nichts Auffälliges. Umgesetzt: Das Panel „Warnzeichen“ zählt die Verbindungen jedes Netzes, das die Seite nachbaut, und vermerkt ≥ 90 % in eine Richtung. Konzept: `docs/CONCEPT_BTC_TRACKER.de.md` §4b | v0.24.0 |
| 2026-12-26 | Come-from-Beyond, QubicChurch | CFB: „Let's use Intelligent Tissue for post-processing of computors' models answers and let that IT derive the calls“; später: „Computors produce raw data which need to be interpreted to generate colony's call. So far we have been using different formulas. I'm coding ANN now which will be doing that instead.“ Zum Testtraining bat er um die Antworten aller 676 Computoren in den Stunden 24–123 der Epoche 244 und um die echten Kursbewegungen ab 0,5 %. QubicChurch lieferte beide Tabellen am selben Morgen. | Mit unserer eigenen Kopie der Core-Logs (gesichert am 23.12.) und den on-chain gespeicherten Kursen verglichen: Die Kurstabelle stimmt in allen 100 Stunden überein, und in beiden sind es 14 Computoren ohne Netz. 28 der 100 Stunden bewegten sich um mindestens 0,5 %. Auf dieser Seite ist nichts zu ändern: Das Netz, das die Tipps machen soll, gibt es noch nicht. | – |
| 2026-12-26 | Come-from-Beyond | „Exclude missing hours from any result, otherwise it will taint it making the result useless from scientific point of view“ | Stunden, in denen das Netzwerk stillstand, zählen in keiner hier berechneten Trefferquote, keinem Fenster und keiner Rangliste mehr: unsere Tipps, die 48-Stunden-Auswahl des Netzes, die Abstimmung, der 24-Stunden-Beste, die letzten 100 Stunden und die Warnzeichen. Erkannt werden sie daran, dass ihr Kurs weniger als 100 Ticks nach der Stunde davor gespeichert wurde; am 25.12. sind das die 7 Stunden von 13:00 bis 20:00 UTC. Der Stundenstreifen zeigt sie schraffiert. Die eigene Rangliste des Cores enthält sie weiter, weil der Core sie gezählt hat. | v0.25.0 |
| 2026-12-26 | Diese Seite (eigene Anpassung) | Nach dem Stillstand vom 25.12. zeigte diese Seite fast keine Tipps, und am 26.12. antwortete sie zeitweise nicht. | Ursache: Dem Server ging der Arbeitsspeicher aus. Die Mining-Meldungen in den Logs des Netzwerks sind so stark gewachsen, dass das Lesen für die Burn-Seite bis zu 250 MB auf einmal brauchte, und nach jedem Neustart mussten die Tipps darauf warten. Jetzt werden die Logs in kleinen Teilen gelesen, die Tipps warten nicht mehr, und die Statusprüfung zählt keine Millionen Zeilen mehr. Keine Zahl ändert sich. Die verpassten Tipps bleiben leer: Ein Tipp gilt nur, wenn er vor seiner Stunde feststand. Links auf ein einzelnes Panel öffnen jetzt an der richtigen Stelle. | v0.25.1 |
| 2026-12-26 | Diese Seite (eigene Anpassung) | Auch nach v0.25.1 fehlten die Tipps und die Warnzeichen, und die Seite antwortete wieder nicht mehr. | Ursache: Eine Datenbankabfrage nutzte den falschen Index. Für jeden der 676 Computoren las sie alle Lösungen der Epoche durch, also Millionen, und alles andere musste warten. Die Lösungen haben jetzt je Epoche eine eigene, kompakte Datei, und ihre Summen werden beim Speichern mitgeführt. Im Test mit 1,7 Millionen Lösungen dauerten die Abfragen nur noch Hundertstelsekunden, und die Datenbank schrumpfte von 468 auf 112 MB. Die Ergebnisse sind dieselben. Eine vergangene Epoche wird zusammengefasst statt gelöscht: Das beste Netz jeder Identität und jedes Netz, das eine Stunde beantwortet hat, bleiben mit ihrem Stammbaum erhalten und lassen sich nachbauen, ebenso alle Antworten jeder Stunde. Bisher wurde beides nach zwei Epochen gelöscht. | v0.25.2 |
| 2026-12-26 | Diese Seite (eigene Anpassung) | Die Datenbank war auf mehrere Gigabyte gewachsen, und die Platte lief voll. | Die Kontostände der Computoren werden alle 5 Minuten gelesen, und jedes Lesen bekam eine eigene Zeile, obwohl sich der Stand selten ändert. Jetzt teilen sich gleiche Stände eine Zeile, die sagt, von wann bis wann sie galten. Kein Wert geht verloren: Im Test gab jeder einzelne Stand dieselbe Antwort wie vorher. Außerdem gibt die Datenbank ungenutzten Platz nur zurück, wenn auf der Platte genug Raum dafür ist. | v0.25.3 |
| 2026-12-28 | Come-from-Beyond | Ankündigung für Epoche 246: „Next epoch we are testing extrapolation capability of the colony by disabling it on individual level“ — „If colony doesn't possess extrapolation skill the predictions should collapse to coin flip“ | Am 29.12. vor der Veröffentlichung im qubic/core geprüft: Alle Neuronen rechnen jetzt dasselbe, (a + b) % 3, nur die Verdrahtung unterscheidet sich noch (PR #1118). Das ist vermutlich damit gemeint; eine Begründung steht nicht im Code. Die Seite wurde darauf vorbereitet (nächster Eintrag). Eine Trefferquote um 50 % für ein einzelnes Netz wäre in dieser Epoche das erwartete Ergebnis. | v0.26.0 |
| 2026-12-29 | Come-from-Beyond | „You should change your BPP explorers to accommodate to another format of mining solutions. In a few epochs we are getting UP/DOWN/UNKNOWN instead of UP/DOWN.“ | Am 29. und 30.12. geprüft: noch nicht im qubic/core. Die Seite wird angepasst, sobald die Regeln öffentlich sind. | – |
| 2026-12-30 | Diese Seite (eigene Anpassung) | Epoche 246 läuft auf qubic/core v1.319.0: Die Netze verlieren ihre Rechentabellen, eine Lösung durchläuft 50.000 statt 1.000 Mutationen und wird erst mit höchstens 4110 statt 4350 Fehlern angenommen, und Kandidaten antworten wieder mit jeder angenommenen Lösung. Ohne Anpassung zeigte die Seite ab dem Epochenwechsel keinen Tipp, und der Nachbau einer einzigen Lösung mit dem Referenzcode von qubic/core würde über vier Minuten dauern. | Vor dem Epochenwechsel angepasst: Der Nachbau der Netze (`tools/replayer`) kennt das neue Design und probiert 256 Netze auf einmal; auf einem Desktop-PC dauert eine Lösung damit 10 bis 30 Sekunden. Er trifft die neuen Referenzwerte von qubic/core genau, bis hin zum Netz selbst. Der alte Nachbau bleibt für den Rest von Epoche 245 drin. Der Hinweis „antwortet mit mehr als 4100 Fehlern“ bei den Warnzeichen entfällt ab Epoche 246, weil Kandidaten keine eigene Grenze mehr haben. Unsere Tipp-Regel und die offizielle Zählung sind unverändert. Details: `docs/CORE_RELEASES.de.md` | v0.26.0 |
| 2026-12-30 | Come-from-Beyond | Zu Epoche 246, deren Netze nur noch linear rechnen: Er erwartet, dass sie die Fähigkeit zur Extrapolation verlieren, und „if your explorers show anything far from 50% accuracy then there is an unidentified mechanism in your colony prediction formula which requires a closer look“. | Geprüft: Wir haben Münzwurf-Antworten für 63 erfundene Epochen durch die echten Formeln dieser Seite geschickt. Alle blieben bei 50 %: die Abstimmung 49,8 %, der 24-Stunden-Beste 50,2 %, die offizielle Nr. 1 51,0 %, unser eigener Tipp 50,8 %. Die Formeln verschieben die Trefferquote also weder nach oben noch nach unten, und an ihnen wurde nichts geändert. Bei den rund 160 Tipps einer Epoche ergibt allein der Zufall etwa 42 bis 58 %. Bei einer Bestenliste ist das anders: Aus Hunderten Identitäten ausgesucht, kam der Erste von „Die letzten 100 Stunden“ mit Münzwürfen auf etwa 67 %. Das steht jetzt auch an diesem Panel. | v0.26.1 |
| 2026-12-30 | Diese Seite (eigene Anpassung) | Nach dem Wechsel zu Epoche 246 brauchten diese Seite und die Mining-Seite bis zu 98 Sekunden zum Laden. | Ursache: Die Seite wartete, bis Qubic-Nodes geantwortet hatten, und mehrere blieben stumm. Jetzt liest der Server die Nodes im Hintergrund und zeigt sofort die letzte Messung; ist sie älter als 3 Minuten, steht es auf der Seite. Nodes, die gerade geantwortet haben, werden zuerst gefragt. Keine Zahl ändert sich. | v0.26.1 |

## Status

Running live at **https://report.qubic.tools** — four pages, 232 tests, version 0.7.0.

**v0.7** keeps the burn history current and gives the pages one visual system:

- **The backfill re-checks instead of running once.** Midnight turns the running
  day into a finished one that only the live scan's slice covers, and no recorded
  tick window can notice that — so the report would have stopped growing the day
  after deployment. It now asks "is the last complete day in the report?" hourly,
  against the measurement itself, and an idle check costs no network call.
- **Panels and tiles carry an accent**, borrowed from dividends.qubic.tools and
  measured off its rendered DOM rather than guessed: a 160° wash and a border in
  the same hue, half strength on large panels. The palette needed no change —
  both apps already used MudBlazor's `#7e6fff` and `#4ee0fc`.
- **Epoch and year views stay locked** until one whole day is measured, because
  aggregating a partial day draws an hour as though it were a full period.

**v0.6** added the burn measurement and moved the design into one stylesheet:

- **Burned supply per day and per contract.** The RPC publishes one cumulative counter
  that only steps at an epoch boundary, so a daily figure has to be counted from a node's
  own burn events. Two event shapes are counted and reported separately, because they
  answer different questions: transfers to the burn address (netted, since most
  1,000,000 QU round trips come straight back) and `BURNING` events, which are the only
  source that says what a burn was *for*.
- **Historical backfill.** Tick logs carry no timestamp, so the live scan can only date
  what it watches happen and a new deployment's series began at its own cold start.
  `/v1/ticks/{t}/tick-data` carries a real wall-clock time, so past ticks are dated by
  bisection — ~20 lookups per day boundary, no tick-rate assumption anywhere. The worker
  fills the last 4 days on start and re-checks hourly, so a finished day cannot be left
  half-measured.
- **Coverage is a measurement over a measurement.** A day's denominator is that day's own
  measured tick span, not a constant: the real rate averages 1.55 ticks/s and varies 29%
  between days, which used to make complete days report 50-65% coverage.

**v0.5** added the live mining page and the worker's mining sampler. **v0.4** made the
image run its own ingest and follow the host's container conventions, and kept the service
serving when the data volume cannot be written. **v0.3** made a deploy retire the figures
its own code corrects: every start re-derives epochs computed by an older `code_version`.
`/v1/log` and `/log.html` came alongside, so an operator without shell access can tell
"still building" from "broken".

**v0.2** reworked the analysis after community feedback (see
[`docs/CONCEPT.md`](docs/CONCEPT.md) §7.1):

- **On-chain linkage is now the primary attribution layer**, not an optional hook. Slots
  are `unattributed` only when the ledger shows no link — every report states its
  `linkage_coverage` so a reader can tell resolved from assumed.
- **Full transaction tracking** for revenue: epoch-scoped tick windows, exhaustive
  pagination, reconciliation, and a `revenue_provenance` block so a third party can locate
  a divergence rather than argue about totals.
- **Persistent history**: closed epochs are sealed in a SQLite store and served from disk;
  only the running epoch touches the network. Recomputes under a new `code_version` land
  beside the old ones instead of overwriting them.

- **Forward-compatible by design**: no network constant is hardcoded (the UI language files
  use `{slots}` / `{epoch}` placeholders filled from live data, so translations never go
  stale), new pools need no code change, unknown confidence levels degrade honestly, and API
  responses stay a constant size as history grows. Covered by `tests/test_forward_compat.py`.

### Live-chain findings (2026-09-07)

Running the pipeline against the live network produced substantive results, recorded in
[`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md) §6–§8.

**Per-computor revenue is not exposed by the public RPC.** The arbitrator identity carried
since v0.1 paid **0 of 676** computors, and scanning ~4,500 transactions per computor across a
full epoch found no inbound payments — what computor identities emit is `amount = 0` solution
submissions. Revenue is credited by protocol-level emission, so "track the arbitrator's
payouts" cannot work against the public RPC however completely it paginates.

**A Bob node has it.** Bob keeps the full event log, including the virtual end-epoch tick
where the protocol credits every computor. One call per epoch
(`qubic_getEndEpochLogs`) returns the settlement, and history reaches back to at least epoch
220 — so the report starts with real history instead of from zero:

| Epoch | Computors paid | Revenue |
|---|---|---|
| 225 | 676 / 676 | 357,094,835,754 QU |
| 226 | 676 / 676 | 360,401,553,845 QU |
| 227 | 676 / 676 | 180,603,819,833 QU |
| 228 | 676 / 676 | 178,477,462,349 QU |

Set `QDR_BOB_URL` to your own node (RPC port 40420) rather than depending on the public one.
Balance deltas from our own snapshots remain the fallback when no Bob node is reachable.

**No on-chain linkage between computors is currently provable.** All 676 payouts come from
the same null address (protocol emission, not a wallet), and computors' own outgoing
transfers are uniformly 1,000,000 QU burns to that address. Both are traps for a naive payout
graph — one of them cost a bug that claimed 100% on-chain coverage while proving nothing. The
report states `linkage_coverage: 0` rather than implying independence, and the dashboard
warns that the Nakamoto figure is an **upper bound** on decentralization. Pool self-reports
are what would sharpen it.

**Update cadence, measured:** the tick advances ~1.6/s (it varies by day) while the analysis changes once per
epoch (weekly, Wednesday 12:00 UTC; the tick count per epoch varies 1.08M–2.29M). Hence two clocks —
`/v1/pulse` for the live view (poll every 15 s) and the report only when the epoch turns.

Remaining for production: filling the self-reporting registry with real pool declarations
(the single biggest lever now), a `qubic.li` Score API token as an independent cross-check,
and comparing methods with the implementation that reports converging numbers. See the
roadmap in [`docs/CONCEPT.md`](docs/CONCEPT.md) §9.

## Bounty

A community bounty (~2B QU) has been offered for a decentralization report that gets
accepted and embedded by explorers. This project targets that deliverable.

## License

MIT — see [`LICENSE`](LICENSE). Use it, fork it, embed it, ship it commercially; just keep
the copyright notice. Pool self-reports and other contributions are accepted under the same
terms via pull request.
