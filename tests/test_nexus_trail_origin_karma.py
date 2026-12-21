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
