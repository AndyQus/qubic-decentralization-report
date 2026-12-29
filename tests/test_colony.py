"""The colony's call: rebuilt from public data, written down once, judged honestly.

Pinned here:

  * ANT_SOLU log entries parse to the solution and its address (tick, tx index),
    and a lineage walks back to the root -- or is reported incomplete;
  * a solution is graded on the live hours stored in a tick BEFORE its anchor;
  * a call is recorded only from a network that reproduced every logged error,
    only while its hour is still unknown, and never rewritten;
  * verdicts and rates: "unsure" is a miss, an hour not yet stored is no verdict,
    and the naive baselines are computed on the same hours;
  * the API carries calls and rates, and /v1/btc/summary stays small and wordy.

The replayer is a fake here (the real one is C++, tools/replayer, checked
bit-exact against qubic/core's ground truth when it is built). No network.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from qdr import antask, antnode, colony  # noqa: E402
from qdr.store import Store  # noqa: E402

BASE = 40316
W = 8760


def sol_hex(parent=(0, 0xFFFFFFFF), anchor=100, score=4300, result=0, pk=b"\x01" * 32, nonce=b"\x02" * 32):
    raw = b"ANT_SOLU" + pk + nonce + struct.pack("<IIIII", parent[0], parent[1], anchor, score, result)
    return raw.hex()


def entry(tick, idx, **kw):
    return {"tick": tick, "transactionIndex": idx, "logType": 255, "rawData": "0x" + sol_hex(**kw)}


# -- logs and lineage -------------------------------------------------------------

def test_a_solution_log_parses_to_its_address_and_parent():
    s = colony.parse_solution(entry(500, 7, parent=(400, 3), anchor=490, score=4100))
    assert (s["tick"], s["tx_index"], s["parent_tick"], s["parent_index"]) == (500, 7, 400, 3)
    assert s["anchor_tick"] == 490 and s["score"] == 4100 and s["result"] == 0
    assert s["pubkey"] == "01" * 32
    assert colony.parse_solution({"tick": 1, "transactionIndex": 0, "rawData": "0x" + "00" * 92}) is None


def test_lineage_walks_to_the_root_or_reports_a_gap(tmp_path):
    store = Store(str(tmp_path / "q.db"))
    rows = [colony.parse_solution(e) for e in (
        entry(100, 1), entry(200, 2, parent=(100, 1)), entry(300, 0, parent=(200, 2)))]
    store.put_ant_solutions(240, rows)
    chain = colony.lineage(store, 300, 0)
    assert [(r["tick"], r["tx_index"]) for r in chain] == [(100, 1), (200, 2), (300, 0)]
    store.put_ant_solutions(240, [colony.parse_solution(entry(400, 0, parent=(999, 9)))])
    assert colony.lineage(store, 400, 0) is None


def test_scan_keeps_only_accepted_solutions_and_resumes(tmp_path):
    store = Store(str(tmp_path / "q.db"))

    class Bob:
        def __init__(self):
            self.asked = []

        def _call(self, method, params):
            self.asked.append(params[0])
            assert params[0]["logType"] == 255
            return [entry(101, 0), entry(102, 1, result=4), {"tick": 103, "transactionIndex": 0, "rawData": "0xabcd"}]

    bob = Bob()
    out = colony.scan(store, bob, 240, initial_tick=100, head=120, chunk=50)
    assert out["new"] == 1 and store.ant_solution_count(240) == 1
    assert store.colony_scan_tick(240) == 120
    colony.scan(store, bob, 240, initial_tick=100, head=130, chunk=50)
    assert bob.asked[-1]["fromTick"] == 121


def test_shift_limit_counts_hours_stored_before_the_anchor():
    ticks = [1000, 1010, 1020]
    assert colony.shift_limit_at(1010, ticks, 168) == 1       # stored IN 1010 does not count
    assert colony.shift_limit_at(1011, ticks, 168) == 2
    assert colony.shift_limit_at(5000, ticks, 2) == 2


# -- verdicts ----------------------------------------------------------------------

def test_unsure_is_an_abstention_and_an_unknown_hour_no_verdict():
    # CFB, 2026-11-24: "?" is an abstention -- neither a hit nor a miss.
    judged = colony.judge([{"hour": 1, "call": 1, "up": 1}, {"hour": 2, "call": 2, "up": 0},
                           {"hour": 3, "call": 0, "up": None}, {"hour": 4, "call": 0, "up": 1}])
    assert [c["hit"] for c in judged] == [True, None, None, False]
    assert [c["abstained"] for c in judged] == [False, True, False, False]
    r = colony.rate(judged)
    assert r == {"calls": 2, "hits": 1, "unsure": 1, "rate": 0.5}


def test_baselines_are_scored_on_the_same_hours():
    hours = [{"hour": h, "up": u} for h, u in ((1, 1), (2, 1), (3, 0), (4, 0))]
    judged = colony.judge([{"hour": h, "call": 1, "up": u} for h, u in ((2, 1), (3, 0), (4, 0))])
    b = colony.baselines(hours, judged)
    assert b["always_up"] == round(1 / 3, 4)
    assert b["always_down"] == round(2 / 3, 4)
    assert b["repeat_last"] == round(2 / 3, 4)      # 1->1 yes, 1->0 no, 0->0 yes


def test_a_streak_needs_hits_in_consecutive_hours():
    judged = colony.judge([{"hour": h, "call": 1, "up": u} for h, u in
                           ((1, 1), (2, 1), (3, 0), (4, 1), (5, 1), (6, 1), (8, 1), (9, 1))])
    # 4-6 is the longest run; hour 7 has no call, so 8-9 starts a new one.
    assert colony.streak(judged) == {"longest": 3, "current": 2}
    assert colony.streak([]) == {"longest": 0, "current": 0}


def test_run_chance_is_what_luck_alone_gives():
    assert colony.run_chance(1, 1) == 0.5
    assert colony.run_chance(2, 2) == 0.25
    assert colony.run_chance(3, 2) == 0.375          # HHx, xHH minus HHH counted twice
    assert colony.run_chance(4, 5) == 0.0
    assert colony.run_chance(168, 5) == 0.9409       # a streak of 5 is near certain per epoch
    assert 0.44 < colony.run_chance(38, 5) < 0.46


def test_a_call_is_never_rewritten(tmp_path):
    store = Store(str(tmp_path / "q.db"))
    row = {"hour": BASE + 3, "epoch": 240, "call": 1, "net_tick": 5, "net_index": 0, "pubkey": "aa",
           "net_error": 3500, "net_shift": 2, "made_at": 100}
    assert store.put_btc_call(row) is True
    assert store.put_btc_call(dict(row, call=0, made_at=200)) is False
    assert store.btc_calls()[0]["call"] == 1


# -- the tracker with a fake replayer ------------------------------------------------

class FakeReplayer:
    def __init__(self, errors: dict, trits: str = "0110"):
        self.path = "fake"
        self.errors, self.trits = errors, trits
        self.seed, self.known, self.walked = None, {}, []

    def start(self, seed):
        self.seed, self.known = seed, {}

    def close(self):
        self.seed, self.known = None, {}

    def targets(self, bits):
        self.bits = bits

    def load(self, ref, shift, ann, error):
        self.known[ref] = (error, shift)

    def walk(self, ref, parent, pubkey, nonce, anchor, limit):
        self.walked.append((ref, parent, limit))
        self.known[ref] = (self.errors[ref], 0)
        return self.errors[ref], 0

    def dump(self, ref):
        return 0, "00"

    def calls(self, ref, n):
        return self.trits[:n]


@pytest.fixture()
def live(monkeypatch, tmp_path):
    """A node answering for epoch 240 with two live hours; next hour BASE + 3."""
    targets = bytes([i % 2 for i in range(W)] + [0, 1])
    data_hash = antask.k12_hex(targets[:W])

    class Ctx:
        spectrum_digest = "ab" * 32
    Ctx.data_hash = data_hash

    class Info:
        tick, initial_tick, source_ip = 2000, 100, "203.0.113.7"

    task = {"epoch": 240, "base_hour": BASE, "shift_limit": 2, "targets": targets}
    series = {"next_hour": BASE + 3, "points": [{"hour": BASE + 1, "append_tick": 150, "flags": 0},
                                                {"hour": BASE + 2, "append_tick": 250, "flags": 0}]}
    monkeypatch.setattr(antnode, "best_epoch_context", lambda peers: Ctx)
    monkeypatch.setattr(antnode, "query_system_info", lambda ip: Info)
    monkeypatch.setattr(antnode, "read_feed", lambda peers, info: (task, series))
    monkeypatch.setattr(antnode, "fetch_peers", lambda: ["203.0.113.7"])
    monkeypatch.setattr(antnode, "query_price_series", lambda ip, h, n: {"next_hour": BASE + 3})
    monkeypatch.setattr(colony.Replayer, "available", staticmethod(lambda path="": True))
    monkeypatch.setattr(colony, "scan", lambda *a, **k: {"calls": 0, "new": 0})
    monkeypatch.setattr(colony, "indexed_head", lambda bob, tick: tick)
    # Half way through the running hour BASE+3; the coming hour BASE+4 starts
    # when BASE+3 ends.
    monkeypatch.setattr(colony.time, "time", lambda: antask.hour_at(BASE + 3) - 1800)
    store = Store(str(tmp_path / "q.db"))
    store.put_ant_solutions(240, [colony.parse_solution(e) for e in (
        entry(200, 0, anchor=120, score=4300), entry(300, 1, parent=(200, 0), anchor=260, score=4200))])
    store.put_colony_anchor(120, "11" * 32)
    store.put_colony_anchor(260, "22" * 32)
    return store


def test_a_verified_lineage_calls_the_coming_hour_before_it_begins(live):
    rep = FakeReplayer({"200:0": 4300, "300:1": 4200}, trits="0001")
    tracker = colony.Tracker(live, rep)
    st = tracker.step(object(), ["203.0.113.7"])
    assert st["state"] == "tracking", st
    # Anchors 120 and 260: 0 and 2 live hours stored before them.
    assert [w[2] for w in rep.walked] == [0, 2]
    calls = live.btc_calls()
    assert len(calls) == 1 and calls[0]["hour"] == BASE + 4
    assert calls[0]["call"] == 1            # trits[j], j = hour - base - 1 = 3
    assert calls[0]["made_at"] < antask.hour_at(BASE + 4) - 3600
    assert calls[0]["net_tick"] == 300 and calls[0]["net_error"] == 4200


def test_no_call_while_the_lineage_is_still_being_caught_up(live, monkeypatch):
    monkeypatch.setattr(colony, "WALKS_PER_STEP", 1)
    rep = FakeReplayer({"200:0": 4300, "300:1": 4200}, trits="0001")
    tracker = colony.Tracker(live, rep)
    st = tracker.step(object(), ["x"])
    assert st["state"] == "catching-up" and st["call"] is None
    assert live.btc_calls() == []
    st = tracker.step(object(), ["x"])          # the leaf is reached: now it calls
    assert st["state"] == "tracking" and live.btc_calls()[0]["net_tick"] == 300


def test_a_rebuild_that_misses_the_logged_error_records_nothing(live):
    rep = FakeReplayer({"200:0": 4300, "300:1": 4199})
    st = colony.Tracker(live, rep).step(object(), ["203.0.113.7"])
    assert st["state"] == "mismatch"
    assert live.btc_calls() == []


def test_no_call_once_the_hour_has_arrived(live, monkeypatch):
    monkeypatch.setattr(antnode, "query_price_series", lambda ip, h, n: {"next_hour": BASE + 4})
    colony.Tracker(live, FakeReplayer({"200:0": 4300, "300:1": 4200})).step(object(), ["x"])
    assert live.btc_calls() == []


def test_no_call_once_the_coming_hour_has_begun(live, monkeypatch):
    monkeypatch.setattr(colony.time, "time", lambda: antask.hour_at(BASE + 3) + 10)
    colony.Tracker(live, FakeReplayer({"200:0": 4300, "300:1": 4200}, trits="0001")).step(object(), ["x"])
    assert live.btc_calls() == []


def test_a_bob_still_on_an_older_epoch_is_reported_not_scanned(live, monkeypatch):
    # 2026-12-02: bob.qubic.li answered while frozen in epoch 241; its indexing
    # tick capped the scan before epoch 242 began and the page said "no-solutions".
    scanned = []
    monkeypatch.setattr(colony, "scan", lambda *a, **k: scanned.append(1) or {"calls": 0, "new": 0})

    class Behind:
        def status(self):
            return {"currentProcessingEpoch": 239, "currentIndexingTick": 50}

    st = colony.Tracker(live, FakeReplayer({"200:0": 4300, "300:1": 4200})).step(Behind(), ["x"])
    assert st["state"] == "bob-behind" and "239" in st["detail"]
    assert scanned == [] and live.btc_calls() == []
    # not recorded: the next node's step may take minutes, the page must not show this one's state
    assert (live.colony_status() or {}).get("state") != "bob-behind"

    class Current:
        def status(self):
            return {"currentProcessingEpoch": 240}

    st = colony.Tracker(live, FakeReplayer({"200:0": 4300, "300:1": 4200}, trits="0001")).step(Current(), ["x"])
    assert st["state"] == "tracking", st


def test_without_the_replayer_it_says_so(live, monkeypatch):
    monkeypatch.setattr(colony.Replayer, "available", staticmethod(lambda path="": False))
    st = colony.Tracker(live, FakeReplayer({})).step(object(), ["x"])
    assert st["state"] == "no-replayer"
    assert live.colony_status()["state"] == "no-replayer"


# -- API -------------------------------------------------------------------------------

@pytest.fixture()
def client(tmp_path, monkeypatch):
    import api.server as server
    from tests.test_btc import _bundle

    store = Store(str(tmp_path / "qdr.db"))
    monkeypatch.setattr(server, "_store", store)
    monkeypatch.setattr(server, "_mining_cache", {"at": 0.0, "data": None, "prev_count": None, "prev_at": 0.0})
    monkeypatch.setattr(server, "get_client", lambda: None)
    monkeypatch.setattr(antnode, "collect", lambda *a, **k: _bundle())
    c = TestClient(server.app)
    c.store = store
    return c


def _call(hour, call, made=1):
    return {"hour": hour, "epoch": 240, "call": call, "net_tick": 900, "net_index": 1, "pubkey": "cd" * 32,
            "net_error": 3490, "net_shift": 3, "made_at": made}


def test_calls_and_verdicts_ride_on_the_hours(client):
    from tests.test_btc import _hours
    client.store.put_btc_hours(240, _hours(), seen_at=1)        # BASE+1 down, BASE+2 up
    client.store.put_btc_call(_call(BASE + 1, 1))              # miss
    client.store.put_btc_call(_call(BASE + 2, 1))              # hit
    client.store.put_btc_call(_call(BASE + 3, 0))              # the next hour, open
    body = client.get("/v1/btc").json()
    live = {h["hour"]: h for h in body["hours"] if h["live"]}
    assert live[BASE + 1]["hit"] is False and live[BASE + 2]["hit"] is True
    assert body["call"]["available"] is True and body["call"]["hour"] == BASE + 3 and body["call"]["call"] == 0
    assert body["stats"]["epoch"]["calls"] == 2 and body["stats"]["epoch"]["hits"] == 1
    assert [h.get("hit") for h in body["record"]["hours"]] == [False, True]


def test_the_summary_is_small_and_wordy(client):
    from tests.test_btc import _hours
    client.store.put_btc_hours(240, _hours(), seen_at=1)
    client.store.put_btc_call(_call(BASE + 2, 1))
    client.store.put_btc_call(_call(BASE + 3, 0))
    s = client.get("/v1/btc/summary").json()
    assert set(s) == {"status", "epoch", "updated_at", "next", "call_status", "last", "rates", "coin_toss",
                      "price_source"}
    assert s["next"]["call"] == "down" and s["call_status"] == "available"
    assert s["last"][-1] == {"from": s["last"][-1]["to"] - 3600, "to": s["last"][-1]["to"],
                             "dir": "up", "price": None, "change_pct": None, "call": "up", "hit": True}
    assert len(client.get("/v1/btc/summary").content) < 3000


def test_a_dying_replayer_is_reported_with_its_reasons(live):
    class Dying(FakeReplayer):
        def walk(self, *a, **k):
            raise colony.ReplayerError("replayer exited (code -4)")

    st = colony.Tracker(live, Dying({})).step(object(), ["x"])
    assert st["state"] == "replayer-failed" and "code -4" in st["detail"]
    assert "cpu_avx2" in st and "memory_limit_mb" in st
    assert live.btc_calls() == []


def test_the_scan_stops_where_bob_has_indexed():
    class Bob:
        def status(self):
            return {"currentIndexingTick": 950}
    assert colony.indexed_head(Bob(), 1000) == 949

    class Mute:
        def status(self):
            raise OSError("down")
    assert colony.indexed_head(Mute(), 1000) == 900


def test_a_missing_ancestor_is_read_again_from_its_tick(tmp_path):
    store = Store(str(tmp_path / "q.db"))
    store.put_ant_solutions(240, [colony.parse_solution(entry(300, 0, parent=(200, 2)))])

    class Bob:
        def _call(self, method, params):
            assert params[0]["fromTick"] == params[0]["toTick"] == 200
            return [entry(200, 2), entry(200, 3)]

    assert colony.lineage(store, 300, 0) is None
    assert colony.heal(store, Bob(), 240, 300, 0) == 2
    assert [r["tick"] for r in colony.lineage(store, 300, 0)] == [200, 300]


def test_the_overview_sums_prices_moves_and_calls(client):
    hours = [{"hour": BASE + 1, "up": False, "live": True, "append_tick": 3000, "price": 100.0},
             {"hour": BASE + 2, "up": True, "live": True, "append_tick": 6000, "price": 110.0},
             {"hour": BASE + 3, "up": False, "live": True, "append_tick": 9000, "price": 99.0}]
    client.store.put_btc_hours(240, hours, seen_at=1)
    client.store.put_btc_call(_call(BASE + 2, 1))      # hit
    client.store.put_btc_call(_call(BASE + 3, 1))      # miss
    by_hour = client.get("/v1/btc/overview?group=hour").json()
    rows = {r["hour"]: r for r in by_hour["rows"]}
    assert rows[BASE + 2]["change_pct"] == 10.0 and rows[BASE + 2]["hit"] is True
    assert rows[BASE + 3]["change_pct"] == -10.0 and rows[BASE + 3]["hit"] is False
    assert rows[BASE + 2]["prev_price"] == 100.0 and rows[BASE + 3]["prev_price"] == 110.0
    assert rows[BASE + 1]["change_pct"] is None              # nothing stored before it
    assert rows[BASE + 1]["prev_price"] is None
    ep = client.get("/v1/btc/overview?group=epoch").json()["rows"][0]
    assert (ep["epoch"], ep["hours"], ep["open"], ep["close"], ep["calls"], ep["hits"]) == (240, 3, 100.0, 99.0, 2, 1)
    assert ep["change_pct"] == -1.0 and ep["rate"] == 0.5
    assert client.get("/v1/btc/overview?group=month").json()["rows"][0]["month"] == "2026-11"


def test_an_old_store_gains_the_price_column(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE btc_hours (hour INTEGER PRIMARY KEY, epoch INTEGER NOT NULL, up INTEGER NOT NULL,"
                " filled INTEGER NOT NULL DEFAULT 0, append_tick INTEGER, first_seen_at INTEGER NOT NULL)")
    con.execute("INSERT INTO btc_hours VALUES (1, 240, 1, 0, 5, 9)")
    con.commit(); con.close()
    store = Store(str(path))
    store.put_btc_hours(240, [{"hour": 1, "up": True, "live": True, "price": 123.0}], seen_at=10)
    assert store.btc_hours()[0]["price"] == 123.0 and store.btc_hours()[0]["first_seen_at"] == 9


# -- the accuracy rule (CFB, 2026-11-24; docs/CONCEPT_BTC_RANKING.de.md) -------------

def _hours_pts(ups, first_tick=1000, step=1000):
    """Live hours BASE+1.. with targets `ups`, each stored `step` ticks after the last."""
    return [{"hour": BASE + 1 + j, "j": j, "up": u, "append_tick": first_tick + j * step}
            for j, u in enumerate(ups)]


def test_hour_points_map_emits_targets_and_append_ticks():
    targets = bytes([0] * W + [1, 0])
    pts = colony.hour_points({"targets": targets, "shift_limit": 2, "base_hour": BASE},
                             {"points": [{"hour": BASE + 1, "append_tick": 150}, {"hour": BASE + 2, "append_tick": 250}]})
    assert pts == [{"hour": BASE + 1, "j": 0, "up": 1, "append_tick": 150},
                   {"hour": BASE + 2, "j": 1, "up": 0, "append_tick": 250}]


def test_a_network_is_judged_only_on_hours_it_could_not_have_known():
    hours = _hours_pts([1, 1, 1, 1, 1, 1])           # stored in ticks 1000, 2000, ... 6000
    # Born in tick 2500: after hour j=1 was stored (2000), before j=2 (3000).
    # Hour h counts if h-2 was stored after its birth: h-2 = j=2 -> h = j=4, j=5.
    rec = colony.net_record("111111", 2500, hours, window_h=48)
    assert rec == {"hits": 2, "misses": 0, "abstained": 0, "decided": 2}
    # A network born before every hour still never counts the first two live
    # hours: the hour two before them is not a live hour.
    assert colony.net_record("111111", 1, hours, window_h=48)["decided"] == 4


def test_unsure_and_missing_outputs_are_abstentions_and_the_window_rolls():
    hours = _hours_pts([1, 0, 1, 0, 1, 0])
    rec = colony.net_record("1012", 1, hours, window_h=48)   # j2 "1" hit, j3 "2" unsure, j4/j5 missing
    assert rec == {"hits": 1, "misses": 0, "abstained": 3, "decided": 1}
    # Only the last 2 hours (j4, j5) are in a 2-hour window.
    assert colony.net_record("101010", 1, hours, window_h=2) == {"hits": 2, "misses": 0, "abstained": 0,
                                                                "decided": 2}


def test_the_strip_marks_every_window_hour_and_matches_the_record():
    hours = _hours_pts([1, 0, 1, 0, 1, 0])
    # Born in tick 2500: j0..j3 not counted (h-2 stored before birth or no h-2).
    assert colony.net_strip("000102", 2500, hours, window_h=48) == "....0?"   # j4 up, called down
    s = colony.net_strip("1012", 1, hours, window_h=48)
    assert s == "..1???"
    rec = colony.net_record("1012", 1, hours, window_h=48)
    assert (rec["hits"], rec["misses"], rec["abstained"]) == (s.count("1"), s.count("0"), s.count("?"))
    assert colony.net_strip("101010", 1, hours, window_h=2) == "11"


def test_wilson_high_mirrors_the_low_bound():
    assert colony.wilson_high(0, 0) == 1.0
    assert round(colony.wilson_high(0, 5), 2) == 0.43
    lo, hi = colony.wilson_low(34, 48), colony.wilson_high(34, 48)
    assert lo < 34 / 48 < hi and round(lo, 4) == 0.5682


def test_the_board_keeps_one_row_per_identity_best_first():
    hours = _hours_pts([1, 1, 0, 1, 1, 0])
    a, b = "aa" * 32, "bb" * 32

    def cand(tick, pk, trits):
        rec = colony.net_record(trits, tick, hours)
        return dict(tick=tick, tx_index=0, pubkey=pk, trits=trits, error=4000, shift=0, depth=1,
                    **rec, wilson=colony.wilson_low(rec["hits"], rec["decided"]))
    cands = sorted([cand(1, a, "110110"), cand(2, a, "110111"), cand(3, b, "001001")], key=colony.rank_key)
    bd = colony.board(cands, hours, chosen=cands[0], window_h=48)
    assert [r["pubkey"] for r in bd["rows"]] == [a, b]
    assert bd["rows"][0]["tick"] == 1 and bd["rows"][0]["calls"] and not bd["rows"][1]["calls"]
    assert bd["rows"][0]["strip"] == "..1111" and bd["rows"][1]["strip"] == "..0000"
    assert len(bd["rows"][0]["identity"]) == 60 and bd["rows"][0]["wilson_high"] > bd["rows"][0]["wilson"]
    assert [h["up"] for h in bd["hours"]] == [1, 1, 0, 1, 1, 0] and bd["always_up"] == round(4 / 6, 4)
    assert len(colony.board(cands, hours, shown=1)["rows"]) == 1
    # The hour under way and the next one: each computor's own call for them.
    bd = colony.board(cands, hours, ahead=[(BASE + 7, 6), (BASE + 8, 7)])
    assert [h["hour"] for h in bd["ahead"]] == [BASE + 7, BASE + 8]
    assert bd["rows"][0]["ahead"] == [{"hour": BASE + 7, "call": 2}, {"hour": BASE + 8, "call": 2}]


def test_ahead_calls_read_the_slot_and_stop_at_the_shift_cap():
    trits = "1" * 6 + "02" + "1" * (colony.SHIFT_CAP - 8)
    got = colony.ahead_calls(trits, [(BASE + 7, 6), (BASE + 8, 7), (BASE + 169, colony.SHIFT_CAP)])
    assert [g["call"] for g in got] == [0, 2, None]


def test_identity_from_pubkey_matches_the_core():
    from qdr import antask
    assert antask.identity_from_pubkey("00" * 32) == "A" * 56 + "FXIB"
    assert antask.identity_from_pubkey(
        "9c271162af232a5b5b7fb4d064dd631ba10202e3b6a402d0e1277281ab2b6729"
    ) == "MAMWBDOEAGUVQCNLOHATRBJBTRUAJWPKJREGPETBBGPDLVRNSOOVVGFBCVRB"


def test_wilson_punishes_small_samples():
    assert colony.wilson_low(0, 0) == 0.0
    assert round(colony.wilson_low(5, 5), 2) == 0.57
    assert colony.wilson_low(60, 100) > colony.wilson_low(5, 5) - 0.1
    assert colony.wilson_low(30, 40) > colony.wilson_low(6, 7)


def _cand(tick, hits, decided, error=4000, shift=0):
    return {"tick": tick, "tx_index": 0, "hits": hits, "decided": decided, "error": error, "shift": shift,
            "wilson": colony.wilson_low(hits, decided)}


def test_selection_needs_enough_hours_then_takes_the_best_lower_bound():
    few = [_cand(1, 5, 5), _cand(2, 3, 4)]
    assert colony.select_network(few, min_decided=12) is None        # fallback to the score
    cands = [_cand(1, 12, 12, error=3400), _cand(2, 30, 40, error=4300), _cand(3, 20, 40, error=3300)]
    assert colony.select_network(cands, min_decided=12)["tick"] == 1
    # Fewer errors (the score) does not buy a place: 20/40 loses to 30/40.
    assert colony.select_network(cands[1:], min_decided=12)["tick"] == 2


def test_without_records_the_accuracy_rule_falls_back_to_the_score_network(live):
    rep = FakeReplayer({"200:0": 4300, "300:1": 4200}, trits="0001")
    st = colony.Tracker(live, rep).step(object(), ["x"])
    assert st["selection"]["rule"] == "score-fallback"
    acc = live.btc_calls_accuracy()
    assert len(acc) == 1 and acc[0]["fallback"] == 1 and acc[0]["call"] == 1
    assert acc[0]["net_tick"] == live.btc_calls()[0]["net_tick"] == 300
    # Every rebuilt network keeps its outputs.
    assert {(r["tick"], r["depth"]) for r in live.colony_outputs(240)} == {(200, 1), (300, 2)}


def test_a_second_identity_is_rebuilt_and_the_best_record_calls(live, monkeypatch):
    # A second tree with a worse score: its lineage is rebuilt beside the best one.
    live.put_ant_solutions(240, [colony.parse_solution(entry(210, 4, anchor=120, score=4340, pk=b"\x03" * 32))])
    monkeypatch.setattr(colony, "RECORD_MIN_DECIDED", 0)

    class Rep(FakeReplayer):
        def calls(self, ref, n):
            return ("0000" if ref == "210:4" else "0001")[:n]

    rep = Rep({"200:0": 4300, "300:1": 4200, "210:4": 4340})
    st = colony.Tracker(live, rep).step(object(), ["x"])
    assert "210:4" in rep.known
    assert [l["pubkey"][:2] for l in st["lines"]] == ["01", "03"]
    assert st["selection"]["rule"] == "accuracy" and st["ranking"]
    acc = live.btc_calls_accuracy()
    assert acc[0]["fallback"] == 0 and acc[0]["net_decided"] is not None
    assert live.btc_calls()[0]["net_tick"] == 300           # the score rule is untouched


def test_a_side_line_that_misses_its_error_is_set_aside_not_the_best_one(live):
    live.put_ant_solutions(240, [colony.parse_solution(entry(210, 4, anchor=120, score=4340, pk=b"\x03" * 32))])
    rep = FakeReplayer({"200:0": 4300, "300:1": 4200, "210:4": 4999}, trits="0001")
    tracker = colony.Tracker(live, rep)
    st = tracker.step(object(), ["x"])
    assert st["state"] == "tracking" and st["lines"][1]["state"] == "mismatch"
    assert "210:4" in tracker.bad and not live.has_colony_output(210, 4)
    assert len(live.btc_calls()) == 1


def test_the_api_shows_the_accuracy_call_and_both_rules(client):
    from tests.test_btc import _hours
    client.store.put_btc_hours(240, _hours(), seen_at=1)        # BASE+1 down, BASE+2 up
    client.store.put_btc_call(_call(BASE + 1, 1))              # score: miss
    client.store.put_btc_call(_call(BASE + 2, 0))              # score: miss
    acc = dict(_call(BASE + 2, 1), net_hits=9, net_decided=12, net_abstained=1, fallback=0)
    client.store.put_btc_call_accuracy(acc)                    # accuracy: hit
    client.store.put_btc_call_accuracy(dict(_call(BASE + 3, 2), net_hits=None, net_decided=None,
                                            net_abstained=None, fallback=1))
    body = client.get("/v1/btc").json()
    live = {h["hour"]: h for h in body["hours"] if h["live"]}
    assert live[BASE + 1]["rule"] == "score" and live[BASE + 1]["hit"] is False
    assert live[BASE + 2]["rule"] == "accuracy" and live[BASE + 2]["hit"] is True
    rules = body["stats"]["rules"]
    assert rules["hours"] == 1 and rules["score"]["hits"] == 0 and rules["accuracy"]["hits"] == 1
    assert rules["measured"]["calls"] == 1
    call = body["call"]
    assert call["hour"] == BASE + 3 and call["call"] == 2 and call["rule"] == "accuracy" and call["fallback"]
    assert call["rules"]["score"]["upcoming"] is None


def test_an_unsure_call_is_shown_as_an_abstention(client):
    from tests.test_btc import _hours
    client.store.put_btc_hours(240, _hours(), seen_at=1)
    client.store.put_btc_call(_call(BASE + 2, 2))
    body = client.get("/v1/btc").json()
    h = [h for h in body["hours"] if h["hour"] == BASE + 2][0]
    assert h["hit"] is None and h["abstained"] is True
    assert body["stats"]["epoch"]["calls"] == 0 and body["stats"]["epoch"]["unsure"] == 1


def test_a_side_line_without_tick_data_never_holds_up_the_call(live):
    # The second tree's anchor tick is served by no node.
    live.put_ant_solutions(240, [colony.parse_solution(entry(210, 4, anchor=777, score=4340, pk=b"\x03" * 32))])
    st = colony.Tracker(live, FakeReplayer({"200:0": 4300, "300:1": 4200}, trits="0001")).step(object(), ["x"])
    assert st["lines"][1]["state"] == "anchor-unavailable"
    assert len(live.btc_calls()) == 1 and len(live.btc_calls_accuracy()) == 1


def test_the_best_tip_per_identity_comes_from_the_score_index(tmp_path):
    store = Store(str(tmp_path / "q.db"))
    store.put_ant_solutions(240, [colony.parse_solution(e) for e in (
        entry(100, 0, score=4000, pk=b"\x01" * 32), entry(101, 0, score=3900, pk=b"\x01" * 32),
        entry(102, 0, score=3950, pk=b"\x02" * 32), entry(103, 0, score=3950, pk=b"\x03" * 32),
        entry(104, 0, score=3800, pk=b"\x01" * 32))])
    tips = store.best_ant_solutions_per_identity(240, 2)
    assert [(t["tick"], t["pubkey"][:2]) for t in tips] == [(104, "01"), (103, "03")]   # tie: newer first


def test_shift_limit_skips_base_hour_stored_last_epoch():
    """Epoch 241: base_hour 40487 was stored live in epoch 240 (tick 92239961).
    It is the frame's end, not a live hour, and must not raise the shift limit."""
    from qdr import colony
    task = {"base_hour": 40487}
    series = {"points": [
        {"hour": 40487, "append_tick": 92239961},
        {"hour": 40488, "append_tick": 92260016},
        {"hour": 40489, "append_tick": 92261271},
        {"hour": 40490, "append_tick": 92262876},
    ]}
    ticks = colony.live_append_ticks(task, series)
    assert ticks == [92260016, 92261271, 92262876]
    assert colony.shift_limit_at(92264013, ticks, 168) == 3     # the node's own task.shift_limit
    assert colony.shift_limit_at(92261000, ticks, 168) == 1
    # Epoch 240's shape: base hour from the bootstrap file, append tick 0.
    assert colony.live_append_ticks({"base_hour": 1}, {"points": [{"hour": 1, "append_tick": 0},
                                                                   {"hour": 2, "append_tick": 5}]}) == [5]


# -- where a network's links point (CFB, 2026-12-24) --------------------------------

def _ann(wiring: list[int], p: int, lut: int = 0) -> str:
    """An ANN dump in qubic/core's layout: P*2 uint16 wiring, up to epoch 245 then
    P*9 LUT bytes."""
    return (struct.pack(f"<{p * 2}H", *wiring) + bytes(p * lut)).hex()


def test_link_directions_counts_lower_higher_and_adjacent():
    # neuron 0 reads 1 and 2; neuron 1 reads 0 and 1 (itself); neuron 2 reads 1 and 0
    d = colony.link_directions(_ann([1, 2, 0, 1, 1, 0], 3))
    assert d == {"lower": 3, "higher": 2, "prev": 2, "next": 1, "links": 6}
    assert colony.link_directions(_ann([1, 2, 0, 1, 1, 0], 3, lut=9), lut=9) == d       # epoch 245's layout
    assert colony.link_directions("00") is None
    assert colony.link_directions("zz") is None


def test_link_flags_one_way_and_chain():
    p = 128
    # every neuron reads k-1 twice (neuron 0 reads 1): a pure chain downwards
    chain = [x for k in range(p) for x in ((k - 1, k - 1) if k else (1, 1))]
    d = colony.link_directions(_ann(chain, p))
    assert d["lower"] == 254 and d["prev"] == 254
    assert colony.link_flags(d) == ["one_way", "chain"]
    # random-like wiring: half up, half down, few adjacent
    mixed = [x for k in range(p) for x in (((k + 37) % p), ((k + 91) % p))]
    assert colony.link_flags(colony.link_directions(_ann(mixed, p))) == []


def test_links_summary_best_per_identity_and_epoch_gate():
    rows = [
        {"pubkey": "11" * 32, "tick": 10, "tx_index": 0, "error": 4000,
         "links_lower": 250, "links_higher": 6, "links_prev": 3, "links_next": 2},
        {"pubkey": "11" * 32, "tick": 20, "tx_index": 0, "error": 3900,     # better: this one counts
         "links_lower": 126, "links_higher": 128, "links_prev": 2, "links_next": 1},
        {"pubkey": "22" * 32, "tick": 30, "tx_index": 1, "error": 3950,
         "links_lower": 240, "links_higher": 14, "links_prev": 1, "links_next": 0},
        {"pubkey": "33" * 32, "tick": 40, "tx_index": 0, "error": 3800,     # not counted yet
         "links_lower": None, "links_higher": None, "links_prev": None, "links_next": None},
    ]
    s = colony.links_summary(rows, 245)
    assert s["identities"] == 2 and s["nets"] == 3
    assert [f["tick"] for f in s["flagged"]] == [30]
    assert s["flagged"][0]["flags"] == ["one_way"]
    assert s["share_lower_min"] == round(126 / 254, 4)
    assert colony.links_summary(rows, 244) is None


def test_kept_outputs_carry_links_from_epoch_245(tmp_path):
    store = Store(str(tmp_path / "q.db"))
    p = 128
    mixed = [x for k in range(p) for x in (((k + 37) % p), ((k + 91) % p))]

    class Rep(FakeReplayer):
        def dump(self, ref):
            return 0, _ann(mixed, p, lut=9 if ref in ("5:0", "6:0") else 0)

    tr = colony.Tracker(store, Rep({}))
    node = {"tick": 5, "tx_index": 0, "pubkey": "aa" * 32, "anchor_tick": 4}
    tr._keep_outputs(245, node, 3900, 0, 1)
    tr._keep_outputs(244, dict(node, tick=6), 3900, 0, 1)
    rows = {r["tick"]: r for r in store.colony_outputs(245) + store.colony_outputs(244)}
    assert rows[5]["links_lower"] + rows[5]["links_higher"] == 256
    assert rows[6]["links_lower"] is None            # before in-place update: not counted
    tr._keep_outputs(246, dict(node, tick=7), 4180, 0, 1)            # no LUTs from epoch 246 on
    r = store.colony_outputs(246)[0]
    assert (r["links_lower"], r["links_higher"]) == (rows[5]["links_lower"], rows[5]["links_higher"])
    # a row kept before v0.24.0 is filled once the replayer holds its network
    store.set_colony_output_links(5, 0, {"links_lower": None, "links_higher": None,
                                         "links_prev": None, "links_next": None})
    tr.rep.known["5:0"] = (3900, 0)
    out = store.colony_outputs(245)
    assert tr._fill_links(245, out) == 1
    assert store.colony_outputs(245)[0]["links_lower"] is not None


def test_api_tracker_carries_the_link_summary(tmp_path):
    from api import server
    store = Store(str(tmp_path / "q.db"))
    assert server._tracker(store) is None
    store.set_colony_status({"state": "tracking", "links": {"identities": 3, "flagged": []}}, 1)
    assert server._tracker(store) == {"links": {"identities": 3, "flagged": []}}
    store.set_tracker_status({"epoch": 245, "judged": 5}, 1)
    t = server._tracker(store)
    assert t["judged"] == 5 and t["links"]["identities"] == 3


# -- hours the network stood still in (CFB, 2026-12-26) ----------------------------------

def test_standstill_hours_are_those_stored_right_after_the_hour_before():
    from qdr import antask
    # Epoch 245, 2026-12-25: the real append ticks around the standstill.
    ticks = {41208: 94567576, 41209: 94568726, 41210: 94568736, 41211: 94568746, 41212: 94568756, 41213: 94568766,
             41214: 94568781, 41215: 94568791, 41216: 94568801, 41217: 94571506, 41218: 94575041}
    rows = [{"hour": h, "append_tick": t} for h, t in ticks.items()]
    assert antask.standstill_hours(rows) == set(range(41210, 41217))
    # An unknown tick, its own or the previous one, never makes a standstill hour.
    assert antask.standstill_hours([{"hour": 1, "append_tick": None}, {"hour": 2, "append_tick": 5},
                                    {"hour": 4, "append_tick": 6}, {"hour": 5}]) == set()


def test_the_window_skips_standstill_hours_and_reaches_further_back():
    hours = _hours_pts([1, 1, 1, 1, 0, 1])
    hours[4]["append_tick"] = hours[3]["append_tick"] + 10
    assert [h["j"] for h in colony.window_hours(hours, 3)] == [2, 3, 5]
    # j4 (missed) counts for nothing
    assert colony.net_record("111111", 1, hours, window_h=48) == {"hits": 3, "misses": 0, "abstained": 0, "decided": 3}


def test_a_call_for_a_standstill_hour_counts_nowhere(client):
    hours = [{"hour": BASE + 1, "up": True, "live": True, "append_tick": 3000, "price": 100.0},
             {"hour": BASE + 2, "up": True, "live": True, "append_tick": 6000, "price": 110.0},
             {"hour": BASE + 3, "up": False, "live": True, "append_tick": 6010, "price": 99.0}]
    client.store.put_btc_hours(240, hours, seen_at=1)
    client.store.put_btc_call(_call(BASE + 2, 1))      # hit
    client.store.put_btc_call(_call(BASE + 3, 1))      # would be a miss
    rows = {r["hour"]: r for r in client.get("/v1/btc/overview?group=hour").json()["rows"]}
    assert rows[BASE + 3]["standstill"] is True and rows[BASE + 3]["hit"] is None and rows[BASE + 3]["call"] == 1
    assert rows[BASE + 2]["standstill"] is False and rows[BASE + 2]["hit"] is True
    ep = client.get("/v1/btc/overview?group=epoch").json()["rows"][0]
    assert (ep["hours"], ep["calls"], ep["hits"]) == (3, 1, 1)
    st = client.get("/v1/btc").json()["stats"]["epoch"]
    assert (st["calls"], st["hits"], st["unsure"]) == (1, 1, 0)


# -- two network designs, two replayers (v0.26.0) ------------------------------------

def test_the_epoch_picks_the_replayer(monkeypatch):
    monkeypatch.delenv("QDR_REPLAYER", raising=False)
    monkeypatch.setattr(colony, "cpu_has_avx2", lambda: True)
    assert colony.pick_replayer(245) == "/usr/local/bin/qdr-replay-lut"
    assert colony.pick_replayer(246) == colony.pick_replayer() == "/usr/local/bin/qdr-replay"
    monkeypatch.setattr(colony, "cpu_has_avx2", lambda: False)
    monkeypatch.setattr(colony.os.path, "isfile", lambda p: True)
    assert colony.pick_replayer(245) == "/usr/local/bin/qdr-replay-lut-portable"
    assert colony.pick_replayer(246) == "/usr/local/bin/qdr-replay-portable"
    monkeypatch.setenv("QDR_REPLAYER", "/x/mine")
    assert colony.pick_replayer(245) == colony.pick_replayer(246) == "/x/mine"


def test_the_image_builds_both_replayers():
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    for name in ("/qdr-replay", "/qdr-replay-portable", "/qdr-replay-lut", "/qdr-replay-lut-portable"):
        assert f"{name} " in text.split("COPY --from=replayer", 1)[1].splitlines()[0]


def test_a_new_epoch_switches_the_replayer(live, monkeypatch):
    monkeypatch.delenv("QDR_REPLAYER", raising=False)
    monkeypatch.setattr(colony, "cpu_has_avx2", lambda: True)
    monkeypatch.setattr(colony, "WIRING_ONLY_FROM_EPOCH", 240)
    tracker = colony.Tracker(live)
    rep = FakeReplayer({"200:0": 4300, "300:1": 4200})
    tracker.rep = rep
    tracker.step(object(), ["x"])
    assert rep.path == "/usr/local/bin/qdr-replay"
    monkeypatch.setattr(colony, "WIRING_ONLY_FROM_EPOCH", 241)
    tracker.epoch = None                                    # as when the epoch changes
    tracker.step(object(), ["x"])
    assert rep.path == "/usr/local/bin/qdr-replay-lut"


def test_walking_stops_when_the_time_is_spent(live, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(colony.time, "time", lambda: clock[0])

    class Slow(FakeReplayer):
        def walk(self, *a):
            clock[0] += 30
            return super().walk(*a)

    tracker = colony.Tracker(live, Slow({"200:0": 4300, "300:1": 4200}))
    chain = colony.lineage(live, 300, 1)
    adv = tracker._advance(240, chain, ["x"], [], 25, seconds=20)
    assert adv["walked"] == 1 and adv["last"][0] == 0       # the walk under way ends, no other begins
    adv = tracker._advance(240, chain, ["x"], [], 25, seconds=20)
    assert adv["walked"] == 1 and adv["last"][0] == 1       # the next step goes on from there
