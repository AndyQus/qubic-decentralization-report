"""Ant-colony mining data, read straight from a Qubic node over TCP.

The public RPC (rpc.qubic.org) does not expose mining state at all -- no scores, no
threshold, no solution count. That data only exists on the peer-to-peer port, so this
module speaks the node protocol directly.

Two things are needed and neither is in the RPC:

  * a set of reachable node IPs -- there is no official endpoint, so peers come from
    qubic.li's public list with the core's bootstrap IPs as the fallback;
  * the public ant-colony reads (no signature, no operator key):
    REQUEST_ANT_EPOCH_CONTEXT (76), and since core v1.309 (live from epoch 240)
    REQUEST_PRICE_SERIES (78) and REQUEST_BPP9000_TASK_DATA (80) -- the BTC feed
    the task is now built from (qdr/antask.py).

What is deliberately NOT here: per-identity scores. REQUEST_ANT_IDENTITY_TREE (72) is
operator-signed -- a node answers it only for identities whose operator key signed the
request. Verified against a live node: an unsigned request draws no response at all.
So the network-wide best score is not readable from outside, and this module does not
pretend otherwise.

Protocol reference: qubic/core doc/ant_colony_mining.md sections 2.7a, 2.7d, 2.7e.
"""
from __future__ import annotations

import json
import socket
import struct
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from qdr import antask

# The peer-to-peer port every node listens on.
PEER_PORT = 21841

# Message types from src/network_messages/network_message_type.h.
REQUEST_SYSTEM_INFO = 46
RESPOND_SYSTEM_INFO = 47
REQUEST_REVENUE_DATA = 70
RESPOND_REVENUE_DATA = 71
REQUEST_ANT_EPOCH_CONTEXT = 76
RESPOND_ANT_EPOCH_CONTEXT = 77
REQUEST_PRICE_SERIES = 78
RESPOND_PRICE_SERIES = 79
REQUEST_BPP9000_TASK_DATA = 80
RESPOND_BPP9000_TASK_DATA = 81
# Since v1.314.0 (epoch 241): the prediction phase (core doc 2.4a, 2.7f-g).
REQUEST_PREDICTION_PHASE = 82
RESPOND_PREDICTION_PHASE = 83
REQUEST_PREDICTION_IDENTITY = 84
RESPOND_PREDICTION_IDENTITY = 85
PREDICTION_PHASE_SIZE = 24
PREDICTION_IDENTITY_SIZE = 24 + 168
# The core's switch rule (public_settings.h); the reply does not carry it, so it
# must follow the core by hand. v1.314.0 (epoch 241): 226 computors, 12 correct
# hours. v1.315.0 (epoch 242): the first computor switches, ranked by accuracy
# from 50 correct hours. v1.316.0 (epoch 243): unchanged here; the threshold
# (8760) and the deadline (3600 s) changed, and both are in the reply itself.
# v1.318.0 (epoch 245, PR #1113): a candidate's solution answers only with at most
# BPP9000_PREDICTION_CANDIDATE_THRESHOLD (4100) errors; the reply's `threshold` is
# the computors' one (8760), so the candidates' one must follow the core by hand.
# Before epoch 245 both groups had the one threshold of the reply, and so again from
# v1.319.0 (epoch 246, PR #1120) on.
PREDICTION_SWITCH_COMPUTORS = 1
PREDICTION_MIN_CORRECT = 50
PREDICTION_FIRST_EPOCH = 241
PREDICTION_CANDIDATE_THRESHOLD = 4100
PREDICTION_CANDIDATE_THRESHOLD_EPOCH = 245    # the only epoch with a candidates' threshold of its own
PREDICTION_EVICTION_FROM_EPOCH = 245


def candidate_threshold(epoch: int | None, threshold: int | None) -> int | None:
    """The most errors a candidate's solution may have to answer in `epoch`:
    4100 in epoch 245 (v1.318.0), before and after it the computors' `threshold`."""
    if epoch is not None and int(epoch) == PREDICTION_CANDIDATE_THRESHOLD_EPOCH:
        return PREDICTION_CANDIDATE_THRESHOLD
    return threshold

# Fixed packed struct sizes, asserted in the core's own headers.
EPOCH_CONTEXT_SIZE = 120
SYSTEM_INFO_SIZE = 128
NUMBER_OF_COMPUTORS = 676
# tick + dogeK + ipc, then three per-computor score arrays.
REVENUE_DATA_SIZE = 4 + 2 + 8 + 3 * 8 * NUMBER_OF_COMPUTORS

# Bootstrap peers from qubic/go-qubic-nodes. Its own README warns that this list is
# not maintained, so it is the fallback, not the primary source.
BOOTSTRAP_PEERS = ("5.39.222.64", "82.197.173.130", "82.197.173.129")

PEER_LIST_URL = "https://api.qubic.li/Public/Peers"

# A node that has not answered in this long is not worth waiting for; the fast ones
# answer in well under 150 ms.
DEFAULT_TIMEOUT_S = 6.0


@dataclass(frozen=True)
class AntEpochContext:
    """The public per-epoch mining parameters, as one node reports them."""

    epoch: int
    threshold: int
    freshness_window: int
    solution_count: int
    free_ann_slots: int
    max_children_per_parent: int
    spectrum_digest: str
    topology_hash: str
    data_hash: str
    source_ip: str
    latency_ms: float

    @property
    def max_children_is_unbounded(self) -> bool:
        """The doc encodes "no cap" as 0, which would otherwise read as "no children"."""
        return self.max_children_per_parent == 0


@dataclass(frozen=True)
class SystemInfo:
    """What the node reports about itself and the epoch it is running."""

    version: int
    epoch: int
    tick: int
    initial_tick: int
    latest_created_tick: int
    number_of_entities: int
    number_of_transactions: int
    source_ip: str
    latency_ms: float

    @property
    def ticks_into_epoch(self) -> int:
        return max(0, self.tick - self.initial_tick)


@dataclass(frozen=True)
class RevenueData:
    """Per-computor revenue scores for all 676 slots, as the node has them right now.

    Approximate mid-epoch, exact only at epoch end (see the core's revenue_data.h).
    """

    tick: int
    doge_k: int
    ipc: int
    tx_score: list[int]
    oracle_score: list[int]
    doge_score: list[int]
    source_ip: str
    latency_ms: float

    def totals(self) -> list[int]:
        """The three dimensions summed per slot -- a single number to rank slots by."""
        return [t + o + d for t, o, d in zip(self.tx_score, self.oracle_score, self.doge_score)]


def _header(payload_size: int, msg_type: int, dejavu: int = 1) -> bytes:
    """RequestResponseHeader: 3-byte little-endian size (header included), type, dejavu."""
    size = 8 + payload_size
    return bytes((size & 0xFF, (size >> 8) & 0xFF, (size >> 16) & 0xFF, msg_type)) + struct.pack("<I", dejavu)


def _frames(buf: bytes):
    """Split a receive buffer into (type, payload) frames, ignoring a trailing partial."""
    off = 0
    while off + 8 <= len(buf):
        size = int.from_bytes(buf[off:off + 3], "little")
        msg_type = buf[off + 3]
        if size < 8 or off + size > len(buf):
            break
        yield msg_type, buf[off + 8:off + size]
        off += size


def fetch_peers(timeout: float = 10.0) -> list[str]:
    """Reachable node IPs, best-effort, most current tick first.

    qubic.li publishes a live list with each node's tick; sorting by that puts the
    least-lagged nodes first. On any failure this falls back to the bootstrap IPs
    rather than raising -- an empty peer list would be indistinguishable from a
    network outage, and the caller can only act on "no data" either way.
    """
    try:
        with urllib.request.urlopen(PEER_LIST_URL, timeout=timeout) as resp:
            peers = json.load(resp)
        ranked = sorted(peers, key=lambda p: -int(p.get("currentTick", 0)))
        ips = [p["ipAddress"] for p in ranked if p.get("ipAddress")]
        if ips:
            return ips
    except Exception:
        pass
    return list(BOOTSTRAP_PEERS)


def _ask(ip: str, req_type: int, resp_type: int, min_size: int,
         timeout: float = DEFAULT_TIMEOUT_S, payload: bytes = b"") -> tuple[bytes, float] | None:
    """Send an unsigned request and wait for one frame of `resp_type`.

    None of the requests used here carries a signature; most carry no payload
    either. A node answers with a peer-exchange frame first, so frames have to be
    walked rather than assuming the reply is the first thing on the wire. Returns
    (payload, latency_ms) or None.
    """
    sock = socket.socket()
    sock.settimeout(timeout)
    started = time.monotonic()
    try:
        sock.connect((ip, PEER_PORT))
        sock.sendall(_header(len(payload), req_type, dejavu=int(time.time()) & 0xFFFF or 1) + payload)
        buf = b""
        while time.monotonic() - started < timeout:
            try:
                chunk = sock.recv(32768)
            except socket.timeout:
                break
            if not chunk:
                break
            buf += chunk
            for msg_type, body in _frames(buf):
                if msg_type == resp_type and len(body) >= min_size:
                    return body, (time.monotonic() - started) * 1000
    except OSError:
        return None
    finally:
        sock.close()
    return None


def query_epoch_context(ip: str, timeout: float = DEFAULT_TIMEOUT_S) -> AntEpochContext | None:
    """Ask one node for the epoch context. None if it does not answer in time."""
    got = _ask(ip, REQUEST_ANT_EPOCH_CONTEXT, RESPOND_ANT_EPOCH_CONTEXT, EPOCH_CONTEXT_SIZE, timeout)
    if got is None:
        return None
    payload, latency = got
    return _parse_context(payload, ip, latency)


def query_system_info(ip: str, timeout: float = DEFAULT_TIMEOUT_S) -> SystemInfo | None:
    """Epoch, tick range and spectrum size, straight from the node. Unsigned."""
    got = _ask(ip, REQUEST_SYSTEM_INFO, RESPOND_SYSTEM_INFO, SYSTEM_INFO_SIZE, timeout)
    if got is None:
        return None
    p, latency = got
    version, epoch, tick, initial_tick, latest_tick = struct.unpack_from("<hHIII", p, 0)
    entities, transactions = struct.unpack_from("<II", p, 20)
    return SystemInfo(
        version=version,
        epoch=epoch,
        tick=tick,
        initial_tick=initial_tick,
        latest_created_tick=latest_tick,
        number_of_entities=entities,
        number_of_transactions=transactions,
        source_ip=ip,
        latency_ms=latency,
    )


def query_revenue_data(ip: str, timeout: float = DEFAULT_TIMEOUT_S) -> RevenueData | None:
    """Per-computor revenue scores for all 676 slots. Unsigned, no operator key.

    The core's own header calls these approximate mid-epoch: the sliding-window tail is
    only finalized at epoch end. Treat a mid-epoch read as a live indication, not a
    sealed figure -- which is exactly the distinction the report already draws between
    `live` and `sealed`.
    """
    got = _ask(ip, REQUEST_REVENUE_DATA, RESPOND_REVENUE_DATA, REVENUE_DATA_SIZE, timeout)
    if got is None:
        return None
    p, latency = got
    tick, doge_k, ipc = struct.unpack_from("<IHq", p, 0)
    off = 14
    n = NUMBER_OF_COMPUTORS
    tx = list(struct.unpack_from("<%dQ" % n, p, off))
    oracle = list(struct.unpack_from("<%dQ" % n, p, off + 8 * n))
    doge = list(struct.unpack_from("<%dQ" % n, p, off + 16 * n))
    return RevenueData(
        tick=tick,
        doge_k=doge_k,
        ipc=ipc,
        tx_score=tx,
        oracle_score=oracle,
        doge_score=doge,
        source_ip=ip,
        latency_ms=latency,
    )


def query_task_data(ip: str, anchor_tick: int, timeout: float = DEFAULT_TIMEOUT_S) -> dict | None:
    """The targets and shift limit `anchor_tick` is graded on (message 80).

    None when the node does not answer, or answers `valid = 0` -- an anchor
    outside the epoch or ahead of the node, or a node without a usable series.
    """
    got = _ask(ip, REQUEST_BPP9000_TASK_DATA, RESPOND_BPP9000_TASK_DATA,
               antask.TASK_DATA_HEADER.size, timeout, struct.pack("<I", int(anchor_tick)))
    if got is None:
        return None
    try:
        task = antask.parse_task_data(got[0])
    except ValueError:
        return None
    if task is not None:
        task["source_ip"] = ip
    return task


def query_price_series(ip: str, from_hour: int, count: int,
                       timeout: float = DEFAULT_TIMEOUT_S) -> dict | None:
    """The BTC feed's state and, for up to 256 hours, when each was stored (message 78).

    Prices are part of the reply and are discarded by the parser; see qdr/antask.py.
    """
    got = _ask(ip, REQUEST_PRICE_SERIES, RESPOND_PRICE_SERIES,
               antask.PRICE_SERIES_HEADER.size, timeout,
               struct.pack("<II", int(from_hour), max(0, min(256, int(count)))))
    if got is None:
        return None
    try:
        return antask.parse_price_series(got[0])
    except ValueError:
        return None


def parse_prediction_phase(p: bytes) -> dict:
    """RespondPredictionPhase (24 bytes): switchTick (0 = training), switchFirstHour,
    computorsQualified, threshold, deadlineSeconds, foldedDigest. `threshold` is
    the computors' one; from v1.318.0 candidates have their own
    (candidate_threshold), which the reply does not carry."""
    if len(p) < PREDICTION_PHASE_SIZE:
        raise ValueError("short prediction phase reply")
    switch_tick, first_hour, qualified, threshold, deadline, digest = struct.unpack_from("<6I", p, 0)
    return {"phase": "prediction" if switch_tick else "training",
            "switch_tick": switch_tick or None, "first_hour": first_hour or None,
            "computors_qualified": qualified, "computors_needed": PREDICTION_SWITCH_COMPUTORS,
            "threshold": threshold, "deadline_s": deadline, "min_correct": PREDICTION_MIN_CORRECT,
            "folded_digest": digest}


def query_prediction_phase(ip: str, timeout: float = DEFAULT_TIMEOUT_S) -> dict | None:
    """Training or prediction, and how many computors have qualified (message 82).
    Nodes before v1.314.0 do not answer it."""
    got = _ask(ip, REQUEST_PREDICTION_PHASE, RESPOND_PREDICTION_PHASE, PREDICTION_PHASE_SIZE, timeout)
    if got is None:
        return None
    try:
        out = parse_prediction_phase(got[0])
    except ValueError:
        return None
    out["source_ip"] = ip
    return out


def parse_prediction_identity(p: bytes) -> dict:
    """RespondPredictionIdentity (192 bytes): firstHour (0 = not qualified), hours,
    correct, solutionTick, solutionIndexInTick, baseHour, answers[168]
    (answers[i] is for hour baseHour + 1 + i; 0 down, 1 up, 2 none)."""
    if len(p) < PREDICTION_IDENTITY_SIZE:
        raise ValueError("short prediction identity reply")
    first_hour, hours, correct, sol_tick, sol_index, base_hour = struct.unpack_from("<6I", p, 0)
    return {"qualified": bool(first_hour), "first_hour": first_hour or None,
            "hours": hours, "correct": correct,
            "accuracy": round(correct / hours, 4) if hours else None,
            "ranked_by_accuracy": correct >= PREDICTION_MIN_CORRECT,
            "solution": {"tick": sol_tick, "index": sol_index} if sol_tick else None,
            "base_hour": base_hour, "answers": bytes(p[24:24 + 168]).hex()}


def query_prediction_identity(ip: str, pubkey_hex: str, timeout: float = DEFAULT_TIMEOUT_S) -> dict | None:
    """One identity's official counters and answers (message 84)."""
    got = _ask(ip, REQUEST_PREDICTION_IDENTITY, RESPOND_PREDICTION_IDENTITY, PREDICTION_IDENTITY_SIZE,
               timeout, bytes.fromhex(pubkey_hex))
    if got is None:
        return None
    try:
        out = parse_prediction_identity(got[0])
    except ValueError:
        return None
    out["source_ip"] = ip
    return out


def query_prediction_identities(ips: list[str], pubkeys: list[str], workers: int = 8,
                                timeout: float = 5.0) -> dict[str, dict]:
    """Message 84 for many identities: {pubkey: reply}. One connection per
    identity, `workers` at a time, on the first node; whoever it did not answer
    is asked on the next node, and so on. Measured 2026-12-03: 40 computors in
    4 s with 8 workers, so all 676 take about a minute."""
    out: dict[str, dict] = {}
    left = list(pubkeys)
    for ip in ips:
        if not left:
            break
        with ThreadPoolExecutor(max(1, workers)) as ex:
            got = list(ex.map(lambda pk: (pk, query_prediction_identity(ip, pk, timeout)), left))
        out.update({pk: r for pk, r in got if r is not None})
        left = [pk for pk, r in got if r is None]
    return out


REQUEST_TICK_DATA = 16
BROADCAST_FUTURE_TICK_DATA = 8
# TickData: 16 header bytes, timelock, 4096 transaction digests, 1024 contract fees,
# signature (src/network_messages/tick.h asserts the same sum).
TICK_DATA_SIZE = 8 + 8 + 32 + 4096 * 32 + 8 * 1024 + 64


def query_tick_data(ip: str, tick: int, timeout: float = 15.0) -> bytes | None:
    """The raw TickData of `tick` (REQUEST_TICK_DATA), exactly as the node holds it.

    The ant colony seeds a solution's mutation walk with K12(tick || K12(TickData)),
    so only the byte-exact struct will do. None when the node does not answer, has
    no data for the tick (an empty tick), or answers a different tick.
    """
    got = _ask(ip, REQUEST_TICK_DATA, BROADCAST_FUTURE_TICK_DATA, TICK_DATA_SIZE, timeout,
               struct.pack("<I", int(tick)))
    if got is None:
        return None
    data = got[0][:TICK_DATA_SIZE]
    if struct.unpack_from("<I", data, 4)[0] != int(tick):
        return None
    return data


def read_feed(peers: list[str], info: "SystemInfo | None") -> tuple[dict | None, dict | None]:
    """The epoch's task data at the newest tick a node has, and the feed state.

    The anchor is the answering node's own current tick, read just before: a tick
    ahead of a node is `valid = 0`, and nodes differ by a few ticks. The node that
    answered the system-info query is asked first, since its tick is known.
    """
    order = ([info.source_ip] if info else []) + [ip for ip in peers if not info or ip != info.source_ip]
    for ip in order:
        tick = info.tick if info and ip == info.source_ip else None
        if tick is None:
            other = query_system_info(ip)
            if other is None:
                continue
            tick = other.tick
        task = query_task_data(ip, tick)
        if task is None:
            continue
        # From baseHour itself: its price is what the first live hour moved from.
        series = query_price_series(ip, task["base_hour"], task["shift_limit"] + 1)
        return task, series
    return None, None


def _parse_context(payload: bytes, ip: str, latency_ms: float) -> AntEpochContext:
    threshold, freshness, solutions, free_slots, max_children = struct.unpack_from("<IIIII", payload, 96)
    (epoch,) = struct.unpack_from("<H", payload, 116)
    return AntEpochContext(
        epoch=epoch,
        threshold=threshold,
        freshness_window=freshness,
        solution_count=solutions,
        free_ann_slots=free_slots,
        max_children_per_parent=max_children,
        spectrum_digest=payload[0:32].hex(),
        topology_hash=payload[32:64].hex(),
        data_hash=payload[64:96].hex(),
        source_ip=ip,
        latency_ms=latency_ms,
    )


def best_epoch_context(
    peers: list[str] | None = None,
    attempts: int = 5,
    timeout: float = DEFAULT_TIMEOUT_S,
) -> AntEpochContext | None:
    """Try peers in order until one answers; that answer wins.

    Peers arrive sorted by tick, so the first responder is already among the most
    current. Measured across the live list: 8 of 10 nodes answered, all agreeing on
    epoch, threshold and task hashes, so a single good answer is enough -- there is
    nothing to reconcile between them.
    """
    for ip in (peers or fetch_peers())[:attempts]:
        ctx = query_epoch_context(ip, timeout=timeout)
        if ctx is not None:
            return ctx
    return None


def collect(peers: list[str] | None = None, attempts: int = 5) -> dict:
    """One bundle of live mining state for the dashboard, or a reason it is missing.

    Each of the three queries is tried against peers in order until one answers;
    different queries may end up served by different nodes, which is fine -- they are
    independent reads of the same network state. Whichever node answered the colony
    query is reported as *the* node, since that is the headline data.
    """
    peer_list = peers or fetch_peers()
    probed = peer_list[:attempts]

    # All at once: a silent node costs its full timeout, and one after the other
    # those timeouts add up.
    with ThreadPoolExecutor(max_workers=max(1, len(probed))) as ex:
        contexts = list(ex.map(query_epoch_context, probed))
    answered = [ip for ip, got in zip(probed, contexts) if got is not None]
    responding = len(answered)
    ctx = next((got for got in contexts if got is not None), None)

    if ctx is None:
        return {
            "status": "unavailable",
            "reason": "no Qubic node answered REQUEST_ANT_EPOCH_CONTEXT",
            "fetched_at": int(time.time()),
            "node": {"peers_total": len(peer_list), "peers_responding": 0},
        }

    # Nodes that have just answered go first in every further question. The silent
    # ones stay in as a fallback, but each of them costs a timeout per question.
    probed = answered + [ip for ip in probed if ip not in answered]

    info = None
    for ip in probed:
        info = query_system_info(ip)
        if info is not None:
            break

    rev = None
    for ip in probed:
        rev = query_revenue_data(ip)
        if rev is not None:
            break

    task, series = read_feed(probed, info)

    # The core's own prediction phase, from v1.314.0 (epoch 241) on. Older nodes
    # never answer message 82, so it is not asked before: each silent node would
    # cost the full timeout on every refresh.
    # The epoch comes from the system info, else from the epoch context, which
    # answers more reliably while a node is busy (seen at the start of epoch 241).
    prediction = None
    epoch_now = info.epoch if info is not None else ctx.epoch
    if epoch_now >= PREDICTION_FIRST_EPOCH:
        # The colony node first: it has just answered.
        order = [ctx.source_ip] + [ip for ip in probed if ip != ctx.source_ip]
        for ip in order[:3]:
            prediction = query_prediction_phase(ip, timeout=5.0)
            if prediction is not None:
                prediction["candidate_threshold"] = candidate_threshold(epoch_now, prediction.get("threshold"))
                break

    bundle: dict = {
        "status": "live",
        "fetched_at": int(time.time()),
        "node": {
            "ip": ctx.source_ip,
            "latency_ms": round(ctx.latency_ms),
            "version": info.version if info else None,
            "peers_total": len(peer_list),
            "peers_responding": responding,
        },
        "colony": {
            "solution_count": ctx.solution_count,
            "threshold": ctx.threshold,
            "free_ann_slots": ctx.free_ann_slots,
            "max_children_per_parent": ctx.max_children_per_parent,
        },
        # Since epoch 240 the task is the live BTC feed itself (antask): read
        # from the node, checked against this hash.
        "task": antask.task_block(ctx.data_hash, task, series,
                                  version=info.version if info else None),
    }
    # The hour-by-hour view of the same task, for the BTC page (/v1/btc). Kept
    # apart from "task" so /v1/mining, which every live page polls, stays small.
    bundle["btc"] = {"hours": antask.hours_block(task, series),
                     "epoch": task["epoch"] if task else None}
    # None: not asked (before epoch 241) or no node answered.
    bundle["prediction"] = prediction

    if info is not None:
        bundle["epoch"] = {
            "epoch": info.epoch,
            "tick": info.tick,
            "initial_tick": info.initial_tick,
            "ticks_into_epoch": info.ticks_into_epoch,
        }
    else:
        bundle["epoch"] = {"epoch": ctx.epoch}

    if rev is not None:
        totals = rev.totals()
        total_sum = sum(totals)
        top10 = sum(sorted(totals, reverse=True)[:10])
        bundle["revenue"] = {
            "tick": rev.tick,
            "ipc": rev.ipc,
            "slots": NUMBER_OF_COMPUTORS,
            "tx_nonzero": sum(1 for x in rev.tx_score if x),
            "oracle_nonzero": sum(1 for x in rev.oracle_score if x),
            "doge_nonzero": sum(1 for x in rev.doge_score if x),
            "top10_share_pct": round(top10 / total_sum * 100, 2) if total_sum else 0.0,
            "histogram": totals,
            # The core's revenue_data.h says so itself: exact only at epoch end.
            "approximate": True,
        }

    return bundle


if __name__ == "__main__":  # pragma: no cover - manual probe
    peers = fetch_peers()
    ctx = best_epoch_context(peers)
    if ctx is None:
        raise SystemExit("no node answered")
    print("-- ant colony (epoch context) ------------------------")
    print(f"epoch           {ctx.epoch}")
    print(f"threshold       {ctx.threshold}")
    print(f"solutions       {ctx.solution_count}")
    print(f"free ANN slots  {ctx.free_ann_slots}")
    print(f"child cap       {'unbounded' if ctx.max_children_is_unbounded else ctx.max_children_per_parent}")
    print(f"data hash       {ctx.data_hash}")
    print(f"from            {ctx.source_ip} ({ctx.latency_ms:.0f} ms)")

    for ip in peers[:5]:
        info = query_system_info(ip)
        if info:
            print("\n-- node / epoch -------------------------------------")
            print(f"node version    {info.version}")
            print(f"tick            {info.tick} ({info.ticks_into_epoch} into epoch)")
            print(f"entities        {info.number_of_entities:,}")
            print(f"transactions    {info.number_of_transactions:,}")
            break

    for ip in peers[:5]:
        rev = query_revenue_data(ip)
        if rev:
            totals = rev.totals()
            ranked = sorted(totals, reverse=True)
            top_share = sum(ranked[:10]) / sum(totals) * 100 if sum(totals) else 0
            print("\n-- revenue scores (all 676 slots, unsigned) ----------")
            print(f"tick            {rev.tick}")
            print(f"ipc (cap)       {rev.ipc:,}")
            print(f"tx  nonzero     {sum(1 for x in rev.tx_score if x)}/676")
            print(f"oracle nonzero  {sum(1 for x in rev.oracle_score if x)}/676")
            print(f"doge nonzero    {sum(1 for x in rev.doge_score if x)}/676")
            print(f"top-10 share    {top_share:.1f}%")
            break
