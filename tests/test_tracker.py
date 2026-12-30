"""The computors' warning signs (qdr/tracker.py, docs/CONCEPT_BTC_TRACKER.md)."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from qdr import antask, tracker  # noqa: E402
from qdr.store import Store  # noqa: E402

EPOCH = 244
DL = 3600


def pk(i: int) -> str:
    return (bytes([i]) * 32).hex()


def ans_hex(key: str, hour: int, sol_tick: int, answer: int, index: int = 0) -> str:
    return (tracker.PRED_ANS_HEX + key + struct.pack("<IIII", hour, sol_tick, index, answer).hex())


def test_parse_answer_reads_the_core_layout():
    # A real entry from bob.qubic.global, 2026-12-23 (hour 41159).
    e = {"hex": "505245445f414e539199dd94b9a17c0b1a01c4ae53b5f43416b25d96e4b8dbeffeedb9c9d4872905"
                "c7a00000227e9e050100000001000000", "tick": 94282117, "epoch": 244}
    a = tracker.parse_answer(e)
    assert a["hour"] == 41159 and a["sol_tick"] == 94273058 and a["sol_index"] == 1 and a["answer"] == 1
    assert a["pubkey"].startswith("9199dd94")
    assert tracker.parse_answer({"hex": "414e545f534f4c55" + "00" * 60}) is None


def test_expected_tick_follows_the_anchor_rate():
    anchors = [(1000, 50_000), (4600, 53_200)]          # 3200 ticks per hour
    assert tracker.expected_tick(8200, anchors, (4600, 53_200)) == 56_400


class FakeBob:
    """Hour closes every 3200 ticks; PRED_ANS of hour h in tick close(h)."""

    def __init__(self, hours: dict[int, list[tuple[str, int, int]]], first_close: int, first_hour: int,
                 head: int, epoch: int = EPOCH):
        self.hours, self.first_close, self.first_hour, self.head, self.epoch = hours, first_close, first_hour, head, epoch
        self.calls = 0

    def close(self, h: int) -> int:
        return self.first_close + (h - self.first_hour) * 3200

    def status(self):
        return {"currentIndexingTick": self.head, "currentProcessingEpoch": self.epoch}

    def _call(self, method, params):
        self.calls += 1
        lo, hi = params[0]["fromTick"], params[0]["toTick"]
        out = []
        for h, rows in self.hours.items():
            t = self.close(h)
            if lo <= t <= hi:
                out += [{"hex": ans_hex(k, h, st, a), "tick": t, "epoch": EPOCH} for k, a, st in rows]
        return out


def test_read_finds_every_closed_hour_and_stores_it(tmp_path):
    st = Store(str(tmp_path / "t.db"))
    first = 41100
    hours = {h: [(pk(1), h % 2, 100), (pk(2), 1, 200)] for h in range(first, first + 5)}
    now = tracker.deadline_at(first + 4, DL) + 200
    bob = FakeBob(hours, 1_000_000, first, head=1_000_000 + 4 * 3200 + 3000)
    got = tracker.read(st, bob, EPOCH, first, DL, now=now)
    assert got["read"] == 5 and got["missing"] == 0
    assert st.tracker_close_ticks(EPOCH) == {h: bob.close(h) for h in hours}
    stored = st.tracker_hours(EPOCH)
    assert stored[first][1] == bytes([0, 1]) and list(stored[first][2]) == [100, 200]


def test_read_after_the_epoch_ended_needs_stored_anchors(tmp_path):
    st = Store(str(tmp_path / "t.db"))
    bob = FakeBob({41100: [(pk(1), 1, 5)]}, 1_000_000, 41100, head=5_000_000, epoch=EPOCH + 1)
    got = tracker.read(st, bob, EPOCH, 41100, DL, now=tracker.deadline_at(41100, DL) + 200)
    assert got["state"] == "epoch-over"


def test_note_nets_sees_an_old_network_sent_again(tmp_path):
    st = Store(str(tmp_path / "t.db"))
    base = 41000
    read_at = tracker.deadline_at(base + 10, DL) + 60     # hours up to base+10 closed
    old = [{"pubkey": pk(1), "sol_tick": 10, "sol_index": 0, "base_hour": base, "answers": "00" * 168, "computor": 1},
           {"pubkey": pk(2), "sol_tick": 10, "sol_index": 0, "base_hour": base, "answers": "00" * 168, "computor": 1}]
    new = [dict(old[0], sol_tick=20),                                              # same answers ahead
           dict(old[1], sol_tick=20, answers="00" * 10 + "01" * 158)]               # new answers ahead
    assert tracker.note_nets(st, EPOCH, old, new, read_at, DL) == 2
    assert st.tracker_nets(EPOCH, since=0) == {pk(1): [1, 1], pk(2): [1, 0]}
    # unchanged solution: nothing new
    assert tracker.note_nets(st, EPOCH, new, new, read_at + 1800, DL) == 0


def test_summarize_fresh_old_streak_and_computor_rows(tmp_path, monkeypatch):
    st = Store(str(tmp_path / "t.db"))
    first = 41000
    n_h = 30
    btc, closes = [], {}
    for k in range(n_h):
        h = first + k
        up = k % 2
        btc.append({"hour": h, "epoch": EPOCH, "up": up, "filled": 0})
        closes[h] = 1_000_000 + k * 3200
        rows = {
            pk(1): (up, closes[h] - 100),                 # always right, fresh solution every hour
            pk(2): (1 - up, 900_000),                    # always wrong, one old solution
        }
        st.put_tracker_hour(EPOCH, h, closes[h], rows, 0)
    st.put_ant_solutions(EPOCH, [
        {"tick": 900_000, "tx_index": 0, "pubkey": pk(2), "nonce": "00", "parent_tick": 0, "parent_index": 0,
         "anchor_tick": 0, "score": 5000},
        {"tick": closes[first + n_h - 1] - 100, "tx_index": 0, "pubkey": pk(1), "nonce": "00", "parent_tick": 0,
         "parent_index": 0, "anchor_tick": 0, "score": 3000},
        {"tick": closes[first] - 100, "tx_index": 1, "pubkey": pk(1), "nonce": "00", "parent_tick": 0,
         "parent_index": 0, "anchor_tick": 0, "score": 3500},
    ])
    ids = [{"pubkey": pk(1), "identity": antask.identity_from_pubkey(pk(1)), "computor": 1},
           {"pubkey": pk(2), "identity": antask.identity_from_pubkey(pk(2)), "computor": 1},
           {"pubkey": pk(3), "identity": antask.identity_from_pubkey(pk(3)), "computor": 0}]
    monkeypatch.setattr(tracker.antnode, "PREDICTION_CANDIDATE_THRESHOLD_EPOCH", EPOCH)      # as in epoch 245
    s = tracker.summarize(st, EPOCH, btc, ids, DL, now=antask.hour_at(first + n_h))
    assert s["judged"] == n_h and s["missing"] == 0
    # the first hour has no earlier close, so its answers have no known age
    assert s["fresh"]["fresh"] == {"right": n_h - 1, "answers": n_h - 1, "rate": 1.0}
    # pk(2)'s solution is older than every stored close: counted only once it is 24 closes old
    assert s["fresh"]["old"] == {"right": 0, "answers": n_h - 24, "rate": 0.0} and s["fresh"]["mid"]["answers"] == 0
    w4 = next(x for x in s["streak"] if x["window_h"] == 4)
    assert w4["rate"] == 1.0 and w4["hours"] > 0                 # the best of the last 4 hours is pk(1)
    rows = {r["identity"]: r for r in s["computors"]}
    assert len(rows) == 2                                         # candidates get no row
    r1, r2 = rows[ids[0]["identity"]], rows[ids[1]["identity"]]
    assert r1["rates"]["24"] == [24, 24] and r2["rates"]["24"] == [0, 24]
    assert r1["net_error"] == 3000 and r1["best"] == 3000 and r1["best_24h_ago"] == 3500 and r1["flags"] == []
    assert r2["net_error"] == 5000 and set(r2["flags"]) == {"weak_net", "no_new_24h"}
    assert s["flag_counts"]["weak_net"] == 1 and s["flagged"] == 1
    # From epoch 246 candidates have no threshold of their own (v1.319.0): no such note.
    monkeypatch.setattr(tracker.antnode, "PREDICTION_CANDIDATE_THRESHOLD_EPOCH", EPOCH - 1)
    s = tracker.summarize(st, EPOCH, btc, ids, DL, now=antask.hour_at(first + n_h))
    assert s["candidate_threshold"] is None and s["flag_counts"]["weak_net"] == 0
    assert s["computors"][0]["identity"] == ids[1]["identity"]   # flagged first


def test_summarize_without_hours(tmp_path):
    st = Store(str(tmp_path / "t.db"))
    s = tracker.summarize(st, EPOCH, [], [], DL, now=0)
    assert s["judged"] == 0 and s["fresh"] is None and s["computors"] == []


def test_store_keeps_two_epochs_and_archives_the_older(tmp_path):
    st = Store(str(tmp_path / "t.db"))
    for e in (241, 242, 243):
        st.put_tracker_hour(e, 1, 1, {pk(1): (1, 1)}, 0)
    assert st.tracker_close_ticks(241)          # storing an hour never deletes one
    st.archive_colony(243)
    assert list(st._pool(241).answers()[1]) == [1]
    assert st.tracker_close_ticks(241) == {} and st.tracker_close_ticks(242) and st.tracker_close_ticks(243)


def test_summarize_leaves_standstill_hours_out(tmp_path):
    st = Store(str(tmp_path / "t.db"))
    first, btc = 41000, []
    for k in range(6):
        t = 1_000_000 + k * 3200
        btc.append({"hour": first + k, "epoch": EPOCH, "up": 1, "filled": 0, "append_tick": t + 200})
        st.put_tracker_hour(EPOCH, first + k, t, {pk(1): (0 if k == 4 else 1, t - 100)}, 0)
    btc[4]["append_tick"] = btc[3]["append_tick"] + 10           # the hour pk(1) had wrong
    ids = [{"pubkey": pk(1), "identity": antask.identity_from_pubkey(pk(1)), "computor": 1}]
    s = tracker.summarize(st, EPOCH, btc, ids, DL, now=antask.hour_at(first + 6))
    assert s["standstill"] == 1 and s["judged"] == 5 and s["missing"] == 0
    assert s["computors"][0]["rates"]["24"] == [5, 5]
