"""Choosing a Bob node that has reached the epoch, and re-deriving an epoch
that was sealed without one (2026-12-02: bob.qubic.li froze inside epoch 241)."""
from qdr import bob as bobmod, pipeline
from qdr.revenue import RevenueResult
from qdr.store import STATUS_SEALED, Store


def _epochs(monkeypatch, by_url):
    monkeypatch.setattr(bobmod.BobClient, "current_epoch", lambda self: by_url.get(self.url))


def test_pick_bob_passes_over_a_node_still_on_the_old_epoch(monkeypatch, tmp_path):
    monkeypatch.setattr(bobmod, "DEFAULT_CACHE", tmp_path)
    _epochs(monkeypatch, {"https://a": 241, "https://b": 242})
    assert bobmod.pick_bob(242, ["https://a", "https://b"]).url == "https://b"
    # the preferred node wins as soon as it is current
    _epochs(monkeypatch, {"https://a": 242, "https://b": 242})
    assert bobmod.pick_bob(242, ["https://a", "https://b"]).url == "https://a"


def test_pick_bob_without_a_current_node_takes_the_one_furthest_ahead(monkeypatch):
    _epochs(monkeypatch, {"https://a": 240, "https://b": 241, "https://c": None})
    assert bobmod.pick_bob(242, ["https://c", "https://a", "https://b"]).url == "https://b"
    _epochs(monkeypatch, {})
    assert bobmod.pick_bob(242, ["https://a"]) is None


def test_bob_epoch_tolerates_nodes_and_doubles_without_status():
    class Plain:
        pass

    class Says:
        def status(self):
            return {"currentProcessingEpoch": "242"}

    assert bobmod.bob_epoch(Plain()) is None
    assert bobmod.bob_epoch(Says()) == 242


class _Client:
    def computors(self, epoch):
        return ["A" * 60]


def _sealed(tmp_path, method):
    store = Store(str(tmp_path / "q.db"))
    store.upsert_epoch(241, STATUS_SEALED, 1, 2, 1)
    store.put_report(241, {"epoch": 241, "status": STATUS_SEALED,
                           "revenue_provenance": {"method": method}}, STATUS_SEALED)
    store.seal_epoch(241)
    return store


def test_an_epoch_sealed_by_balance_deltas_is_re_derived_once_bob_has_its_log(tmp_path, monkeypatch):
    store = _sealed(tmp_path, "balance-delta")
    done = []
    monkeypatch.setattr(pipeline, "finalize",
                        lambda client, store, epoch, registry=None, force=False, bob=None:
                        done.append((epoch, force)) or {"epoch": epoch})
    complete = {"v": False}
    monkeypatch.setattr(pipeline, "revenue_from_bob", lambda epoch, computors, bob, *a: RevenueResult(
        epoch=epoch, revenue={}, complete=complete["v"], method="bob-end-epoch"))

    assert pipeline.repair_revenue(_Client(), store, 241, bob=object()) is None    # log not there yet
    assert done == []
    complete["v"] = True
    assert pipeline.repair_revenue(_Client(), store, 241, bob=object()) == {"epoch": 241}
    assert done == [(241, True)]
    assert pipeline.repair_revenue(_Client(), store, 241, bob=None) is None


def test_an_epoch_already_derived_from_bob_is_left_alone(tmp_path, monkeypatch):
    store = _sealed(tmp_path, "bob-end-epoch")
    monkeypatch.setattr(pipeline, "revenue_from_bob", lambda *a: (_ for _ in ()).throw(AssertionError("asked")))
    assert pipeline.repair_revenue(_Client(), store, 241, bob=object()) is None


def test_the_client_keeps_its_calls():
    # The selection helpers live beside the class, not inside it.
    for name in ("status", "current_epoch", "end_epoch_logs", "tick_logs"):
        assert callable(getattr(bobmod.BobClient, name, None)), name


def test_a_filtered_range_is_read_in_small_parts_and_keeps_only_what_is_asked(monkeypatch):
    from qdr import bob as bobmod
    b = bobmod.BobClient(url="http://x")
    asked = []

    def call(method, params):
        lo, hi = params[0]["fromTick"], params[0]["toTick"]
        asked.append((lo, hi))
        return [{"tick": t, "even": t % 2 == 0} for t in range(lo, hi + 1)]
    monkeypatch.setattr(b, "_call", call)
    got = b.tick_logs(1000, 1249, keep=lambda e: e["even"])
    assert asked == [(lo, lo + 49) for lo in range(1000, 1250, 50)]
    assert [e["tick"] for e in got] == list(range(1000, 1250, 2))
