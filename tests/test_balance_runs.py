"""Balance readings kept as runs of equal values (qdr/store.py, v0.25.3)."""
import random
import sqlite3

from qdr import revenue
from qdr.store import Store

OLD = """
CREATE TABLE balance_snapshots (identity TEXT NOT NULL, tick INTEGER NOT NULL, epoch INTEGER,
    balance INTEGER NOT NULL DEFAULT 0, incoming_amount INTEGER NOT NULL DEFAULT 0,
    outgoing_amount INTEGER NOT NULL DEFAULT 0, incoming_count INTEGER NOT NULL DEFAULT 0,
    taken_at INTEGER NOT NULL, PRIMARY KEY (identity, tick));
"""
KEYS = ("identity", "epoch", "balance", "incoming_amount", "outgoing_amount", "incoming_count")


def readings(n=400, seed=3, identities=5):
    """(identity, tick, epoch, balance, in, out, count, taken_at), in the order they were taken."""
    rnd, state, out = random.Random(seed), {}, []
    for k in range(n):
        for i in range(identities):
            s = state.setdefault(i, [1000, 1000, 0, 1])
            if rnd.random() < 0.05:
                got = rnd.randrange(1, 50)
                s[0] += got; s[1] += got; s[3] += 1
            out.append((f"ID{i}", 1000 + k * 50 + rnd.randrange(40), 244 + k * 50 // 10_000, *s, 5000 + k * 300))
    return out


def old_db(path, rows):
    Store(path, allow_fallback=False).close()
    c = sqlite3.connect(path)
    c.executescript(OLD)
    c.executemany("INSERT INTO balance_snapshots VALUES (?,?,?,?,?,?,?,?)", rows)
    c.commit()
    c.close()


def values(r):
    return None if r is None else tuple(r[k] for k in KEYS)


def same_answers(a, b, rows):
    for i in sorted({r[0] for r in rows}):
        for t in range(900, max(r[1] for r in rows) + 200, 37):
            assert values(a.latest_snapshot_before(i, t)) == values(b.latest_snapshot_before(i, t))
            assert values(a.first_snapshot_after(i, t)) == values(b.first_snapshot_after(i, t))


def test_runs_give_the_answers_of_the_single_readings(tmp_path):
    rows = readings()
    for n in ("old.db", "new.db"):
        old_db(tmp_path / n, rows)
    old, new = (Store(tmp_path / n, allow_fallback=False) for n in ("old.db", "new.db"))
    new.condense_balances(batch=300)
    assert old._old_balances() and not new._old_balances()
    same_answers(old, new, rows)
    assert new.stats()["balance_snapshots"] == len(rows) and new.stats()["balance_runs"] < len(rows) / 5
    ids = sorted({r[0] for r in rows})
    for a, b in ((1000, 9000), (4000, 15_000), (12_000, 21_000)):
        x, y = (revenue.revenue_from_balance_deltas(s, 244, ids, a, b) for s in (old, new))
        assert (x.revenue, x.complete, x.warnings) == (y.revenue, y.complete, y.warnings)
    # Read one by one from now on, the same runs come out.
    live = Store(tmp_path / "live.db", allow_fallback=False)
    for r in rows:
        live.put_balance_snapshots(r[2], [{"identity": r[0], "tick": r[1], "balance": r[3], "incoming_amount": r[4],
                                           "outgoing_amount": r[5], "incoming_count": r[6]}])
    q = ("SELECT identity, first_tick, last_tick, epoch, balance, n FROM balance_runs "
         "JOIN balance_identity ON id=who ORDER BY 1, 2")
    assert [tuple(r) for r in live._conn.execute(q)] == [tuple(r) for r in new._conn.execute(q)]


def test_readings_out_of_order_and_contradicting_ones_are_kept(tmp_path):
    rows = [("A", 100, 244, 5, 5, 0, 1, 1), ("A", 300, 244, 5, 5, 0, 1, 2), ("A", 200, 244, 5, 5, 0, 1, 3),
            ("A", 250, 244, 4, 4, 0, 1, 4), ("A", 50, 244, 3, 3, 0, 1, 5), ("A", 60, 244, 5, 5, 0, 1, 6)]
    old_db(tmp_path / "q.db", rows)
    s = Store(tmp_path / "q.db", allow_fallback=False)
    s.condense_balances()
    assert not s._old_balances() and s.stats()["balance_snapshots"] == 6
    for r in rows:
        got = s.latest_snapshot_before("A", r[1])
        assert (got["tick"], got["balance"]) == (r[1], r[3])


def test_a_cut_short_attempt_starts_over_and_nothing_is_lost(tmp_path, monkeypatch):
    rows = readings()
    old_db(tmp_path / "q.db", rows)
    s = Store(tmp_path / "q.db", allow_fallback=False)
    real, calls = Store._balance_id, []

    def fail(c, identity):
        calls.append(1)
        if len(calls) == 4:
            raise RuntimeError("killed")
        return real(c, identity)
    monkeypatch.setattr(Store, "_balance_id", staticmethod(fail))
    try:
        s.condense_balances(batch=300)
    except RuntimeError:
        pass
    assert s._old_balances() and s.latest_snapshot_before("ID1", 5000)      # answers from the old table
    s.close()
    monkeypatch.setattr(Store, "_balance_id", staticmethod(real))
    s = Store(tmp_path / "q.db", allow_fallback=False)
    s.condense_balances(batch=300)
    assert not s._old_balances() and s.stats()["balance_snapshots"] == len(rows)
