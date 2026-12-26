"""The colony's solutions in files of their own (qdr/antpool.py, v0.25.2)."""
import random
import sqlite3
import time

from qdr.antpool import pool_epochs, pool_path
from qdr.store import Store

OLD_TABLES = """
CREATE TABLE ant_solutions (tick INTEGER NOT NULL, tx_index INTEGER NOT NULL, epoch INTEGER NOT NULL,
    pubkey TEXT NOT NULL, nonce TEXT NOT NULL, parent_tick INTEGER NOT NULL, parent_index INTEGER NOT NULL,
    anchor_tick INTEGER NOT NULL, score INTEGER NOT NULL, PRIMARY KEY (tick, tx_index));
CREATE INDEX ix_ant_solutions_score ON ant_solutions(epoch, score);
CREATE TABLE colony_scan (epoch INTEGER PRIMARY KEY, last_tick INTEGER NOT NULL);
"""


def solutions(n, seed=1, identities=12, first=90_000_000):
    rnd = random.Random(seed)
    out = []
    for k in range(n):
        out.append({"tick": first + k // 3 * 7, "tx_index": k % 3, "pubkey": f"{rnd.randrange(identities):02x}" * 32,
                    "nonce": rnd.randbytes(20).hex() + "00" * 12, "parent_tick": 0, "parent_index": 4294967295,
                    "anchor_tick": first, "score": rnd.randrange(3400, 3500)})
    return out


def expected_stats(rows, pk, since):
    mine = [r for r in rows if r["pubkey"] == pk]
    before = [r["score"] for r in mine if since is None or r["tick"] <= since]
    return {"best": min(r["score"] for r in mine), "best_before": min(before) if before else None,
            "since": sum(1 for r in mine if since is not None and r["tick"] > since)}


def check(store, epoch, rows):
    pks = sorted({r["pubkey"] for r in rows})
    ticks = [r["tick"] for r in rows]
    for since in (None, ticks[0] - 1, ticks[0], ticks[len(ticks) // 2], ticks[-1], ticks[-1] + 5000):
        got = store.ant_solution_stats(epoch, pks + ["ff" * 32], since)
        assert got == {pk: expected_stats(rows, pk, since) for pk in pks}
    tips = {pk: min((r for r in rows if r["pubkey"] == pk), key=lambda r: (r["score"], -r["tick"], -r["tx_index"]))
            for pk in pks}
    want = sorted(tips.values(), key=lambda r: (r["score"], -r["tick"], -r["tx_index"]))
    assert store.best_ant_solutions_per_identity(epoch, 5) == [dict(r, epoch=epoch) for r in want[:5]]
    assert store.ant_solution_pubkeys(epoch) == sorted(pks, key=lambda pk: (tips[pk]["score"], pk))
    assert store.ant_solution_count(epoch) == len(rows)
    for r in rows[::50]:
        assert store.ant_solution(r["tick"], r["tx_index"]) == dict(r, epoch=epoch)
        assert store.ant_solution_score(epoch, r["pubkey"], r["tick"]) == min(
            x["score"] for x in rows if x["tick"] == r["tick"] and x["pubkey"] == r["pubkey"])


def test_the_sums_equal_a_count_over_every_solution(tmp_path):
    s = Store(tmp_path / "q.db", allow_fallback=False)
    rows = solutions(3000)
    for i in range(0, 3000, 700):
        s.put_ant_solutions(245, rows[i:i + 700])
    assert s.put_ant_solutions(245, rows[100:900]) == 0         # read again: nothing counted twice
    check(s, 245, rows)
    s.close()
    check(Store(tmp_path / "q.db", allow_fallback=False), 245, rows)


def old_store(tmp_path, rows, extra=()):
    path = tmp_path / "q.db"
    Store(path, allow_fallback=False).close()
    c = sqlite3.connect(path)
    c.executescript(OLD_TABLES)
    for ep, part in ((244, extra), (245, rows)):
        c.executemany("INSERT INTO ant_solutions VALUES (:tick,:tx_index,:epoch,:pubkey,:nonce,:parent_tick,"
                      ":parent_index,:anchor_tick,:score)", [dict(r, epoch=ep) for r in part])
    c.execute("INSERT INTO colony_scan VALUES (245, 95000000)")
    c.commit()
    c.close()
    return path


def test_the_old_table_moves_once_and_opening_a_store_does_not_start_it(tmp_path):
    rows, earlier = solutions(2000), solutions(60, seed=2, first=80_000_000)
    path = old_store(tmp_path, rows, extra=earlier)
    s = Store(path, allow_fallback=False)
    assert pool_epochs(path) == []                              # the API only opens
    s.move_ant_solutions(batch=333)
    check(s, 245, rows)
    check(s, 244, earlier)
    assert s.colony_scan_tick(245) == 95_000_000
    assert pool_epochs(path) == [244, 245]
    assert not s._conn.execute("SELECT 1 FROM sqlite_master WHERE name IN ('ant_solutions','colony_scan')").fetchall()


def test_a_move_cut_short_goes_on_where_it_stopped(tmp_path, monkeypatch):
    rows = solutions(2000)
    path = old_store(tmp_path, rows)
    from qdr import antpool
    real, calls = antpool.AntPool.put, []

    def put(self, *a, **k):
        calls.append(1)
        if len(calls) == 4:
            raise RuntimeError("killed")
        return real(self, *a, **k)
    monkeypatch.setattr(antpool.AntPool, "put", put)
    s = Store(path, allow_fallback=False)
    try:
        s.move_ant_solutions(batch=300)
    except RuntimeError:
        pass
    s.close()
    monkeypatch.setattr(antpool.AntPool, "put", real)
    check(Store(path, allow_fallback=False), 245, rows)


def test_an_epoch_that_is_over_is_archived_not_lost(tmp_path):
    """Kept for good: the best and the answering networks with their whole
    lineage, the sums over all solutions, and every hour's answers."""
    a, b = "0a" * 32, "0b" * 32
    s = Store(tmp_path / "q.db", allow_fallback=False)

    def sol(tick, pk, score, parent=(0, 4294967295)):
        return {"tick": tick, "tx_index": 1, "pubkey": pk, "nonce": "01" * 32, "parent_tick": parent[0],
                "parent_index": parent[1], "anchor_tick": 1, "score": score}
    rows = [sol(100, a, 4300), sol(200, a, 4200, (100, 1)), sol(300, a, 4100, (200, 1)),     # a's best line
            sol(210, a, 4250, (100, 1)),                                                     # answered hour 7
            sol(220, a, 4260, (100, 1)),                                                     # neither
            sol(150, b, 4000), sol(160, b, 4500, (150, 1))]
    s.put_ant_solutions(244, rows)
    s.put_tracker_hour(244, 7, 400, {a: (1, 210), b: (0, 150)}, 0)
    s.put_tracker_hour(244, 8, 500, {a: (2, 300)}, 0)
    s.put_ant_solutions(245, solutions(30))
    s.put_tracker_nets(244, [(a, 210, 1, 1000, 0)])
    before, stats = s.tracker_hours(244), s.ant_solution_stats(244, [a, b], None)
    assert s.archive_colony(245) == 1
    assert s.archive_colony(245) == 0                                   # once
    assert [r["tick"] for r in rows if s.ant_solution(r["tick"], 1)] == [100, 200, 300, 210, 150]
    assert s.ant_solution(210, 1) == dict(rows[3], epoch=244)
    assert s.ant_solution_count(244) == 7 and s.ant_solution_stats(244, [a, b], None) == stats
    ids, hours = s._pool(244).answers()
    assert hours == before and ids == [a, b]
    assert s._pool(244)._rows("SELECT hex(pubkey), sol_tick, seen_at FROM answer_net") == [(a.upper(), 210, 1000)]
    assert s.ant_solution_count(245) == 30
    # The database's own copy of the answers goes an epoch later, the archive stays.
    assert s.tracker_hours(244)
    s.archive_colony(246)
    assert not s.tracker_hours(244) and s._pool(244).answers()[1] == before


def test_answers_without_solutions_are_archived_too(tmp_path):
    s = Store(tmp_path / "q.db", allow_fallback=False)
    s.put_tracker_hour(244, 7, 400, {"0a" * 32: (1, 210)}, 0)
    assert s.archive_colony(245) == 1
    assert s._pool(244).answers()[1][7][1] == bytes([1])


def test_the_old_table_stays_if_a_solution_did_not_arrive(tmp_path, monkeypatch):
    path = old_store(tmp_path, solutions(100))
    s = Store(path, allow_fallback=False)
    from qdr import antpool
    monkeypatch.setattr(antpool.AntPool, "count", lambda self: 99)
    s.move_ant_solutions()
    assert s._conn.execute("SELECT COUNT(*) FROM ant_solutions").fetchone()[0] == 100


def test_unused_space_goes_back_to_the_disk(tmp_path, monkeypatch):
    s = Store(tmp_path / "q.db", allow_fallback=False)
    with s._tx() as c:
        c.execute("CREATE TABLE junk (x)")
        c.executemany("INSERT INTO junk VALUES (?)", [("y" * 4000,)] * 500)
    s._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    big = s.path.stat().st_size
    assert s.compact(min_free_bytes=1) is False                 # nothing unused yet
    with s._tx() as c:
        c.execute("DROP TABLE junk")
    from collections import namedtuple
    from qdr import store as store_mod
    real = store_mod.shutil.disk_usage
    monkeypatch.setattr(store_mod.shutil, "disk_usage", lambda p: namedtuple("U", "free")(2 ** 20))
    assert s.compact(min_free_bytes=1) is False                 # it would fill the disk
    monkeypatch.setattr(store_mod.shutil, "disk_usage", real)
    assert s.compact(min_free_bytes=1) is True
    assert s.path.stat().st_size < big / 2
    assert "q.db" in s.stats()["db_mb"] and s.stats()["db_mb"]["disk_free"] > 0


def test_asking_for_a_solutions_error_does_not_walk_the_epoch(tmp_path):
    """v0.25.1 read the whole epoch for each computor, holding the store's lock."""
    s = Store(tmp_path / "q.db", allow_fallback=False)
    s.put_ant_solutions(245, solutions(60_000, identities=200))
    r = solutions(60_000, identities=200)[30_000]
    steps = []
    pool = s._pool(245)
    pool._conn.set_progress_handler(lambda: steps.append(1) and 0, 100)
    for _ in range(20):
        s.ant_solution_score(245, r["pubkey"], r["tick"])
    assert len(steps) < 50
