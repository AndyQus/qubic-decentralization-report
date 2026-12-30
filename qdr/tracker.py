"""The computors' warning signs (docs/CONCEPT_BTC_TRACKER.md, stage 1).

Come-from-Beyond, Discord 2026-12-23: "Don't need to prevent cheating, BPP
explorers should filter out cheaters" -- the core will neither detect nor punish
it. This module gathers what can be seen from public data, per computor and for
the whole network. It shows warning signs, never a verdict: a network has no
inputs, its answers are a row of up/down, and where someone got them cannot be
proven.

Sources:

  * ``PRED_ANS`` (custom log message 255, core doc 2.4a): in the tick an hour
    closes, one entry per identity taking part -- public key, hour, the tick and
    index of the answering solution, the answer (0 down, 1 up, 2 none). All
    entries of an hour sit in one tick, about 3200 ticks after the previous
    hour's (measured 2026-12-23 on bob.qubic.global, about 8200 identities per
    hour). The logs reach back to the epoch's start, so the whole running epoch
    can be read afterwards -- one getLogs window per hour.
  * ``ant_solutions`` (the colony scan): every accepted solution with its error.
  * message 84 (qdr/prediction.py): an identity's 168 answers at each read, so a
    new solution whose answers for the hours still open equal the previous
    ones -- "an old network sent again" -- is seen (`note_nets`). Only from the
    first read on; reads come every half hour, so a solution replaced before
    the next read is not seen.

What is computed (`summarize`):

  * per computor: hit rates over the last 24, 48 and 100 counted hours (CFB,
    2026-12-23: over a whole week a single model is near 50 %, so no epoch
    total); the error of the network answering now, with a note when it is above
    the candidates' threshold (4100, epoch 245 only); its best error now and 24 hours
    ago; solutions in the last 24 hours; new networks seen and how many of them
    answered the open hours as before;
  * for the whole network: "fresh against old" -- the hit rate of answers from a
    solution executed in the hour before the deadline, against answers fixed 1 to
    23 and at least 24 hours before; and the streak test -- do the identities with
    the best record over the last X hours (known at the deadline) get the next
    hour right more often? (CFB: "It's still unclear how long winning streaks
    are, 4 hours? 2 days?").

A skipped hour -- no answer, or not taking part yet -- counts as wrong, as in
the core and the page's other panels (CFB, 2026-12-08). The first 24 hours of
an epoch (pretraining, CFB 2026-12-16) are counted like everywhere on the page.
Hours the network stood still in are left out (CFB, 2026-12-26;
antask.standstill_hours).
"""
from __future__ import annotations

import os
import struct
import time
from array import array
from bisect import bisect_left, bisect_right
from typing import Optional

from qdr import antask, antnode

PRED_ANS_HEX = "505245445f414e53"      # "PRED_ANS"
ABSENT = 3                             # stored answer: the identity did not take part
DEFAULT_TICKS_PER_S = 3200 / 3600      # measured 2026-12-23; refined from stored hours
WINDOWS = (300, 1200, 4000)            # ticks around the expected close tick, widened in turn
CHUNK = 500                            # ticks per getLogs call
STREAK_WINDOWS = (4, 12, 24, 48, 100)
RATE_WINDOWS = (24, 48, 100)
TOP_SHARE = 0.01                       # streak test: the best 1 % of the identities taking part
CLOSE_LAG_S = 90                       # read an hour this long after its deadline
ENABLED = os.environ.get("QDR_TRACKER", "1") != "0"


# -- the logs --------------------------------------------------------------------

def parse_answer(entry: dict) -> Optional[dict]:
    """One PRED_ANS log entry -> its fields, or None for any other message.
    Layout after the 8-byte tag: 32-byte public key, then hour, solutionTick,
    solutionIndexInTick and answer as uint32 (little endian)."""
    h = str(entry.get("hex") or "")
    if not h.startswith(PRED_ANS_HEX) or len(h) < 2 * (8 + 32 + 16):
        return None
    raw = bytes.fromhex(h[16:16 + 2 * 48])
    hour, sol_tick, sol_index, ans = struct.unpack("<IIII", raw[32:48])
    return {"pubkey": raw[:32].hex(), "hour": hour, "sol_tick": sol_tick, "sol_index": sol_index,
            "answer": ans, "tick": int(entry.get("tick") or 0), "epoch": entry.get("epoch")}


def fetch(bob, lo: int, hi: int, epoch: int) -> dict[int, dict]:
    """Every hour close between ticks lo and hi: {hour: {close_tick, rows}}."""
    from qdr.colony import custom_logs
    out: dict[int, dict] = {}
    for t in range(int(lo), int(hi) + 1, CHUNK):
        for e in custom_logs(bob, t, min(t + CHUNK - 1, int(hi))):
            a = parse_answer(e)
            if a is None or (a["epoch"] is not None and int(a["epoch"]) != int(epoch)):
                continue
            h = out.setdefault(a["hour"], {"close_tick": a["tick"], "rows": {}})
            h["close_tick"] = min(h["close_tick"], a["tick"])
            h["rows"][a["pubkey"]] = (min(int(a["answer"]), 2), a["sol_tick"])
    return out


def deadline_at(hour: int, deadline_s: int) -> int:
    return antask.hour_at(hour) - int(deadline_s)


def expected_tick(at: int, anchors: list[tuple[int, int]], head: tuple[int, int]) -> int:
    """The tick at unix time `at`, from the nearest known (time, tick) pair and
    the tick rate between the two pairs furthest apart."""
    pts = sorted(set(anchors) | {head})
    rate = DEFAULT_TICKS_PER_S
    if len(pts) >= 2 and pts[-1][0] > pts[0][0]:
        r = (pts[-1][1] - pts[0][1]) / (pts[-1][0] - pts[0][0])
        if 0.2 < r < 5:
            rate = r
    near = min(pts, key=lambda p: abs(p[0] - at))
    return int(near[1] + (at - near[0]) * rate)


def read(store, bob, epoch: int, first_hour: int, deadline_s: int, now: Optional[int] = None,
         max_hours: Optional[int] = None, last_hour: Optional[int] = None) -> dict:
    """Read the PRED_ANS of every closed hour of the epoch not stored yet, newest
    first, and store them; `last_hour` caps the hours (an epoch answers up to
    its base hour + 168). Returns how many were read and how many are missing."""
    now = int(now or time.time())
    known = store.tracker_close_ticks(epoch)
    head_tick = int((bob.status() or {}).get("currentIndexingTick") or 0) - 5
    if head_tick <= 0:
        return {"state": "no-bob"}
    last = int(first_hour)
    while deadline_at(last + 1, deadline_s) + CLOSE_LAG_S <= now and (last_hour is None or last < int(last_hour)):
        last += 1
    if deadline_at(last, deadline_s) + CLOSE_LAG_S > now:
        return {"state": "none-closed", "read": 0, "missing": 0}
    todo = [h for h in range(last, int(first_hour) - 1, -1) if h not in known]
    if max_hours is not None:
        todo = todo[:max_hours]
    anchors = [(deadline_at(h, deadline_s), t) for h, t in known.items()]
    # Ticks jump at an epoch change (a new epoch starts at its release's initial
    # tick), so the node's head is an anchor only while it is in this epoch.
    from qdr.bob import bob_epoch
    if bob_epoch(bob) == int(epoch):
        head = (now, head_tick)
    elif anchors:
        head = max(anchors)
    else:
        return {"state": "epoch-over", "read": 0, "missing": len(todo)}
    done, failed = 0, []
    for h in todo:
        if h in known:
            continue
        guess = expected_tick(deadline_at(h, deadline_s), anchors, head)
        got = {}
        for w in WINDOWS:
            lo, hi = max(1, guess - w), min(head_tick, guess + w)
            if lo > hi:
                break
            got = fetch(bob, lo, hi, epoch)
            if h in got:
                break
        for hour, v in got.items():
            if hour not in known and int(first_hour) <= hour <= last:
                store.put_tracker_hour(epoch, hour, v["close_tick"], v["rows"], now)
                known[hour] = v["close_tick"]
                anchors.append((deadline_at(hour, deadline_s), v["close_tick"]))
                done += 1
        if h not in known:
            failed.append(h)
    return {"state": "read", "read": done, "missing": len(failed), "hours": len(known)}


# -- new networks, from the message-84 reads ---------------------------------------

def note_nets(store, epoch: int, before: list[dict], after: list[dict], read_at: int, deadline_s: int) -> int:
    """For each computor whose answering solution changed since the last read:
    did the new network answer every hour still open as before? Stores one row
    per new solution seen; returns how many."""
    old = {r["pubkey"]: r for r in before}
    open_from = None
    rows = []
    for r in after:
        if not int(r.get("computor", 1)):
            continue
        o = old.get(r["pubkey"])
        if o is None or r.get("sol_tick") is None:
            continue
        if (o.get("sol_tick"), o.get("sol_index")) == (r.get("sol_tick"), r.get("sol_index")):
            continue
        if int(o["base_hour"]) != int(r["base_hour"]):
            continue
        base = int(r["base_hour"])
        if open_from is None:
            h = base + 1
            while deadline_at(h, deadline_s) <= read_at:
                h += 1
            open_from = h
        j = open_from - base - 1
        a, b = str(o["answers"])[2 * j:], str(r["answers"])[2 * j:]
        if not a or not b:
            continue
        rows.append((r["pubkey"], int(r["sol_tick"]), int(r.get("sol_index") or 0), int(read_at), int(a == b)))
    if rows:
        store.put_tracker_nets(epoch, rows)
    return len(rows)


# -- the summary -------------------------------------------------------------------

def _rate(ok: int, n: int) -> Optional[float]:
    return round(ok / n, 4) if n else None


def summarize(store, epoch: int, btc_hours: list[dict], identities: list[dict], deadline_s: int,
              now: Optional[int] = None) -> dict:
    """Everything the page's panel shows (module doc). `identities`: the stored
    message-84 rows of the epoch (qdr/prediction.py); the computors among them
    get a row each."""
    now = int(now or time.time())
    ids = store.tracker_ids(epoch)
    stored = store.tracker_hours(epoch)                  # {hour: (close_tick, answers bytes, ticks array)}
    mine = [h for h in btc_hours if int(h["epoch"]) == int(epoch)]
    gone = antask.standstill_hours(mine)        # left out of every result (CFB, 2026-12-26)
    targets = {int(h["hour"]): int(h["up"]) for h in mine
               if not h.get("filled") and h.get("up") is not None and int(h["hour"]) not in gone}
    hours = sorted(stored)
    out = {"epoch": int(epoch), "updated_at": now, "hours_read": len(hours),
           "first_hour": hours[0] if hours else None, "last_hour": hours[-1] if hours else None,
           "missing": (hours[-1] - hours[0] + 1 - len(hours)) if hours else 0,
           "standstill": sum(1 for h in hours if h in gone),
           "identities": len(ids), "rate_windows": list(RATE_WINDOWS)}
    judged = [h for h in hours if h in targets]
    out["judged"] = len(judged)
    ups = sum(targets[h] for h in judged)
    out["always_up"] = _rate(ups, len(judged))
    if not judged:
        return dict(out, fresh=None, streak=[], computors=[])
    closes = sorted(stored[h][0] for h in hours)
    n_ids = len(ids)

    # Per hour: which identities were right (absent or no answer = wrong), and
    # fresh against old over all identities.
    buckets = {"fresh": [0, 0], "mid": [0, 0], "old": [0, 0]}
    right: list[bytearray] = []
    for h in judged:
        ctk, ans, ticks = stored[h]
        up = targets[h]
        before_close = bisect_left(closes, ctk)
        r = bytearray(n_ids)
        for i in range(len(ans)):
            a = ans[i]
            if a == ABSENT:
                continue
            ok = a == up
            r[i] = ok
            seen = bisect_right(closes, ticks[i])          # hour closes up to the solution
            age = before_close - seen                      # closes between it and this one
            if seen == 0 and age < 24:
                continue    # older than every stored close: its age is not known
            b = buckets["fresh" if age <= 0 else "mid" if age < 24 else "old"]
            b[0] += ok
            b[1] += 1
        right.append(r)
    out["fresh"] = {k: {"right": v[0], "answers": v[1], "rate": _rate(v[0], v[1])} for k, v in buckets.items()}

    # Cumulative right hours per identity, cum[k][i] over the first k judged hours.
    cum = [array("H", bytes(2 * n_ids))]
    for r in right:
        c = array("H", cum[-1])
        for i, v in enumerate(r):
            if v:
                c[i] += 1
        cum.append(c)

    def known_upto(hour: int) -> int:
        """How many judged hours were known when `hour` closed (prices up to H-2)."""
        dl = deadline_at(hour, deadline_s)
        return bisect_left(judged, _first_unknown(hour, dl))

    streak = []
    for w in STREAK_WINDOWS:
        ok = n = hrs = ups_w = 0
        for k, h in enumerate(judged):
            kb = known_upto(h)
            if kb < w:
                continue
            ctk, ans, _ = stored[h]
            part = [i for i in range(len(ans)) if ans[i] != ABSENT]
            if not part:
                continue
            hi, lo = cum[kb], cum[kb - w]
            part.sort(key=lambda i: (-(hi[i] - lo[i]), i))
            top = part[:max(1, int(len(part) * TOP_SHARE))]
            ok += sum(right[k][i] for i in top)
            n += len(top)
            hrs += 1
            ups_w += targets[h]
        streak.append({"window_h": w, "hours": hrs, "rate": _rate(ok, n),
                       "always_up": _rate(ups_w, hrs)})
    out["streak"] = streak

    # Per computor.
    index = {pk: i for i, pk in enumerate(ids)}
    last_h = hours[-1]
    close_24 = stored[hours[max(0, len(hours) - 25)]][0] if len(hours) > 24 else None
    nets = store.tracker_nets(epoch, since=now - 24 * 3600)
    comps = [r for r in identities if int(r.get("computor", 1))]
    pks = [r["pubkey"] for r in comps]
    sols = store.ant_solution_stats(epoch, pks, since_tick=close_24)
    # The most errors a candidate's network may answer with, where candidates have a
    # threshold of their own (epoch 245); None: no "weak network" note.
    weak_above = antnode.candidate_threshold(epoch, None)
    rows = []
    for r in comps:
        pk = r["pubkey"]
        i = index.get(pk)
        row = {"identity": r["identity"], "rates": {}}
        k = len(judged)
        for w in RATE_WINDOWS:
            if i is None:
                row["rates"][str(w)] = None
                continue
            lo = max(0, k - w)
            row["rates"][str(w)] = [cum[k][i] - cum[lo][i], k - lo]
        net_err = None
        if i is not None:
            ctk, ans, ticks = stored[last_h]
            if i < len(ans) and ans[i] != ABSENT:
                net_err = store.ant_solution_score(epoch, pk, int(ticks[i]))
        s = sols.get(pk) or {}
        seen = nets.get(pk) or [0, 0]
        row.update(net_error=net_err, best=s.get("best"), best_24h_ago=s.get("best_before"),
                   solutions_24h=s.get("since") if close_24 is not None else None,
                   nets_24h=seen[0], same_24h=seen[1])
        flags = []
        if weak_above is not None and net_err is not None and net_err > weak_above:
            flags.append("weak_net")
        if close_24 is not None and not s.get("since"):
            flags.append("no_new_24h")
        if seen[0] and seen[1] == seen[0]:
            flags.append("resent")
        row["flags"] = flags
        rows.append(row)
    rows.sort(key=lambda x: (-len(x["flags"]), x["identity"]))
    out["computors"] = rows
    out["flagged"] = sum(1 for x in rows if x["flags"])
    out["flag_counts"] = {f: sum(1 for x in rows if f in x["flags"]) for f in ("weak_net", "no_new_24h", "resent")}
    out["candidate_threshold"] = weak_above
    return out


def _first_unknown(hour: int, deadline: int) -> int:
    """The first hour whose price was not stored at `deadline` (qdr/prediction.known_before)."""
    from qdr.prediction import STORE_LAG_S
    h = int(hour)
    while antask.hour_at(h - 1) + STORE_LAG_S > deadline:
        h -= 1
    return h
