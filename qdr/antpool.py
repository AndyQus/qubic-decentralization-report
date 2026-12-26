"""The ant colony's solutions of one epoch, in a file of their own.

An epoch brings millions of solutions (5.35 million in the first three days of
epoch 245). In the report's database they made up nearly all of its size, and
every question about them read up to a million rows, which kept the disk and
everything else waiting (2026-12-26). Hence:

  * one file per epoch (``<store>-ants-e245.db``). An epoch that is over is
    condensed into an archive (``AntPool.archive``), never deleted -- no node
    serves it again. The archive keeps, for good: every identity's best network
    and every network that answered an hour, each with its whole lineage, so
    they can still be rebuilt; the sums over all solutions; and every
    identity's answer of every hour. Only solutions no such network descends
    from are dropped;
  * compact rows: identities as small numbers, nonces as bytes, no index beyond
    the primary key;
  * sums kept while storing: per identity its best solution, and per
    ``BUCKET`` ticks its best error and number of solutions. The questions the
    worker asks are answered from these.
"""
from __future__ import annotations

import sqlite3
import threading
import zlib
from pathlib import Path
from typing import Iterable, Optional

BUCKET = 1000           # ticks per row of `bucket` (about 17 minutes)
NONCE_BYTES = 32

SCHEMA = """
CREATE TABLE IF NOT EXISTS identity (
    id          INTEGER PRIMARY KEY,
    pubkey      BLOB NOT NULL UNIQUE,
    best        INTEGER,            -- lowest error; the newest solution that has it:
    best_tick   INTEGER,
    best_index  INTEGER
);
CREATE TABLE IF NOT EXISTS solution (
    tick          INTEGER NOT NULL,
    tx_index      INTEGER NOT NULL,
    identity      INTEGER NOT NULL,
    nonce         BLOB NOT NULL,    -- without its trailing zero bytes
    parent_tick   INTEGER NOT NULL, -- (0, 4294967295) = the identity's root
    parent_index  INTEGER NOT NULL,
    anchor_tick   INTEGER NOT NULL,
    score         INTEGER NOT NULL, -- error the node recomputed
    PRIMARY KEY (tick, tx_index)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS bucket (
    identity  INTEGER NOT NULL,
    bucket    INTEGER NOT NULL,     -- tick // BUCKET
    best      INTEGER NOT NULL,
    n         INTEGER NOT NULL,
    PRIMARY KEY (identity, bucket)
) WITHOUT ROWID;
-- Filled by archive(): every identity's answer per hour, zlib-compressed copies
-- of the store's tracker_hours blobs (one byte / one uint32 per identity, in the
-- order of answer_identity.idx).
CREATE TABLE IF NOT EXISTS answer_identity (
    idx     INTEGER PRIMARY KEY,
    pubkey  BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS answer_hour (
    hour        INTEGER PRIMARY KEY,
    close_tick  INTEGER NOT NULL,
    answers     BLOB NOT NULL,
    ticks       BLOB NOT NULL
);
-- ... and which network each qualified identity held, as first seen (tracker_nets).
CREATE TABLE IF NOT EXISTS answer_net (
    pubkey     BLOB NOT NULL,
    sol_tick   INTEGER NOT NULL,
    sol_index  INTEGER NOT NULL,
    seen_at    INTEGER NOT NULL,
    same       INTEGER NOT NULL,
    PRIMARY KEY (pubkey, sol_tick, sol_index)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS meta (
    key    TEXT PRIMARY KEY,
    value  INTEGER NOT NULL
) WITHOUT ROWID;
"""


def pool_path(store_path: Path, epoch: int) -> Path:
    return store_path.with_name(f"{store_path.stem}-ants-e{int(epoch)}.db")


def pool_epochs(store_path: Path) -> list[int]:
    """Epochs that have a file next to the store, oldest first."""
    head = f"{store_path.stem}-ants-e"
    found = (p.stem[len(head):] for p in store_path.parent.glob(f"{head}*.db"))
    return sorted(int(e) for e in found if e.isdigit())


class AntPool:
    """One epoch's solutions. Its own connection and lock: a long scan here
    keeps nobody waiting who works with the report's database."""

    def __init__(self, path: Path, epoch: int) -> None:
        self.path, self.epoch = Path(path), int(epoch)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False, timeout=60)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA cache_size=-8000")
        self._conn.executescript(SCHEMA)
        self._ids = {bytes(pk).hex(): int(i) for i, pk in self._conn.execute("SELECT id, pubkey FROM identity")}

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _rows(self, sql: str, args: tuple = ()) -> list[tuple]:
        with self._lock:
            return self._conn.execute(sql, args).fetchall()

    def meta(self, key: str) -> Optional[int]:
        r = self._rows("SELECT value FROM meta WHERE key=?", (key,))
        return int(r[0][0]) if r else None

    # -- writing -----------------------------------------------------------

    def put(self, rows: Iterable[dict], **meta: int) -> int:
        """Store solutions (known ones are left alone), the sums, and `meta`
        values such as how far the scan has read, all in one transaction.
        Returns how many were new."""
        with self._lock:
            c = self._conn
            try:
                best: dict[int, tuple] = {}
                buckets: dict[tuple, list] = {}
                n = 0
                for r in rows:
                    tick, idx, score = int(r["tick"]), int(r["tx_index"]), int(r["score"])
                    who = self._ids.get(r["pubkey"])
                    if who is None:
                        who = int(c.execute("INSERT INTO identity (pubkey) VALUES (?)",
                                            (bytes.fromhex(r["pubkey"]),)).lastrowid)
                        self._ids[r["pubkey"]] = who
                    if c.execute("INSERT OR IGNORE INTO solution VALUES (?,?,?,?,?,?,?,?)",
                                 (tick, idx, who, bytes.fromhex(r["nonce"]).rstrip(b"\0"), int(r["parent_tick"]),
                                  int(r["parent_index"]), int(r["anchor_tick"]), score)).rowcount != 1:
                        continue
                    n += 1
                    v = (-score, tick, idx)                 # lowest error, then the newest
                    if who not in best or v > best[who]:
                        best[who] = v
                    b = buckets.setdefault((who, tick // BUCKET), [score, 0])
                    b[0] = min(b[0], score)
                    b[1] += 1
                c.executemany("UPDATE identity SET best=?2, best_tick=?3, best_index=?4 WHERE id=?1 AND "
                              "(best IS NULL OR (-?2, ?3, ?4) > (-best, best_tick, best_index))",
                              [(who, -v[0], v[1], v[2]) for who, v in best.items()])
                c.executemany("INSERT INTO bucket VALUES (?,?,?,?) ON CONFLICT(identity,bucket) "
                              "DO UPDATE SET best=MIN(best, excluded.best), n=n+excluded.n",
                              [(*k, b[0], b[1]) for k, b in sorted(buckets.items())])
                c.executemany("INSERT OR REPLACE INTO meta VALUES (?,?)", [(k, int(v)) for k, v in meta.items()])
                c.commit()
                return n
            except Exception:
                c.rollback()
                # Numbers given out in the rolled-back transaction are void.
                self._ids = {bytes(pk).hex(): int(i) for i, pk in c.execute("SELECT id, pubkey FROM identity")}
                raise

    def archive(self, answer_ids: list[str], hours: dict, nets: Iterable[tuple] = ()) -> tuple[int, int]:
        """Condense an epoch that is over (see the module's head). `hours` is
        {hour: (close_tick, answers, ticks)} with one entry per identity in
        `answer_ids`; `nets` are (pubkey, tick, index, seen_at, same). All or nothing; returns (solutions kept, solutions seen)."""
        with self._lock:
            c = self._conn
            seen = self.count()
            tips = set(c.execute("SELECT best_tick, best_index FROM identity WHERE best IS NOT NULL").fetchall())
            answered = {(int(t), answer_ids[i]) for _, _, ticks in hours.values() for i, t in enumerate(ticks) if t}
            for tick, pk in answered:
                tips.update((tick, r[0]) for r in c.execute(
                    "SELECT tx_index FROM solution WHERE tick=? AND identity=?", (tick, self._ids.get(pk, -1))))
            keep: set[tuple] = set()
            for ref in tips:
                while ref not in keep:
                    r = c.execute("SELECT parent_tick, parent_index FROM solution WHERE tick=? AND tx_index=?",
                                  ref).fetchone()
                    if r is None:           # the root, or an ancestor never read
                        break
                    keep.add(ref)
                    ref = (r[0], r[1])
            try:
                c.execute("BEGIN")
                sql = c.execute("SELECT sql FROM sqlite_master WHERE name='solution'").fetchone()[0]
                c.execute(sql.replace("solution", "kept", 1))
                c.executemany("INSERT INTO kept SELECT * FROM solution WHERE tick=? AND tx_index=?", sorted(keep))
                if c.execute("SELECT COUNT(*) FROM kept").fetchone()[0] != len(keep):
                    raise RuntimeError("archive incomplete")
                c.execute("DROP TABLE solution")
                c.execute("ALTER TABLE kept RENAME TO solution")
                c.executemany("INSERT OR REPLACE INTO answer_identity VALUES (?,?)",
                              [(i, bytes.fromhex(pk)) for i, pk in enumerate(answer_ids)])
                c.executemany("INSERT OR REPLACE INTO answer_hour VALUES (?,?,?,?)",
                              [(int(h), int(v[0]), zlib.compress(bytes(v[1]), 9), zlib.compress(v[2].tobytes(), 9))
                               for h, v in sorted(hours.items())])
                c.executemany("INSERT OR REPLACE INTO answer_net VALUES (?,?,?,?,?)",
                              [(bytes.fromhex(n[0]), *map(int, n[1:])) for n in nets])
                c.execute("INSERT OR REPLACE INTO meta VALUES ('archived', 1)")
                c.commit()
            except Exception:
                c.rollback()
                raise
            c.execute("VACUUM")
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            return len(keep), seen

    # -- reading -----------------------------------------------------------

    def answers(self) -> tuple[list[str], dict]:
        """The archived answers: (identities, {hour: (close_tick, answers, ticks)})."""
        from array import array
        ids = [bytes(r[0]).hex() for r in self._rows("SELECT pubkey FROM answer_identity ORDER BY idx")]
        out = {}
        for h, close, ans, ticks in self._rows("SELECT * FROM answer_hour"):
            t = array("I")
            t.frombytes(zlib.decompress(ticks))
            out[int(h)] = (int(close), zlib.decompress(ans), t)
        return ids, out

    def get(self, tick: int, tx_index: int) -> Optional[dict]:
        r = self._rows("SELECT i.pubkey, s.nonce, s.parent_tick, s.parent_index, s.anchor_tick, s.score "
                       "FROM solution s JOIN identity i ON i.id=s.identity WHERE s.tick=? AND s.tx_index=?",
                       (int(tick), int(tx_index)))
        if not r:
            return None
        pk, nonce, pt, pi, anchor, score = r[0]
        return {"tick": int(tick), "tx_index": int(tx_index), "epoch": self.epoch, "pubkey": bytes(pk).hex(),
                "nonce": bytes(nonce).ljust(NONCE_BYTES, b"\0").hex(), "parent_tick": pt, "parent_index": pi,
                "anchor_tick": anchor, "score": score}

    def count(self) -> int:
        return int(self._rows("SELECT COALESCE(SUM(n), 0) FROM bucket")[0][0])

    def pubkeys(self, limit: int) -> list[str]:
        return [bytes(r[0]).hex() for r in
                self._rows("SELECT pubkey FROM identity WHERE best IS NOT NULL ORDER BY best, pubkey LIMIT ?",
                           (int(limit),))]

    def best_per_identity(self, limit: int) -> list[dict]:
        tips = self._rows("SELECT best_tick, best_index FROM identity WHERE best IS NOT NULL "
                          "ORDER BY best, best_tick DESC, best_index DESC LIMIT ?", (int(limit),))
        return [self.get(*t) for t in tips]

    def stats(self, pubkeys: list[str], since_tick: Optional[int]) -> dict:
        """Per identity: best error, best error up to `since_tick`, solutions
        after it. Only the bucket `since_tick` falls into is read one by one."""
        st = None if since_tick is None else int(since_tick)
        cut = None if st is None else st // BUCKET
        split: dict[int, list] = {}         # in that bucket: best up to st, solutions after it
        if st is not None:
            for who, tick, score in self._rows("SELECT identity, tick, score FROM solution WHERE tick>=? AND tick<?",
                                               (cut * BUCKET, (cut + 1) * BUCKET)):
                v = split.setdefault(who, [None, 0])
                if tick > st:
                    v[1] += 1
                elif v[0] is None or score < v[0]:
                    v[0] = score
        out = {}
        for pk in pubkeys:
            who = self._ids.get(pk)
            rows = self._rows("SELECT bucket, best, n FROM bucket WHERE identity=?", (who,)) if who else []
            if not rows:
                continue
            before = [r[1] for r in rows if cut is None or r[0] < cut]
            at, after = split.get(who, (None, 0))
            if at is not None:
                before.append(at)
            out[pk] = {"best": min(r[1] for r in rows), "best_before": min(before) if before else None,
                       "since": after + sum(r[2] for r in rows if cut is not None and r[0] > cut)}
        return out

    def score_at(self, pubkey: str, tick: int) -> Optional[int]:
        r = self._rows("SELECT MIN(score) FROM solution WHERE tick=? AND identity=?",
                       (int(tick), self._ids.get(pubkey, -1)))
        return r[0][0]
