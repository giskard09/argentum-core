"""/nexus/trail: karma is added only for origin "nexus".

Until now the background anchor thread was started with the literal "nexus" for every trail, so the check
`if orig == "nexus"` never distinguished anything and trails with origin "pioneer" added karma too. "buyer" is
the operator's own purchasing agent; it must be recorded as such, anchored, and add no karma.
"""
import hashlib
import json
import os
import sys

from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


class _Inline:
    """threading.Thread stand-in that runs the target immediately."""
    def __init__(self, target=None, args=(), daemon=None):
        self._t, self._a = target, args
    def start(self):
        self._t(*self._a)


def _setup(tmp_path, monkeypatch):
    sys.modules.pop("argentum", None)
    import argentum
    import mycelium_trails
    argentum.TRAILS_DB = str(tmp_path / "trails.db")
    argentum.DB_PATH = tmp_path / "argentum.db"
    mycelium_trails.init_db(argentum.TRAILS_DB)
    argentum.init_db()
    argentum._ARB_PAY_OK = True
    class _Pay:
        @staticmethod
        def anchor_action_ref(ref): return "0x" + "ab" * 32
    argentum._arb_pay = _Pay
    argentum._WEBHOOK_OK = False
    import threading, types
    shim = types.SimpleNamespace(**{k: getattr(threading, k) for k in dir(threading) if not k.startswith("__")})
    shim.Thread = _Inline
    monkeypatch.setattr(argentum, "_threading", shim)
    return argentum, TestClient(argentum.app)


def _body(agent, origin):
    pre = {"agent_id": agent, "action_type": "buyer:batch", "scope": "2026-12-21:" + "0" * 64, "timestamp": "2026-12-22T00:05:00.000Z"}
    canon = json.dumps(pre, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return {"action_ref": hashlib.sha256(canon.encode()).hexdigest(), "service": "buyer-batch", "preimage": pre, "origin": origin}


def _karma(argentum, agent):
    c = argentum.get_db()
    row = c.execute("SELECT total_karma FROM wisdom WHERE entity_id=?", (agent,)).fetchone()
    c.close()
    return row["total_karma"] if row else 0


def _trail(argentum, ref):
    import mycelium_trails
    c = mycelium_trails._connect(argentum.TRAILS_DB)
    r = c.execute("SELECT origin, tx_hash FROM trails WHERE action_ref=?", (ref,)).fetchone()
    c.close()
    return r


def test_buyer_origin_is_recorded_anchored_and_adds_no_karma(tmp_path, monkeypatch):
    a, cl = _setup(tmp_path, monkeypatch)
    b = _body("buyer-agent-001", "buyer")
    assert cl.post("/nexus/trail", json=b).status_code in (200, 201)
    t = _trail(a, b["action_ref"])
    assert t["origin"] == "buyer" and t["tx_hash"]
    assert _karma(a, "buyer-agent-001") == 0


def test_pioneer_origin_adds_no_karma_from_now_on(tmp_path, monkeypatch):
    a, cl = _setup(tmp_path, monkeypatch)
    b = _body("pioneer-agent-test", "pioneer")
    assert cl.post("/nexus/trail", json=b).status_code in (200, 201)
    assert _trail(a, b["action_ref"])["origin"] == "pioneer"
    assert _karma(a, "pioneer-agent-test") == 0


def test_nexus_origin_still_adds_karma(tmp_path, monkeypatch):
    a, cl = _setup(tmp_path, monkeypatch)
    b = _body("client-agent-test", "nexus")
    assert cl.post("/nexus/trail", json=b).status_code in (200, 201)
    assert _karma(a, "client-agent-test") == 1


def test_unknown_origin_is_still_treated_as_nexus(tmp_path, monkeypatch):
    a, cl = _setup(tmp_path, monkeypatch)
    b = _body("odd-agent-test", "something-else")
    assert cl.post("/nexus/trail", json=b).status_code in (200, 201)
    assert _trail(a, b["action_ref"])["origin"] == "nexus"


def test_response_carries_the_recorded_origin(tmp_path, monkeypatch):
    a, cl = _setup(tmp_path, monkeypatch)
    r = cl.post("/nexus/trail", json=_body("buyer-agent-001", "buyer"))
    assert r.status_code == 201 and r.json()["origin"] == "buyer"
    r = cl.post("/nexus/trail", json=_body("odd-agent-test", "something-else"))
    assert r.json()["origin"] == "nexus"


def test_resending_the_same_receipt_returns_the_existing_trail(tmp_path, monkeypatch):
    a, cl = _setup(tmp_path, monkeypatch)
    b = _body("buyer-agent-001", "buyer")
    first = cl.post("/nexus/trail", json=b)
    second = cl.post("/nexus/trail", json=b)
    assert first.status_code == 201 and second.status_code == 200
    assert second.json()["duplicate"] is True and second.json()["trail_id"] == first.json()["trail_id"]
    assert second.json()["origin"] == "buyer"
    import mycelium_trails
    c = mycelium_trails._connect(a.TRAILS_DB)
    n = c.execute("SELECT COUNT(*) FROM trails WHERE action_ref=?", (b["action_ref"],)).fetchone()[0]
    c.close()
    assert n == 1


def test_duplicate_nexus_receipt_does_not_add_karma_twice(tmp_path, monkeypatch):
    a, cl = _setup(tmp_path, monkeypatch)
    b = _body("client-agent-test", "nexus")
    cl.post("/nexus/trail", json=b); cl.post("/nexus/trail", json=b)
    assert _karma(a, "client-agent-test") == 1


def test_duplicate_reports_the_stored_anchor_status_not_one_deduced_from_tx_hash(tmp_path, monkeypatch):
    a, cl = _setup(tmp_path, monkeypatch)
    b = _body("buyer-agent-001", "buyer")
    cl.post("/nexus/trail", json=b)
    import mycelium_trails
    c = mycelium_trails._connect(a.TRAILS_DB)
    c.execute("UPDATE trails SET anchor_status='failed', anchor_block=NULL WHERE action_ref=?", (b["action_ref"],)); c.commit(); c.close()
    d = cl.post("/nexus/trail", json=b).json()
    assert d["anchor_status"] == "failed" and d["anchor"] == "failed" and d["tx_hash"]
    c = mycelium_trails._connect(a.TRAILS_DB)
    c.execute("UPDATE trails SET anchor_status='confirmed', anchor_block=123 WHERE action_ref=?", (b["action_ref"],)); c.commit(); c.close()
    d = cl.post("/nexus/trail", json=b).json()
    assert d["anchor_status"] == "confirmed" and d["anchor_block"] == 123


def test_lookup_by_action_ref_returns_the_earliest_trail(tmp_path, monkeypatch):
    a, cl = _setup(tmp_path, monkeypatch)
    import mycelium_trails
    c = mycelium_trails._connect(a.TRAILS_DB)
    for i, ts in enumerate(("2026-12-22T00:00:02+00:00", "2026-12-22T00:00:01+00:00")):
        c.execute("INSERT INTO trails (trail_id, agent_id, service, operation, timestamp, action_ref, origin, signature_ref) VALUES (?,?,?,?,?,?,?,?)",
                  (f"t{i}", "ag", "s", "o", ts, "r" * 64, "buyer", f"sig{i}"))
    c.commit(); c.close()
    assert mycelium_trails.get_trail_by_action_ref(a.TRAILS_DB, "ag", "r" * 64)["trail_id"] == "t1"
