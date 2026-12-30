"""The core's own count of BTC predictions, read from the nodes and set beside ours.

Since qubic/core v1.314.0 (epoch 241) a node counts every identity's BTC answers
itself (core doc/ant_colony_mining.md 2.4a). Rules as of v1.316.0 (epoch 243):

  * the epoch switches from training to prediction once the first computor has
    qualified; an identity qualifies with its first accepted solution within its
    threshold: 8760 errors, the whole frame, for a computor (3504 in epoch 242);
    in epoch 245 (v1.318.0) 4100 for a candidate, before and after it the same as a
    computor's. A solution above its threshold never answers. The core ranks the
    two groups on their own;
  * from v1.318.0 (epoch 245) a candidate can be evicted: when the candidate
    entries are full, a new candidate with a strictly better solution takes the
    entry of the worst one, which loses its answers and counted hours (from
    v1.319.0, epoch 246: the last one in the ranking order, so a candidate ranked
    by accuracy goes only when all are). Message 84
    then no longer names it as qualified. Its last stored reply is dropped here
    (see `read`), so it leaves the ranking and the 24-hour leader as it leaves
    the core's table; should it come back, the core starts it as a new identity
    with a new first hour, and so does this page;
  * for hour H (the move from H-1:00 to H:00, named by its end like every hour
    here) an identity's answer is its current network's output at the slot of H;
    every newer qualifying solution replaces the answers of the hours still open;
  * the deadline of H is the deadline_s the node reports before H ends: 3600 s
    from epoch 243, i.e. H-1:00 -- before the move begins, before the price of
    H-1 is stored. (Epoch 242: 3060 s, H-1:09, nine minutes into the move.)
    After it H is closed and its answers are final;
  * when H's price is stored, every identity taking part gets one more counted
    hour, and one more correct hour if its answer equals the target; no answer
    counts as wrong. From 50 correct hours an identity is ranked by accuracy.

Our own calls (qdr/colony.py) are fixed before the hour begins, about 55 minutes
before the move -- a strict forecast. The core's count is the official one: it
decides the seats. Neither is wrong; they answer different questions, so the
page shows both (docs/CONCEPT_BTC_RANKING.md sections 12 and 14).

The 24-hour leader: CFB announced on 2026-12-06 that from epoch 243 the network's
call comes from "most accurate model (based on last 24 hours)" instead of an
ensemble, candidates included. The core does not compute it (not in v1.316.0),
so this is our reading of it, rebuilt here: for each hour, the identity --
computor or candidate -- with the most correct hours among the last 24 counted
hours known when the hour closed. CFB's answers of 2026-12-08: a skipped hour
(no answer, or not taking part yet) is a wrong answer, and a tie is broken by
looking further back, 25 hours, then 26, 27 ...; still tied over the whole
phase, the lower solution tick decides (ours). Its answer for the hour is the
24-hour leader's call.

Reading: message 84 for each of the epoch's 676 computors, and for the candidates:
every other identity that published an ant-colony solution this epoch (from the
ANT_SOLU logs the colony scan stores), best score first, up to CANDIDATES_MAX.
A reply carries the identity's 168 answers and its counters. Answers of closed
hours never change, so one stored reply per identity -- the newest -- holds the
official answers of every hour closed before it was read. From those and the
stored BTC hours, what the core counted for each hour is rebuilt here, and the
rebuild is checked against the node's own counters (`check`).

What is not rebuilt exactly: the core breaks ties in its ranking by the shift,
error and tick of an identity's best solution. A reply names only the solution
answering now, so ties are broken by more counted hours, then by that tick.
"""
from __future__ import annotations

import os
import time
from array import array
from bisect import bisect_left
from fractions import Fraction
from typing import Callable, Optional

from qdr import antask, antnode

SLOTS = 168                       # BPP9000_SHIFT_CAP: the hours an epoch answers
MIN_CORRECT = antnode.PREDICTION_MIN_CORRECT
DEFAULT_DEADLINE_S = 3600         # v1.316.0: 60 min before the hour ends (v1.315.0: 3060)
# The oracle stores an hour's price about five minutes after the hour (core doc
# 2.3a). An hour closing before that has only the hours up to the one before.
STORE_LAG_S = 300
LEADER_WINDOW_H = 24              # CFB 2026-12-06: "most accurate model (based on last 24 hours)"
# CFB 2026-12-09: "ANNs are retrained, so take this into account don't output
# accuracy for whole epoch, only last 100 candles should be taken" -- shown as a
# panel of its own (last_window); everything else on the page stays as it was.
LAST_WINDOW_H = 100
CANDIDATES_MAX = int(os.environ.get("QDR_PREDICTION_CANDIDATES", "2000"))
TOP_SHOWN = 10
# A consensus call needs this share of the votes on one side: the mark of the
# Jetski ANN Explorer, which qubic.church shows (2026-12-03). Not a core rule.
AGREEMENT = 0.55


# -- reading -------------------------------------------------------------------

def read(store, peers: list[str], computors: Callable[[int], list[str]],
         now: Optional[int] = None,
         candidates: Optional[Callable[[int], list[str]]] = None) -> dict:
    """Ask a node for the phase, then every computor of the epoch and every
    candidate (`candidates`: public keys, hex, best first) for its state
    (message 84), and store the qualified ones. Returns a short status with the
    node's deadline, so the next read can follow it."""
    phase, ctx = None, None
    for ip in peers[:8]:
        phase = antnode.query_prediction_phase(ip, timeout=5.0)
        if phase is not None:
            ctx = antnode.query_epoch_context(ip, timeout=5.0)
            if ctx is not None:
                break
            phase = None
    if phase is None or ctx is None:
        return {"state": "no-node"}
    epoch = int(ctx.epoch)
    deadline_s = int(phase.get("deadline_s") or DEFAULT_DEADLINE_S)
    if phase.get("phase") != "prediction":
        store.put_prediction_read(epoch, phase, [], 0, 0, int(now or time.time()))
        return {"state": "training", "epoch": epoch, "deadline_s": deadline_s}
    ids = computors(epoch)
    keys = {}
    for ident in ids:
        try:
            keys[antask.pubkey_from_identity(ident)] = ident
        except ValueError:
            continue
    seat = set(keys)
    if candidates is not None:
        n = 0
        for pk in candidates(epoch):
            pk = str(pk).lower()
            if pk in keys:
                continue
            if n >= CANDIDATES_MAX:
                break
            keys[pk] = antask.identity_from_pubkey(pk)
            n += 1
        # Every candidate stored as qualified is asked again, also one that fell
        # out of the list above: only its reply can tell that it was evicted.
        for r in store.prediction_identities(epoch):
            if not is_computor(r) and r.get("evicted_after") is None and r["pubkey"] not in keys:
                keys[r["pubkey"]] = r["identity"]
    first = phase["source_ip"]
    order = [first] + [ip for ip in peers[:6] if ip != first]
    replies = antnode.query_prediction_identities(order, list(keys))
    read_at = int(now or time.time())
    rows = []
    for pk, r in replies.items():
        if not r.get("qualified"):
            continue
        sol = r.get("solution") or {}
        rows.append({"pubkey": pk, "identity": keys[pk], "first_hour": r["first_hour"], "hours": r["hours"],
                     "correct": r["correct"], "sol_tick": sol.get("tick"), "sol_index": sol.get("index"),
                     "base_hour": r["base_hour"], "answers": r["answers"], "computor": int(pk in seat)})
    before = store.prediction_identities(epoch)
    store.put_prediction_read(epoch, phase, rows, len(keys), len(replies), read_at)
    try:        # the tracker's "old network sent again" (qdr/tracker.py); never fails the read
        from qdr import tracker
        tracker.note_nets(store, epoch, before, rows, read_at, deadline_s)
    except Exception:
        pass
    evicted = _evicted(store, epoch, replies, seat, deadline_s)
    return {"state": "read", "epoch": epoch, "queried": len(keys), "answered": len(replies),
            "qualified": len(rows), "candidates": sum(1 for r in rows if not r["computor"]),
            "evicted": evicted, "deadline_s": deadline_s}


def _evicted(store, epoch: int, replies: dict, seat: set, deadline_s: int) -> int:
    """v1.318.0 (epoch 245): a candidate the node answers for but no longer
    names as qualified was evicted from its table. Marks it (store) so that it
    takes part only in the hours up to its last stored reply. A computor is
    never evicted: if one known as qualified is reported unqualified, the
    node's state cannot be trusted, and nothing is marked in this read."""
    if epoch < antnode.PREDICTION_EVICTION_FROM_EPOCH:
        return 0
    known = {r["pubkey"]: r for r in store.prediction_identities(epoch)}
    gone = [pk for pk, r in replies.items() if not r.get("qualified") and pk in known]
    if any(pk in seat or is_computor(known[pk]) for pk in gone):
        return 0
    return store.mark_prediction_evicted(epoch, gone, deadline_s)


def next_read_at(now: float, deadline_s: int = DEFAULT_DEADLINE_S, after_s: int = 90) -> float:
    """When to read next: shortly after the next deadline (so every hour is read
    once it is closed) or half an hour from now, whichever comes first."""
    # Deadlines fall at a fixed minute of every hour: hour_at(H) - deadline_s.
    off = (antask.HOUR_ZERO - deadline_s + after_s) % antask.HOUR_S
    nxt = now - ((now - off) % antask.HOUR_S) + antask.HOUR_S
    return min(nxt, now + 1800)


# -- rebuilding the count ----------------------------------------------------------

def answer(row: dict, hour: int) -> Optional[int]:
    """The identity's answer for `hour` (0 down, 1 up, 2 none), None outside its
    slots and after it was evicted (v1.318.0, candidates only)."""
    if not taking_part(row, hour):
        return None
    j = int(hour) - int(row["base_hour"]) - 1
    if j < 0 or j >= SLOTS or len(row["answers"]) < 2 * (j + 1):
        return None
    return int(row["answers"][2 * j:2 * j + 2], 16)


def taking_part(row: dict, hour: int) -> bool:
    """False for the hours after a candidate was evicted from the core's table."""
    ev = row.get("evicted_after")
    return ev is None or int(hour) <= int(ev)


def deadline_at(hour: int, deadline_s: int) -> int:
    return antask.hour_at(hour) - int(deadline_s)


def known_before(hour: int, deadline_s: int) -> int:
    """The first hour whose price was not yet stored when `hour` closed: the
    core's counters at the close cover the counted hours before it. With the
    deadline at H-1:09 that is H (H-1 is stored at ~H-1:05); at H-1:00 it is
    H-1 -- H-1 is stored only after the close."""
    dl = deadline_at(hour, deadline_s)
    h = int(hour)
    while antask.hour_at(h - 1) + STORE_LAG_S > dl:
        h -= 1
    return h


def is_computor(r: dict) -> bool:
    return bool(int(r.get("computor", 1)))


def _counted(targets: dict) -> list[int]:
    """The hours the core counts, oldest first: stored, with a price of their own."""
    return sorted(h for h, t in targets.items() if not t.get("filled"))


class Counters:
    """What the core had counted for one identity before a given hour: its
    counted hours from its first hour on, and how many were correct."""

    def __init__(self, row: dict, targets: dict, counted: list[int]):
        # Thousands of identities have one: the hours are shared, the sums two bytes each.
        self.counted = counted
        self.start = bisect_left(counted, int(row["first_hour"]))
        self.cum = array("H", [0])
        ok = 0
        for i in range(self.start, len(counted)):
            h = counted[i]
            if not taking_part(row, h):
                break
            a = answer(row, h)
            ok += 1 if a is not None and a == int(targets[h]["up"]) else 0
            self.cum.append(ok)

    def before(self, hour: int) -> tuple[int, int]:
        """(counted, correct) over the counted hours before `hour`. The state
        when hour H closed is before(known_before(H, deadline_s))."""
        n = min(max(0, bisect_left(self.counted, int(hour)) - self.start), len(self.cum) - 1)
        return n, self.cum[n]


def check(rows: list[dict], targets: dict, counted: list[int]) -> dict:
    """The rebuild against the node: each identity's first `hours` counted hours
    from our stored targets must give its `correct`. An identity whose counted
    hours are not all stored here cannot be checked."""
    checked = matched = 0
    for r in rows:
        mine = [h for h in counted if h >= int(r["first_hour"])][:int(r["hours"])]
        if len(mine) < int(r["hours"]):
            continue
        checked += 1
        ok = sum(1 for h in mine if answer(r, h) == int(targets[h]["up"]))
        matched += ok == int(r["correct"])
    return {"checked": checked, "matched": matched}


def rank_key(hours: int, correct: int, sol_tick) -> tuple:
    """The core's order among identities ranked by accuracy: higher accuracy,
    then more counted hours; the tick stands in for shift/error/tick of the
    best solution, which message 84 does not carry."""
    return (-Fraction(correct, hours) if hours else 0, -hours, int(sol_tick or 1 << 62))


def leader24(use: list[dict], hour: int, ctrs: dict[str, "Counters"], counted: list[int],
             deadline_s: int, window_h: int = LEADER_WINDOW_H) -> Optional[dict]:
    """The 24-hour leader for `hour` (module doc): among `use` -- computors and
    candidates -- the identity with the most correct hours over the last
    `window_h` counted hours known when the hour closed. A skipped hour -- no
    answer, or not yet taking part -- is a wrong answer (CFB, 2026-12-08).
    A tie is broken by looking further back, 25 hours, then 26, 27 ... (CFB);
    still tied over the whole phase: the lower solution tick decides (ours).
    None until the phase has `window_h` counted hours."""
    kb = known_before(hour, deadline_s)
    i = bisect_left(counted, kb)
    if i < window_h or not use:
        return None
    tied = list(use)
    w = window_h
    while True:
        lo = counted[i - w]
        score = {r["pubkey"]: ctrs[r["pubkey"]].before(kb)[1] - ctrs[r["pubkey"]].before(lo)[1] for r in tied}
        top = max(score.values())
        tied = [r for r in tied if score[r["pubkey"]] == top]
        if w == window_h:
            correct = top
        if len(tied) == 1 or w >= i:
            break
        w += 1
    win = min(tied, key=lambda r: int(r.get("sol_tick") or 1 << 62))
    return {"identity": win["identity"], "answer": answer(win, hour), "correct": correct,
            "hours": window_h, "decided_over": w, "computor": is_computor(win)}


def last_window(rows: list[dict], ctrs: dict[str, "Counters"], closed: list[int],
                window_h: int = LAST_WINDOW_H, top: int = TOP_SHOWN) -> dict:
    """The best identities -- computors and candidates -- over the last
    `window_h` closed counted hours (`closed`, oldest first), for the page's
    "last 100 hours" panel (CFB, 2026-12-09: networks are retrained, so the
    whole epoch is no measure). A skipped hour -- no answer, or not yet taking
    part -- counts as wrong (CFB, 2026-12-08), so every identity is measured on
    the same hours. Order: more correct hours, then the lower solution tick.
    Fewer than `window_h` hours so far: all of them, and `hours` says how many."""
    win = closed[-window_h:]
    out = {"window_h": window_h, "hours": len(win), "ranking": [],
           "from_at": antask.hour_at(win[0]) - antask.HOUR_S if win else None,
           "to_at": antask.hour_at(win[-1]) if win else None}
    if not win or not rows:
        return out
    lo, hi = win[0], win[-1] + 1
    rows = [r for r in rows if taking_part(r, win[-1])]   # an evicted candidate left the core's table

    def correct(r):
        c = ctrs[r["pubkey"]]
        return c.before(hi)[1] - c.before(lo)[1]

    scored = sorted(((correct(r), r) for r in rows),
                    key=lambda x: (-x[0], int(x[1].get("sol_tick") or 1 << 62)))
    out["ranking"] = [{"identity": r["identity"], "correct": ok, "hours": len(win),
                       "rate": round(ok / len(win), 4), "computor": is_computor(r)}
                      for ok, r in scored[:top]]
    return out


def tally(rows: list[dict], hour: int, ctrs: dict[str, Counters], deadline_s: int, final_only: bool,
          counted: Optional[list[int]] = None, ctrs24: Optional[dict[str, Counters]] = None) -> dict:
    """One hour as the core sees it: which computors take part, how they
    answered, the answer of the computor leading its accuracy ranking when the
    hour closed, and -- given `counted` -- the 24-hour leader among computors
    and candidates. `final_only`: count only replies read after the deadline
    (a closed hour). `ctrs` count as the core does; `ctrs24` belong to `counted`
    (without the hours the network stood still in), default the same."""
    dl = deadline_at(hour, deadline_s)
    every = [r for r in rows if int(r["first_hour"]) <= hour and answer(r, hour) is not None]
    every_use = [r for r in every if int(r["read_at"]) >= dl] if final_only else every
    part = [r for r in every if is_computor(r)]
    use = [r for r in every_use if is_computor(r)]
    votes = [answer(r, hour) for r in use]
    ups, downs = votes.count(1), votes.count(0)
    # "% agree": the share of the votes on the majority side (no answer is no
    # vote). The consensus call needs AGREEMENT of them -- the 55 % mark the
    # Jetski ANN Explorer and qubic.church use; below it, no call.
    agree = round(max(ups, downs) / (ups + downs), 4) if ups + downs else None
    side = 1 if ups > downs else 0 if downs > ups else None
    leader, best = None, None
    kb = known_before(hour, deadline_s)
    for r in use:
        n, ok = ctrs[r["pubkey"]].before(kb)
        if ok < MIN_CORRECT:
            continue
        k = rank_key(n, ok, r.get("sol_tick"))
        if best is None or k < best:
            best, leader = k, {"identity": r["identity"], "answer": answer(r, hour), "hours": n, "correct": ok}
    return {"hour": hour, "participants": len(part), "read": len(use), "ups": ups, "downs": downs,
            "nones": len(votes) - ups - downs,
            "majority": side if side is not None else (2 if votes else None),
            "agree": agree,
            "consensus": side if side is not None and agree >= AGREEMENT else (2 if votes else None),
            "leader": leader, "candidates": len(every) - len(part),   # like participants: before the final filter
            "leader24": leader24(every_use, hour, ctrs24 or ctrs, counted, deadline_s) if counted is not None else None}


def _judge(call: Optional[int], up) -> Optional[bool]:
    if call is None or call == 2 or up is None:
        return None
    return int(call) == int(up)


def _rate(verdicts: list[Optional[bool]], unsure: int = 0) -> dict:
    done = [v for v in verdicts if v is not None]
    hits = sum(1 for v in done if v)
    return {"calls": len(done), "hits": hits, "unsure": unsure,
            "rate": round(hits / len(done), 4) if done else None}


def view(store, btc_hours: list[dict], ours: dict, running_hour: Optional[int],
         now: Optional[int] = None) -> Optional[dict]:
    """The official count for the API: the core's ranking now, every closed hour
    of the epoch with its leader's answer and the computors' vote, the hours
    under way and next, and the hit rates beside ours on the same hours.
    `ours` is {hour: our call row with `call`} (the page's calls). None while
    nothing was read."""
    now = int(now or time.time())
    rd = store.prediction_read()
    if rd is None:
        return None
    phase = rd["phase"] or {}
    epoch = int(rd["epoch"])
    deadline_s = int(phase.get("deadline_s") or DEFAULT_DEADLINE_S)
    out = {"epoch": epoch, "phase": phase.get("phase"), "read_at": rd["read_at"], "queried": rd["queried"],
           "answered": rd["answered"], "qualified": rd["qualified"], "deadline_s": deadline_s,
           "threshold": phase.get("threshold"),
           "candidate_threshold": antnode.candidate_threshold(epoch, phase.get("threshold")),
           "min_correct": MIN_CORRECT, "first_hour": phase.get("first_hour"),
           "leader_window_h": LEADER_WINDOW_H}
    rows = store.prediction_identities(epoch) if phase.get("phase") == "prediction" else []
    out["candidates"] = sum(1 for r in rows if not is_computor(r) and r.get("evicted_after") is None)
    out["evicted"] = sum(1 for r in rows if r.get("evicted_after") is not None)
    if not rows:
        return dict(out, ranking=[], hours=[], open=[], stats=None, check=None)

    targets = {int(h["hour"]): h for h in btc_hours if int(h["epoch"]) == epoch}
    core_counted = _counted(targets)
    ctrs = {r["pubkey"]: Counters(r, targets, core_counted) for r in rows}
    # The core also counted the hours the network stood still in, with answers
    # nobody could renew. Its own ranking and counters stay as they are; every
    # rate and window computed here leaves those hours out (CFB, 2026-12-26).
    gone = antask.standstill_hours(list(targets.values()))
    counted = [h for h in core_counted if h not in gone]
    ctrs24 = {r["pubkey"]: Counters(r, targets, counted) for r in rows} if gone else ctrs
    out["standstill"] = sorted(gone)

    # The core's ranking now, from the node's own counters: ranked by accuracy
    # first, then the rest (which the core orders by training score).
    def now_key(r):
        ranked = int(r["correct"]) >= MIN_CORRECT
        return (not ranked,) + rank_key(int(r["hours"]), int(r["correct"]), r.get("sol_tick"))
    ahead = [h for h in (running_hour, running_hour + 1) if h is not None] if running_hour is not None else []
    ranking = []
    seats = [r for r in rows if is_computor(r)]
    for r in sorted(seats, key=now_key)[:TOP_SHOWN]:
        ranking.append({"identity": r["identity"], "hours": r["hours"], "correct": r["correct"],
                        "accuracy": round(r["correct"] / r["hours"], 4) if r["hours"] else None,
                        "ranked": int(r["correct"]) >= MIN_CORRECT, "first_hour": r["first_hour"],
                        "solution_tick": r.get("sol_tick"),
                        "ahead": [{"hour": h, "answer": answer(r, h),
                                   "final": now >= deadline_at(h, deadline_s)} for h in ahead]})

    # Every closed hour of the epoch, oldest first.
    first = int(phase.get("first_hour") or min(int(r["first_hour"]) for r in rows))
    last = max(int(rd["read_at"]), 0)
    # base_hour is the epoch's, the same in every reply; the smallest is the
    # safe bound should a reply ever differ (tally skips hours outside a row's slots).
    base = min(int(r["base_hour"]) for r in rows)
    hours_out = []
    h = first
    while deadline_at(h, deadline_s) <= last and h - base <= SLOTS:
        t = tally(rows, h, ctrs, deadline_s, final_only=True, counted=counted, ctrs24=ctrs24)
        tgt = targets.get(h)
        up = None if tgt is None or tgt.get("filled") or h in gone else int(tgt["up"])
        lead = t["leader"]["answer"] if t["leader"] else None
        lead24 = t["leader24"]["answer"] if t["leader24"] else None
        t.update(up=up, leader_hit=_judge(lead, up), majority_hit=_judge(t["majority"], up),
                 consensus_hit=_judge(t["consensus"], up), leader24_hit=_judge(lead24, up))
        hours_out.append(t)
        h += 1
    open_ = []
    for h in ahead:
        if any(x["hour"] == h for x in hours_out):
            continue
        t = tally(rows, h, ctrs, deadline_s, final_only=False, counted=counted, ctrs24=ctrs24)
        t["closes_at"] = deadline_at(h, deadline_s)
        open_.append(t)

    # Hit rates: each on its own hours, then ours against each on the hours
    # both called (ours fixed before the hour, the core's at its deadline).
    judged = [x for x in hours_out if x["up"] is not None]

    def mine(x):
        return _judge((ours.get(x["hour"]) or {}).get("call"), x["up"])

    def versus(field):
        both = [x for x in judged if x[field] is not None and mine(x) is not None]
        return {"hours": len(both), "ours": _rate([mine(x) for x in both]),
                "core": _rate([x[field] for x in both])}

    stats = {
        "leader": _rate([x["leader_hit"] for x in judged if x["leader"]],
                        sum(1 for x in judged if x["leader"] and x["leader"]["answer"] == 2)),
        "majority": _rate([x["majority_hit"] for x in judged], sum(1 for x in judged if x["majority"] == 2)),
        # only hours with at least AGREEMENT on one side; `unsure` = no consensus
        "consensus": _rate([x["consensus_hit"] for x in judged], sum(1 for x in judged if x["consensus"] == 2)),
        "leader24": _rate([x["leader24_hit"] for x in judged if x["leader24"]],
                          sum(1 for x in judged if x["leader24"] and x["leader24"]["answer"] == 2)),
        "agreement": AGREEMENT,
        "vs_leader": versus("leader_hit"),
        "vs_majority": versus("majority_hit"),
        "vs_consensus": versus("consensus_hit"),
        "vs_leader24": versus("leader24_hit"),
    }
    # The last 100 closed counted hours, a panel of its own (CFB, 2026-12-09).
    closed = [h for h in counted if deadline_at(h, deadline_s) <= last]
    return dict(out, ranking=ranking, ranked=sum(1 for r in seats if int(r["correct"]) >= MIN_CORRECT),
                hours=hours_out, open=open_, stats=stats, check=check(rows, targets, core_counted),
                last100=last_window(rows, ctrs24, closed))
