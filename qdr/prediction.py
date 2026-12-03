"""The core's own count of BTC predictions, read from the nodes and set beside ours.

Since qubic/core v1.314.0 (epoch 241) a node counts every identity's BTC answers
itself (core doc/ant_colony_mining.md 2.4a). Rules as of v1.315.0 (epoch 242):

  * the epoch switches from training to prediction once the first computor has
    qualified; an identity qualifies with a solution of at most 3504 errors;
  * for hour H (the move from H-1:00 to H:00, named by its end like every hour
    here) an identity's answer is its current network's output at the slot of H;
    every newer qualifying solution replaces the answers of the hours still open;
  * the deadline of H is 51 minutes before H ends, i.e. H-1:09 -- about four
    minutes after the price of H-1 is stored on-chain, nine minutes into the
    move it predicts. After it H is closed and its answers are final;
  * when H's price is stored, every identity taking part gets one more counted
    hour, and one more correct hour if its answer equals the target; no answer
    counts as wrong. From 50 correct hours an identity is ranked by accuracy.

Our own calls (qdr/colony.py) are fixed before the hour begins, about 55 minutes
before the move -- a strict forecast. The core's count is the official one: it
decides the seats. Neither is wrong; they answer different questions, so the
page shows both (docs/CONCEPT_BTC_RANKING.md section 12).

Reading: message 84 for each of the epoch's 676 computors (the identities that
publish solutions are computors: checked 2026-12-03 against the rebuilt board).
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

import time
from bisect import bisect_left
from fractions import Fraction
from typing import Callable, Optional

from qdr import antask, antnode

SLOTS = 168                       # BPP9000_SHIFT_CAP: the hours an epoch answers
MIN_CORRECT = antnode.PREDICTION_MIN_CORRECT
DEFAULT_DEADLINE_S = 3060         # v1.315.0: 51 min before the hour ends
TOP_SHOWN = 10
# A consensus call needs this share of the votes on one side: the mark of the
# Jetski ANN Explorer, which qubic.church shows (2026-12-03). Not a core rule.
AGREEMENT = 0.55


# -- reading -------------------------------------------------------------------

def read(store, peers: list[str], computors: Callable[[int], list[str]],
         now: Optional[int] = None) -> dict:
    """Ask a node for the phase, then every computor of the epoch for its state
    (message 84), and store the qualified ones. Returns a short status."""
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
    if phase.get("phase") != "prediction":
        store.put_prediction_read(epoch, phase, [], 0, 0, int(now or time.time()))
        return {"state": "training", "epoch": epoch}
    ids = computors(epoch)
    keys = {}
    for ident in ids:
        try:
            keys[antask.pubkey_from_identity(ident)] = ident
        except ValueError:
            continue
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
                     "base_hour": r["base_hour"], "answers": r["answers"]})
    store.put_prediction_read(epoch, phase, rows, len(keys), len(replies), read_at)
    return {"state": "read", "epoch": epoch, "queried": len(keys), "answered": len(replies),
            "qualified": len(rows)}


def next_read_at(now: float, deadline_s: int = DEFAULT_DEADLINE_S, after_s: int = 90) -> float:
    """When to read next: shortly after the next deadline (so every hour is read
    once it is closed) or half an hour from now, whichever comes first."""
    # Deadlines fall at a fixed minute of every hour: hour_at(H) - deadline_s.
    off = (antask.HOUR_ZERO - deadline_s + after_s) % antask.HOUR_S
    nxt = now - ((now - off) % antask.HOUR_S) + antask.HOUR_S
    return min(nxt, now + 1800)


# -- rebuilding the count ----------------------------------------------------------

def answer(row: dict, hour: int) -> Optional[int]:
    """The identity's answer for `hour` (0 down, 1 up, 2 none), None outside its slots."""
    j = int(hour) - int(row["base_hour"]) - 1
    if j < 0 or j >= SLOTS or len(row["answers"]) < 2 * (j + 1):
        return None
    return int(row["answers"][2 * j:2 * j + 2], 16)


def deadline_at(hour: int, deadline_s: int) -> int:
    return antask.hour_at(hour) - int(deadline_s)


def _counted(targets: dict) -> list[int]:
    """The hours that count, oldest first: stored, with a price of their own."""
    return sorted(h for h, t in targets.items() if not t.get("filled"))


class Counters:
    """What the core had counted for one identity before a given hour: its
    counted hours from its first hour on, and how many were correct."""

    def __init__(self, row: dict, targets: dict, counted: list[int]):
        self.hours: list[int] = []
        self.cum: list[tuple[int, int]] = [(0, 0)]
        n = ok = 0
        for h in counted:
            if h < int(row["first_hour"]):
                continue
            a = answer(row, h)
            n += 1
            ok += 1 if a is not None and a == int(targets[h]["up"]) else 0
            self.hours.append(h)
            self.cum.append((n, ok))

    def before(self, hour: int) -> tuple[int, int]:
        """(counted, correct) over the counted hours before `hour` -- the state
        when `hour` closed (H-1 is stored at ~H-1:05, before H's deadline)."""
        return self.cum[bisect_left(self.hours, int(hour))]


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


def tally(rows: list[dict], hour: int, ctrs: dict[str, Counters], deadline_s: int, final_only: bool) -> dict:
    """One hour as the core sees it: who takes part, how they answered, and the
    answer of the identity leading its accuracy ranking when the hour closed.
    `final_only`: count only replies read after the deadline (a closed hour)."""
    dl = deadline_at(hour, deadline_s)
    part = [r for r in rows if int(r["first_hour"]) <= hour and answer(r, hour) is not None]
    use = [r for r in part if int(r["read_at"]) >= dl] if final_only else part
    votes = [answer(r, hour) for r in use]
    ups, downs = votes.count(1), votes.count(0)
    # "% agree": the share of the votes on the majority side (no answer is no
    # vote). The consensus call needs AGREEMENT of them -- the 55 % mark the
    # Jetski ANN Explorer and qubic.church use; below it, no call.
    agree = round(max(ups, downs) / (ups + downs), 4) if ups + downs else None
    side = 1 if ups > downs else 0 if downs > ups else None
    leader, best = None, None
    for r in use:
        n, ok = ctrs[r["pubkey"]].before(hour)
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
            "leader": leader}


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
           "min_correct": MIN_CORRECT, "first_hour": phase.get("first_hour")}
    rows = store.prediction_identities(epoch) if phase.get("phase") == "prediction" else []
    if not rows:
        return dict(out, ranking=[], hours=[], open=[], stats=None, check=None)

    targets = {int(h["hour"]): h for h in btc_hours if int(h["epoch"]) == epoch}
    counted = _counted(targets)
    ctrs = {r["pubkey"]: Counters(r, targets, counted) for r in rows}

    # The core's ranking now, from the node's own counters: ranked by accuracy
    # first, then the rest (which the core orders by training score).
    def now_key(r):
        ranked = int(r["correct"]) >= MIN_CORRECT
        return (not ranked,) + rank_key(int(r["hours"]), int(r["correct"]), r.get("sol_tick"))
    ahead = [h for h in (running_hour, running_hour + 1) if h is not None] if running_hour is not None else []
    ranking = []
    for r in sorted(rows, key=now_key)[:TOP_SHOWN]:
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
        t = tally(rows, h, ctrs, deadline_s, final_only=True)
        tgt = targets.get(h)
        up = None if tgt is None or tgt.get("filled") else int(tgt["up"])
        lead = t["leader"]["answer"] if t["leader"] else None
        t.update(up=up, leader_hit=_judge(lead, up), majority_hit=_judge(t["majority"], up),
                 consensus_hit=_judge(t["consensus"], up))
        hours_out.append(t)
        h += 1
    open_ = []
    for h in ahead:
        if any(x["hour"] == h for x in hours_out):
            continue
        t = tally(rows, h, ctrs, deadline_s, final_only=False)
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
        "agreement": AGREEMENT,
        "vs_leader": versus("leader_hit"),
        "vs_majority": versus("majority_hit"),
        "vs_consensus": versus("consensus_hit"),
    }
    return dict(out, ranking=ranking, ranked=sum(1 for r in rows if int(r["correct"]) >= MIN_CORRECT),
                hours=hours_out, open=open_, stats=stats, check=check(rows, targets, counted))
