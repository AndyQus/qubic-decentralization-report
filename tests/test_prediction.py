"""The core's official count of BTC predictions (qdr/prediction.py): rebuilt per
hour from the stored message-84 replies, checked against the node's counters,
and set beside this page's own calls -- never mixed into them."""
import pytest

from qdr import antask, prediction
from qdr.store import Store

BASE = 40655                     # base_hour of epoch 242
FIRST = 40658                    # its first counted hour
DL = 3060


def answers(by_hour: dict, default: int = 2) -> str:
    """168 answer bytes as hex; slot i is hour BASE + 1 + i."""
    return "".join(f"{by_hour.get(BASE + 1 + i, default):02x}" for i in range(168))


def row(pk, ans, first=FIRST, hours=0, correct=0, read_at=0, tick=None):
    return {"pubkey": pk, "identity": pk.upper()[:60].ljust(60, "A"), "first_hour": first, "hours": hours,
            "correct": correct, "sol_tick": tick, "sol_index": 0, "base_hour": BASE, "answers": ans,
            "read_at": read_at}


def targets(ups: dict, filled=()):
    return {h: {"hour": h, "up": u, "filled": 1 if h in filled else 0} for h, u in ups.items()}


def test_identity_round_trip_and_checksum():
    pk = "11" * 32
    ident = antask.identity_from_pubkey(pk)
    assert antask.pubkey_from_identity(ident) == pk
    assert antask.pubkey_from_identity(ident.lower()) == pk
    bad = ident[:-1] + ("A" if ident[-1] != "A" else "B")
    with pytest.raises(ValueError):
        antask.pubkey_from_identity(bad)
    with pytest.raises(ValueError):
        antask.pubkey_from_identity("ABC")


def test_answer_reads_the_slot_of_the_hour():
    r = row("a", answers({FIRST: 1, FIRST + 1: 0}))
    assert prediction.answer(r, FIRST) == 1
    assert prediction.answer(r, FIRST + 1) == 0
    assert prediction.answer(r, FIRST + 2) == 2          # none
    assert prediction.answer(r, BASE) is None            # before the first slot
    assert prediction.answer(r, BASE + 169) is None      # past the 168 slots


def test_counters_count_from_the_first_hour_and_skip_filled_hours():
    tg = targets({FIRST - 1: 1, FIRST: 1, FIRST + 1: 0, FIRST + 2: 1, FIRST + 3: 0}, filled={FIRST + 2})
    counted = prediction._counted(tg)
    r = row("a", answers({FIRST - 1: 1, FIRST: 1, FIRST + 1: 1, FIRST + 2: 1, FIRST + 3: 2}))
    c = prediction.Counters(r, tg, counted)
    assert c.before(FIRST) == (0, 0)
    assert c.before(FIRST + 1) == (1, 1)                 # FIRST right
    assert c.before(FIRST + 2) == (2, 1)                 # FIRST+1 wrong
    assert c.before(FIRST + 3) == (2, 1)                 # FIRST+2 filled: counted for nobody
    assert c.before(FIRST + 4) == (3, 1)                 # FIRST+3: no answer counts as wrong
    assert c.before(FIRST + 99) == (3, 1)


def test_check_matches_the_node_counters_and_skips_what_is_not_stored():
    tg = targets({FIRST: 1, FIRST + 1: 0})
    counted = prediction._counted(tg)
    good = row("a", answers({FIRST: 1, FIRST + 1: 1}), hours=2, correct=1)
    wrong = row("b", answers({FIRST: 1, FIRST + 1: 0}), hours=2, correct=1)    # we rebuild 2
    ahead = row("c", answers({}), hours=3, correct=0)                          # 3rd hour not stored
    assert prediction.check([good, wrong, ahead], tg, counted) == {"checked": 2, "matched": 1}


def test_tally_votes_and_the_leader_needs_fifty_correct():
    hours = list(range(FIRST, FIRST + 60))
    tg = targets({h: 1 for h in hours})
    counted = prediction._counted(tg)
    h = FIRST + 60
    late = antask.hour_at(h)                             # read after the deadline of h
    # a: 55 of 60 right, answers down for h; b: 58 of 60 but only from hour 2 -> fewer
    # counted hours; c: 45 of 60, not ranked; d: qualified after h, not taking part.
    a = row("a", answers({**{x: 1 for x in hours[:55]}, **{x: 0 for x in hours[55:]}, h: 0}), read_at=late)
    b = row("b", answers({**{x: 1 for x in hours}, h: 1}), first=FIRST + 2, read_at=late)
    c = row("c", answers({**{x: 1 for x in hours[:45]}, h: 1}), read_at=late)
    d = row("d", answers({h: 1}), first=h + 1, read_at=late)
    rows = [a, b, c, d]
    ctrs = {r["pubkey"]: prediction.Counters(r, tg, counted) for r in rows}
    t = prediction.tally(rows, h, ctrs, DL, final_only=True)
    assert (t["participants"], t["ups"], t["downs"], t["nones"]) == (3, 2, 1, 0)
    assert t["majority"] == 1
    # b: 58/58 = 100 % beats a: 55/60
    assert t["leader"]["identity"].startswith("B") and t["leader"]["answer"] == 1
    assert (t["leader"]["hours"], t["leader"]["correct"]) == (58, 58)


def test_a_reply_read_before_the_deadline_is_not_final():
    h = FIRST + 1
    tg = targets({FIRST: 1})
    counted = prediction._counted(tg)
    early = prediction.deadline_at(h, DL) - 1
    rows = [row("a", answers({h: 1}), read_at=early), row("b", answers({h: 0}), read_at=early + 10)]
    ctrs = {r["pubkey"]: prediction.Counters(r, tg, counted) for r in rows}
    closed = prediction.tally(rows, h, ctrs, DL, final_only=True)
    assert (closed["participants"], closed["read"], closed["downs"]) == (2, 1, 1)
    assert closed["majority"] == 0
    opened = prediction.tally(rows, h, ctrs, DL, final_only=False)
    assert opened["read"] == 2 and opened["majority"] == 2        # tie: no majority


def test_rank_key_compares_accuracy_exactly():
    k = prediction.rank_key
    assert k(72, 54, 5) > k(108, 81, 9)                  # same 75 %: more counted hours first
    assert k(100, 80, 9) < k(50, 39, 1)                  # 80 % before 78 %


def test_view_rebuilds_the_epoch_and_compares_with_our_calls(tmp_path):
    store = Store(str(tmp_path / "q.db"))
    hours = list(range(FIRST, FIRST + 4))
    ups = {FIRST: 1, FIRST + 1: 0, FIRST + 2: 1, FIRST + 3: 1}
    store.put_btc_hours(242, [{"hour": h, "up": ups[h], "live": True} for h in hours], 0)
    read_at = antask.hour_at(FIRST + 4)
    phase = {"phase": "prediction", "first_hour": FIRST, "deadline_s": DL}
    rows = [dict(row("a" * 64, answers({FIRST: 1, FIRST + 1: 0, FIRST + 2: 0, FIRST + 3: 1, FIRST + 4: 1,
                                        FIRST + 5: 0}), hours=4, correct=3)),
            dict(row("b" * 64, answers({FIRST: 1, FIRST + 1: 1, FIRST + 2: 1, FIRST + 3: 1, FIRST + 4: 0,
                                        FIRST + 5: 0}), hours=4, correct=3)),
            dict(row("c" * 64, answers({FIRST: 0, FIRST + 1: 0, FIRST + 2: 1, FIRST + 3: 0, FIRST + 4: 1,
                                        FIRST + 5: 0}), hours=4, correct=2))]
    store.put_prediction_read(242, phase, rows, 676, 676, read_at)
    ours = {FIRST: {"call": 1}, FIRST + 1: {"call": 1}, FIRST + 3: {"call": 2}}
    v = prediction.view(store, store.btc_hours(epoch=242), ours, running_hour=FIRST + 5, now=read_at + 60)

    assert v["check"] == {"checked": 3, "matched": 3}
    assert v["ranked"] == 0 and all(not r["ranked"] for r in v["ranking"])
    closed = {x["hour"]: x for x in v["hours"]}
    # every hour whose deadline passed before the read: FIRST .. FIRST+4
    assert sorted(closed) == list(range(FIRST, FIRST + 5))
    assert closed[FIRST]["majority"] == 1 and closed[FIRST]["majority_hit"] is True
    assert closed[FIRST + 4]["up"] is None                # not stored yet: no verdict
    assert v["stats"]["majority"] == {"calls": 4, "hits": 4, "unsure": 0, "rate": 1.0}
    assert v["stats"]["leader"]["calls"] == 0             # no one has 50 correct
    # ours on the same hours: FIRST hit, FIRST+1 miss; "?" at FIRST+3 is not a call
    vm = v["stats"]["vs_majority"]
    assert vm["hours"] == 2 and vm["ours"]["hits"] == 1 and vm["core"]["hits"] == 2
    # read at the full hour: the hour under way closes 9 minutes later, so both are open
    assert [x["hour"] for x in v["open"]] == [FIRST + 5, FIRST + 6]
    assert v["ranking"][0]["ahead"][0]["hour"] == FIRST + 5


def test_view_in_training_or_unread():
    store = Store(":memory:")
    assert prediction.view(store, [], {}, None) is None
    store.put_prediction_read(243, {"phase": "training"}, [], 0, 0, 1)
    v = prediction.view(store, [], {}, None)
    assert v["phase"] == "training" and v["ranking"] == [] and v["stats"] is None


def test_next_read_is_just_after_a_deadline():
    # deadlines fall at :09 UTC (an hour ends on the full hour, 51 min earlier)
    t0 = antask.hour_at(FIRST)                           # a full hour
    nxt = prediction.next_read_at(t0, DL, after_s=90)
    assert nxt - t0 == 9 * 60 + 90
    assert prediction.next_read_at(t0 + 11 * 60, DL, after_s=90) - t0 == 1800 + 11 * 60   # capped at 30 min


def test_consensus_needs_55_percent_on_one_side():
    """The Jetski ANN Explorer's mark, shown on qubic.church: an hour gets a
    consensus call only when at least 55 % of the votes agree; "no answer" is
    no vote. The simple majority calls every hour that is not a tie."""
    h = FIRST + 1
    tg = targets({FIRST: 1})
    counted = prediction._counted(tg)
    late = antask.hour_at(h)

    def run(n_up, n_down, n_none=0):
        rows = ([row(f"u{i}", answers({h: 1}), read_at=late) for i in range(n_up)] +
                [row(f"d{i}", answers({h: 0}), read_at=late) for i in range(n_down)] +
                [row(f"n{i}", answers({}), read_at=late) for i in range(n_none)])
        ctrs = {r["pubkey"]: prediction.Counters(r, tg, counted) for r in rows}
        return prediction.tally(rows, h, ctrs, DL, final_only=True)

    t = run(77, 72)                        # 51.7 %: majority up, no consensus
    assert t["majority"] == 1 and t["consensus"] == 2 and t["agree"] == round(77 / 149, 4)
    t = run(11, 9, n_none=30)              # 55 % of the 20 votes: consensus
    assert t["agree"] == 0.55 and t["consensus"] == 1
    t = run(10, 10)                        # tie: no call either way
    assert t["majority"] == 2 and t["consensus"] == 2
    t = run(0, 0, n_none=3)                # nobody voted
    assert t["agree"] is None and t["consensus"] == 2


# -- v1.316.0 (epoch 243): deadline H-1:00, candidates, the 24-hour leader -------------

DL316 = 3600


def test_known_before_follows_the_deadline():
    h = FIRST + 30
    # H-1:09: H-1 is stored at ~H-1:05, before the close -> counters up to H-1
    assert prediction.known_before(h, 3060) == h
    # H-1:00: H-1 is stored only after the close -> counters up to H-2
    assert prediction.known_before(h, DL316) == h - 1


def test_next_read_follows_the_nodes_deadline():
    t0 = antask.hour_at(FIRST)                           # a full hour = a deadline at 60 min
    assert prediction.next_read_at(t0, DL316, after_s=90) - t0 == 90
    assert prediction.DEFAULT_DEADLINE_S == DL316


def test_the_official_leader_at_h_minus_1_00_does_not_know_h_minus_1():
    """With the deadline at H-1:00 the core has not counted H-1 when H closes:
    the #1 at the close is ranked on the hours up to H-2."""
    hours = list(range(FIRST, FIRST + 60))
    h = FIRST + 61                                       # H-1 = FIRST + 60, not counted yet
    tg = targets({**{x: 1 for x in hours}, FIRST + 60: 0})
    counted = prediction._counted(tg)
    late = antask.hour_at(h)
    # a: 59/60 on the known hours, right on H-1; b: 60/60 known, wrong on H-1
    a = row("a", answers({**{x: 1 for x in hours[1:]}, hours[0]: 0, FIRST + 60: 0, h: 0}), read_at=late)
    b = row("b", answers({**{x: 1 for x in hours}, FIRST + 60: 1, h: 1}), read_at=late)
    ctrs = {r["pubkey"]: prediction.Counters(r, tg, counted) for r in (a, b)}
    t = prediction.tally([a, b], h, ctrs, DL316, final_only=True)
    assert t["leader"]["identity"].startswith("B") and (t["leader"]["hours"], t["leader"]["correct"]) == (60, 60)
    t = prediction.tally([a, b], h, ctrs, 3060, final_only=True)    # the old deadline knows H-1: a tie on 60/61 ...
    assert (t["leader"]["hours"], t["leader"]["correct"]) == (61, 60)


def test_leader24_takes_the_best_of_the_last_24_known_hours_candidates_included():
    hours = list(range(FIRST, FIRST + 40))
    h = FIRST + 41                                       # known: up to FIRST + 39 (H-2)
    tg = targets({x: 1 for x in hours + [FIRST + 40]})
    counted = prediction._counted(tg)
    late = antask.hour_at(h)
    window = hours[-24:]                                 # FIRST+16 .. FIRST+39
    # comp: right on all 40 but wrong on 4 of the window -> 20/24
    comp = row("c" * 64, answers({**{x: 1 for x in hours}, **{x: 0 for x in window[:4]}, h: 1}), read_at=late)
    # cand: a candidate, 22/24 in the window, bad before it -> best over 24 h
    cand = dict(row("d" * 64, answers({**{x: 0 for x in hours[:16]}, **{x: 1 for x in window[2:]}, h: 0}),
                    read_at=late), computor=0)
    # newb: always right, but took part only from window[3]: the 3 skipped hours
    # count as wrong (CFB 2026-12-08) -> 21/24
    newb = row("e" * 64, answers({**{x: 1 for x in hours}, h: 1}), first=window[3], read_at=late)
    rows = [comp, cand, newb]
    ctrs = {r["pubkey"]: prediction.Counters(r, tg, counted) for r in rows}
    t = prediction.tally(rows, h, ctrs, DL316, final_only=True, counted=counted)
    L = t["leader24"]
    assert L["identity"].startswith("D") and L["computor"] is False
    assert (L["correct"], L["hours"], L["decided_over"], L["answer"]) == (22, 24, 24, 0)
    # the vote and the official #1 stay the computors'
    assert t["participants"] == 2 and t["candidates"] == 1 and t["ups"] == 2 and t["downs"] == 0
    # without the candidate, the newcomer's 21 beats nobody: comp has 20
    t = prediction.tally([comp, newb], h, ctrs, DL316, final_only=True, counted=counted)
    assert t["leader24"]["identity"].startswith("E") and t["leader24"]["correct"] == 21


def test_leader24_breaks_a_tie_by_looking_further_back():
    """CFB 2026-12-08: "You check 25 hours then, 26, 27, 28..." """
    hours = list(range(FIRST, FIRST + 30))
    h = FIRST + 31
    tg = targets({x: 1 for x in hours + [FIRST + 30]})
    counted = prediction._counted(tg)
    late = antask.hour_at(h)
    win = hours[-24:]                                    # FIRST+6 .. FIRST+29
    # both 23/24 in the window; x is right on the hour before it, y is not
    x = row("x", answers({**{k: 1 for k in hours}, win[0]: 0, h: 1}), read_at=late)
    y = row("y", answers({**{k: 1 for k in hours}, hours[5]: 0, win[5]: 0, h: 0}), read_at=late)
    # z: also 23/24 and right before the window, but wrong 27 hours back -> out at 27
    z = row("z", answers({**{k: 1 for k in hours}, win[9]: 0, hours[3]: 0, h: 0}), read_at=late)
    ctrs = {r["pubkey"]: prediction.Counters(r, tg, counted) for r in (x, y, z)}
    t = prediction.tally([x, y, z], h, ctrs, DL316, final_only=True, counted=counted)
    L = t["leader24"]
    assert L["identity"].startswith("X") and L["correct"] == 23 and L["decided_over"] == 27
    # too early in the phase: fewer than 24 counted hours known
    t = prediction.tally([x, y], FIRST + 20, ctrs, DL316, final_only=True, counted=counted)
    assert t["leader24"] is None


def test_leader24_counts_a_skipped_answer_as_wrong():
    hours = list(range(FIRST, FIRST + 26))
    h = FIRST + 27
    tg = targets({x: 1 for x in hours + [FIRST + 26]})
    counted = prediction._counted(tg)
    late = antask.hour_at(h)
    win = hours[-24:]
    a = row("a", answers({**{k: 1 for k in hours}, win[0]: 2, win[1]: 2, h: 1}), read_at=late)   # 22: two "?"
    b = row("b", answers({**{k: 1 for k in hours}, win[0]: 0, h: 0}), read_at=late)               # 23
    ctrs = {r["pubkey"]: prediction.Counters(r, tg, counted) for r in (a, b)}
    t = prediction.tally([a, b], h, ctrs, DL316, final_only=True, counted=counted)
    assert t["leader24"]["identity"].startswith("B") and t["leader24"]["correct"] == 23


def test_store_keeps_candidates_apart_and_lists_solution_identities(tmp_path):
    store = Store(str(tmp_path / "q.db"))
    rows = [row("a" * 64, answers({})), dict(row("b" * 64, answers({})), computor=0)]
    store.put_prediction_read(243, {"phase": "prediction", "first_hour": FIRST, "deadline_s": DL316}, rows, 2, 2, 1)
    got = {r["pubkey"]: r["computor"] for r in store.prediction_identities(243)}
    assert got == {"a" * 64: 1, "b" * 64: 0}
    sol = lambda tick, pk, score: {"tick": tick, "tx_index": 0, "pubkey": pk, "nonce": "00" * 32,
                                   "parent_tick": 0, "parent_index": 4294967295, "anchor_tick": 1, "score": score}
    store.put_ant_solutions(243, [sol(1, "11" * 32, 5000), sol(2, "22" * 32, 4000), sol(3, "11" * 32, 3000)])
    assert store.ant_solution_pubkeys(243) == ["11" * 32, "22" * 32]


def test_read_asks_computors_and_candidates(monkeypatch, tmp_path):
    from qdr import antnode
    store = Store(str(tmp_path / "q.db"))
    comp_pk, cand_pk = "11" * 32, "22" * 32
    comp_id = antask.identity_from_pubkey(comp_pk)
    monkeypatch.setattr(antnode, "query_prediction_phase", lambda ip, timeout=5.0: {
        "phase": "prediction", "first_hour": FIRST, "deadline_s": DL316, "threshold": 8760, "source_ip": ip})

    class Ctx:
        epoch = 243
    monkeypatch.setattr(antnode, "query_epoch_context", lambda ip, timeout=5.0: Ctx())
    asked = []

    def ids(ips, pks):
        asked.extend(pks)
        return {pk: {"qualified": True, "first_hour": FIRST, "hours": 0, "correct": 0, "solution": None,
                     "base_hour": BASE, "answers": answers({})} for pk in pks}
    monkeypatch.setattr(antnode, "query_prediction_identities", ids)
    got = prediction.read(store, ["1.2.3.4"], lambda e: [comp_id], now=5,
                          candidates=lambda e: [comp_pk, cand_pk])
    assert sorted(asked) == [comp_pk, cand_pk]           # the computor is not asked twice
    assert got["candidates"] == 1 and got["deadline_s"] == DL316
    flags = {r["pubkey"]: r["computor"] for r in store.prediction_identities(243)}
    assert flags == {comp_pk: 1, cand_pk: 0}


def test_last_window_ranks_the_last_100_hours_candidates_included():
    """CFB 2026-12-09: networks are retrained, so only the last 100 candles."""
    hours = list(range(FIRST, FIRST + 120))
    tg = targets({x: 1 for x in hours})
    counted = prediction._counted(tg)
    old, win = hours[:20], hours[20:]
    # comp: perfect in the first 20 hours, then 60 of 100 -> whole epoch would favour it
    comp = row("c" * 64, answers({**{x: 1 for x in old}, **{x: 1 for x in win[:60]}, **{x: 0 for x in win[60:]}}),
               tick=5)
    # cand: wrong at first, 80 of the last 100
    cand = dict(row("d" * 64, answers({**{x: 0 for x in old}, **{x: 1 for x in win[:80]}, **{x: 0 for x in win[80:]}}),
                    tick=9), computor=0)
    # newb: always right, but took part only from win[50]: 50 skipped hours are wrong
    newb = row("e" * 64, answers({x: 1 for x in hours}), first=win[50], tick=1)
    rows = [comp, cand, newb]
    ctrs = {r["pubkey"]: prediction.Counters(r, tg, counted) for r in rows}
    L = prediction.last_window(rows, ctrs, counted)
    assert L["hours"] == 100 and L["window_h"] == 100
    assert L["from_at"] == antask.hour_at(win[0]) - 3600 and L["to_at"] == antask.hour_at(win[-1])
    got = [(r["identity"][0], r["correct"], r["hours"], r["computor"]) for r in L["ranking"]]
    assert got == [("D", 80, 100, False), ("C", 60, 100, True), ("E", 50, 100, True)]
    assert L["ranking"][0]["rate"] == 0.8
    # fewer hours than the window: all of them, and the count says so
    L = prediction.last_window(rows, ctrs, counted[:30])
    assert L["hours"] == 30 and L["ranking"][0]["identity"].startswith("C") and L["ranking"][0]["correct"] == 30
    # a tie: the lower solution tick first
    L = prediction.last_window([comp, newb], ctrs, counted[-50:])
    assert [r["identity"][0] for r in L["ranking"]] == ["E", "C"]
    # nothing closed yet
    assert prediction.last_window(rows, ctrs, [])["ranking"] == []


def test_view_carries_the_last_100_hours(tmp_path):
    store = Store(str(tmp_path / "q.db"))
    hours = list(range(FIRST, FIRST + 4))
    store.put_btc_hours(242, [{"hour": h, "up": 1, "live": True} for h in hours], 0)
    read_at = antask.hour_at(FIRST + 4)
    phase = {"phase": "prediction", "first_hour": FIRST, "deadline_s": DL}
    rows = [row("a" * 64, answers({h: 1 for h in hours}), hours=4, correct=4),
            row("b" * 64, answers({h: 0 for h in hours}), hours=4, correct=0)]
    store.put_prediction_read(242, phase, rows, 676, 676, read_at)
    v = prediction.view(store, store.btc_hours(epoch=242), {}, running_hour=FIRST + 5, now=read_at + 60)
    L = v["last100"]
    assert L["hours"] == 4 and L["window_h"] == 100
    assert [(r["correct"], r["hours"]) for r in L["ranking"]] == [(4, 4), (0, 4)]


# -- v1.318.0 (epoch 245): the candidates' threshold and eviction -------------------

def test_candidate_threshold_follows_the_core_release():
    from qdr import antnode
    assert antnode.candidate_threshold(244, 8760) == 8760      # one threshold for both groups
    assert antnode.candidate_threshold(245, 8760) == 4100      # v1.318.0, PR #1113
    assert antnode.candidate_threshold(246, 8760) == 8760      # v1.319.0, PR #1120: one again
    assert antnode.candidate_threshold(None, 8760) == 8760


def _read_245(monkeypatch, store, replies_by_pk, candidates, computors=(), now=5):
    from qdr import antnode
    monkeypatch.setattr(antnode, "query_prediction_phase", lambda ip, timeout=5.0: {
        "phase": "prediction", "first_hour": FIRST, "deadline_s": DL316, "threshold": 8760, "source_ip": ip})

    class Ctx:
        epoch = 245
    monkeypatch.setattr(antnode, "query_epoch_context", lambda ip, timeout=5.0: Ctx())
    asked = []

    def ids(ips, pks):
        asked.extend(pks)
        return {pk: replies_by_pk(pk) for pk in pks}
    monkeypatch.setattr(antnode, "query_prediction_identities", ids)
    got = prediction.read(store, ["1.2.3.4"], lambda e: [antask.identity_from_pubkey(p) for p in computors],
                          now=now, candidates=lambda e: list(candidates))
    return got, asked


def _reply(qualified):
    return {"qualified": qualified, "first_hour": FIRST if qualified else None, "hours": 0, "correct": 0,
            "solution": None, "base_hour": BASE, "answers": answers({})}


def test_an_evicted_candidate_is_marked_and_still_asked(monkeypatch, tmp_path):
    store = Store(str(tmp_path / "q.db"))
    comp, cand = "11" * 32, "22" * 32
    t0 = antask.hour_at(FIRST + 5) - DL316 + 90          # read just after hour FIRST+5 closed
    _read_245(monkeypatch, store, lambda pk: _reply(True), [cand], [comp], now=t0)
    # later the candidate is gone from the core's table -- and from our list of best solutions
    got, asked = _read_245(monkeypatch, store, lambda pk: _reply(pk == comp), [], [comp], now=t0 + 7200)
    assert cand in asked                                  # still asked: only its reply tells
    assert got["evicted"] == 1
    rows = {r["pubkey"]: r for r in store.prediction_identities(245)}
    assert rows[cand]["evicted_after"] == FIRST + 5        # the last hour closed at its last good read
    assert rows[comp]["evicted_after"] is None
    # an evicted candidate is not asked again
    _, asked = _read_245(monkeypatch, store, lambda pk: _reply(pk == comp), [], [comp], now=t0 + 9000)
    assert cand not in asked


def test_nothing_is_marked_when_a_computor_drops_out(monkeypatch, tmp_path):
    """Computors are never evicted: a node that reports one unqualified is not trusted."""
    store = Store(str(tmp_path / "q.db"))
    comp, cand = "11" * 32, "22" * 32
    _read_245(monkeypatch, store, lambda pk: _reply(True), [cand], [comp])
    got, _ = _read_245(monkeypatch, store, lambda pk: _reply(False), [cand], [comp], now=99)
    assert got["evicted"] == 0
    assert all(r["evicted_after"] is None for r in store.prediction_identities(245))


def test_an_evicted_candidate_takes_no_part_after_its_last_hour():
    hours = list(range(FIRST, FIRST + 6))
    tg = targets({h: 1 for h in hours})
    counted = prediction._counted(tg)
    r = dict(row("c", answers({h: 1 for h in hours})), computor=0, evicted_after=FIRST + 2)
    c = prediction.Counters(r, tg, counted)
    assert c.before(FIRST + 3) == (3, 3)
    assert c.before(FIRST + 6) == (3, 3)                 # no counted hours after the eviction
    assert prediction.answer(r, FIRST + 2) == 1
    assert prediction.answer(r, FIRST + 3) is None
    late = antask.hour_at(FIRST + 9)
    t = prediction.tally([dict(r, read_at=late)], FIRST + 4, {"c": c}, DL316, final_only=True, counted=counted)
    assert t["candidates"] == 0 and t["leader24"] is None


# -- hours the network stood still in (CFB, 2026-12-26) ----------------------------------

def test_standstill_hours_leave_our_rates_but_not_the_cores_counters(tmp_path):
    store = Store(str(tmp_path / "q.db"))
    hours = list(range(FIRST, FIRST + 4))
    tick = {FIRST: 3000, FIRST + 1: 6000, FIRST + 2: 6010, FIRST + 3: 9000}     # FIRST+2 passed in a standstill
    store.put_btc_hours(242, [{"hour": h, "up": 1, "live": True, "append_tick": tick[h]} for h in hours], 0)
    read_at = antask.hour_at(FIRST + 4)
    phase = {"phase": "prediction", "first_hour": FIRST, "deadline_s": DL}
    rows = [row("a" * 64, answers({FIRST: 1, FIRST + 1: 1, FIRST + 2: 0, FIRST + 3: 1}), hours=4, correct=3)]
    store.put_prediction_read(242, phase, rows, 676, 676, read_at)
    v = prediction.view(store, store.btc_hours(epoch=242), {FIRST + 2: {"call": 0}}, running_hour=FIRST + 5,
                        now=read_at + 60)
    assert v["standstill"] == [FIRST + 2]
    assert v["check"] == {"checked": 1, "matched": 1}            # the core counted the hour: the check must too
    assert v["ranking"][0]["hours"] == 4 and v["ranking"][0]["correct"] == 3
    assert v["stats"]["majority"] == {"calls": 3, "hits": 3, "unsure": 0, "rate": 1.0}
    assert v["stats"]["vs_majority"]["hours"] == 0
    assert (v["last100"]["hours"], v["last100"]["ranking"][0]["correct"]) == (3, 3)
