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
