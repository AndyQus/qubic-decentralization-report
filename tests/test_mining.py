"""The mining view reads other people's nodes, so it has to behave under failure.

Two things are pinned here, each of which was a real risk while building it:

  * a node that does not answer must produce an honest empty state, never a page of
    numbers from the last time one did (the project's no-invented-data rule);
  * the response must be cached, because every extra fetch is a request against a
    stranger's node -- one query per TTL however many browsers are watching.

What the task block claims (`hash_verified`) is pinned in test_antask.py, where
the task is resolved.

No test here touches the network.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import threading

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from qdr import antnode  # noqa: E402


def _live_bundle(solutions: int = 5000) -> dict:
    """A bundle shaped exactly like antnode.collect() returns on a good fetch."""
    return {
        "status": "live",
        "fetched_at": 1788958516,
        "node": {"ip": "203.0.113.7", "latency_ms": 42, "version": 304,
                 "peers_total": 10, "peers_responding": 8},
        "colony": {"solution_count": solutions, "threshold": 4350,
                   "free_ann_slots": 8382831, "max_children_per_parent": 0},
        "task": {"source_ref": "main", "scoring": "rolling-frame", "input_trits": 18,
                 "inputs_used": False, "rows": 8929, "sequence_length": 8928,
                 "window_width": 8760, "shift_cap": 168, "score_max": 8760,
                 "advance_gate": 2920, "data_hash": "e835130d" * 8,
                 "hash_verified": True, "target_zeros": 4426, "target_ones": 4502,
                 "target_unknown": 0, "tail_rows": 168, "tail_unknown": 0},
        "epoch": {"epoch": 230, "tick": 79304436, "initial_tick": 79300000,
                  "ticks_into_epoch": 4436},
    }


@pytest.fixture()
def client(tmp_path, monkeypatch):
    import api.server as server
    from qdr.store import Store

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setattr(server, "_store", Store(str(tmp_path / "qdr.db")))
    # Each test starts with a cold cache, or it would inherit the previous test's.
    monkeypatch.setattr(server, "_mining_cache",
                        {"at": 0.0, "data": None, "prev_count": None, "prev_at": 0.0})
    # The expected-epoch-length lookup is an RPC call; keep it off the network.
    monkeypatch.setattr(server, "get_client", lambda: None)
    return TestClient(server.app)


def test_unreachable_nodes_yield_an_empty_state_not_stale_numbers(client, monkeypatch):
    """No node answering is a normal state, and it must not read as measured data."""
    monkeypatch.setattr(antnode, "collect", lambda *a, **k: {
        "status": "unavailable",
        "reason": "no Qubic node answered REQUEST_ANT_EPOCH_CONTEXT",
        "fetched_at": 1788958516,
        "node": {"peers_total": 10, "peers_responding": 0},
    })
    body = client.get("/v1/mining").json()

    assert body["status"] == "unavailable"
    assert body["reason"]
    # The page keys its rendering off these; inventing them would render a fake page.
    assert "colony" not in body
    assert "revenue" not in body


def test_a_raising_collect_does_not_500_the_page(client, monkeypatch):
    """A socket blowing up mid-read is a 503 with a reason, not a stack trace."""
    def boom(*a, **k):
        raise OSError("connection reset by peer")

    monkeypatch.setattr(antnode, "collect", boom)
    resp = client.get("/v1/mining")

    assert resp.status_code == 503
    assert "unavailable" in resp.json()["detail"]


def test_repeat_requests_are_served_from_cache(client, monkeypatch):
    """Many viewers must not mean many queries against a stranger's node."""
    calls = {"n": 0}

    def counting(*a, **k):
        calls["n"] += 1
        return _live_bundle()

    monkeypatch.setattr(antnode, "collect", counting)

    first = client.get("/v1/mining").json()
    for _ in range(5):
        client.get("/v1/mining")

    assert calls["n"] == 1, "cache did not hold; every viewer would hit a real node"
    assert first["next_refresh_in"] > 0, "a live view needs to know when data renews"


# --- a slow node must not hold up the page -------------------------------------
# Measured on 2026-12-30: /v1/btc took up to 98 s, because the request itself waited
# for nodes that did not answer.

@pytest.fixture()
def slow_node(client, monkeypatch):
    """A cached state that has expired, and a node read that hangs until released."""
    import api.server as server

    monkeypatch.setattr(server, "MINING_WAIT_S", 0.05)
    monkeypatch.setattr(server, "MINING_FIRST_WAIT_S", 0.05)
    monkeypatch.setattr(antnode, "collect", lambda *a, **k: _live_bundle(5000))
    client.get("/v1/mining")
    server._mining_cache["at"] -= server.MINING_TTL_S + 1

    release, calls = threading.Event(), []

    def slow(*a, **k):
        calls.append(1)
        release.wait(10)
        return _live_bundle(5100)

    monkeypatch.setattr(antnode, "collect", slow)
    yield release, calls
    # No read may outlive its test: it would write into the next one's store.
    release.set()
    for t in threading.enumerate():
        if t.name == "mining-read":
            t.join(5)


def _finish(server):
    job = server._mining_cache.get("job")
    if job:
        assert job["done"].wait(5)


def test_a_slow_node_does_not_hold_up_the_page(client, slow_node):
    import api.server as server
    release, calls = slow_node

    for _ in range(4):
        body = client.get("/v1/mining").json()
        assert body["colony"]["solution_count"] == 5000, "the last state, at once"
        assert "stale" not in body, "half a minute old is a normal age, not a fault"
        assert 0 < body["next_refresh_in"] <= 10
    assert calls == [1], "one read at a time, however many viewers wait for it"

    release.set()
    _finish(server)
    body = client.get("/v1/mining").json()
    assert body["colony"]["solution_count"] == 5100
    assert calls == [1], "the finished read counts as new from its end on"


def test_a_state_that_got_old_is_marked(client, slow_node):
    import api.server as server
    server._mining_cache["at"] -= server.MINING_STALE_S
    assert client.get("/v1/mining").json()["stale"] is True
    assert client.get("/v1/btc").json()["stale"] is True


def test_a_failed_read_keeps_the_last_state(client, monkeypatch):
    import api.server as server
    monkeypatch.setattr(antnode, "collect", lambda *a, **k: _live_bundle(5000))
    client.get("/v1/mining")
    server._mining_cache["at"] = 0.0

    def boom(*a, **k):
        raise OSError("connection reset by peer")

    monkeypatch.setattr(antnode, "collect", boom)
    body = client.get("/v1/mining").json()
    assert body["stale"] is True
    assert body["colony"]["solution_count"] == 5000

    monkeypatch.setattr(antnode, "collect", lambda *a, **k: _live_bundle(5200))
    body = client.get("/v1/mining").json()
    assert body["colony"]["solution_count"] == 5200, "a failure must not block the next read"
    assert "stale" not in body


def test_the_first_read_after_a_start_is_waited_for_only_briefly(client, slow_node, monkeypatch):
    import api.server as server
    monkeypatch.setattr(server, "_mining_cache",
                        {"at": 0.0, "data": None, "prev_count": None, "prev_at": 0.0})
    resp = client.get("/v1/mining")
    assert resp.status_code == 503
    assert "still running" in resp.json()["detail"]
    assert client.get("/v1/btc").json()["status"] == "unavailable"


def test_nodes_that_answered_are_asked_first(monkeypatch):
    """Every question to a silent node costs its full timeout."""
    asked = []
    ctx = antnode._parse_context(bytes(antnode.EPOCH_CONTEXT_SIZE), "good", 1.0)
    monkeypatch.setattr(antnode, "query_epoch_context", lambda ip: ctx if ip == "good" else None)
    monkeypatch.setattr(antnode, "query_system_info", lambda ip: asked.append(ip))
    monkeypatch.setattr(antnode, "query_revenue_data", lambda ip: asked.append(ip))
    monkeypatch.setattr(antnode, "read_feed", lambda peers, info: (asked.append(list(peers)), None))

    out = antnode.collect(peers=["silent-1", "good", "silent-2"])
    assert out["node"]["ip"] == "good" and out["node"]["peers_responding"] == 1
    order = ["good", "silent-1", "silent-2"]
    assert asked == order + order + [order]


def test_growth_rate_needs_two_real_fetches(client, monkeypatch):
    """delta_per_min is measured, so it must be absent until there is a baseline."""
    import api.server as server

    monkeypatch.setattr(antnode, "collect", lambda *a, **k: _live_bundle(5000))
    first = client.get("/v1/mining").json()
    assert "delta_per_min" not in first["colony"], "no baseline yet -- nothing to measure"

    # Expire the cache and move the baseline a minute into the past.
    server._mining_cache["at"] = 0.0
    server._mining_cache["prev_at"] -= 60.0
    monkeypatch.setattr(antnode, "collect", lambda *a, **k: _live_bundle(5100))

    second = client.get("/v1/mining").json()
    assert second["colony"]["delta_per_min"] == pytest.approx(100, abs=5)


def test_unbounded_child_cap_reads_as_unbounded():
    """The doc encodes "no cap" as 0, which reads backwards if taken literally."""
    ctx = antnode.AntEpochContext(
        epoch=233, threshold=4350, freshness_window=15000, solution_count=1,
        free_ann_slots=1, max_children_per_parent=0, spectrum_digest="00",
        topology_hash="00" * 32, data_hash="deadbeef" * 8,
        source_ip="203.0.113.7", latency_ms=1.0,
    )
    assert ctx.max_children_is_unbounded is True
