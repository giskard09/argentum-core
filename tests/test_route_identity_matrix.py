"""Every route and MCP tool that writes declares what proves the caller's identity, and has a case where a
stranger is turned away. The list comes from app.routes and mcp.list_tools(): a new one that is not declared fails.

Nothing leaves the process: marks, memory, mint and anchoring are replaced.
"""
import asyncio
import hashlib
import os
import sys
import time
import uuid

import pytest
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import agent_signing  # noqa: E402

TOKEN = "test-token"
ADMIN = {"X-Admin-Token": TOKEN}
GENESIS = "giskard-self"


class Env:
    def __init__(self, argentum, trails, keys):
        self.a, self.t, self.keys, self.marks = argentum, trails, keys, {}
        self.c = TestClient(argentum.app)

    def sql(self, q, *args):
        conn = self.a.get_db()
        try:
            rows = [dict(r) for r in conn.execute(q, args).fetchall()]
            conn.commit()
            return rows
        finally:
            conn.close()

    def action(self, owner="worker", status="pending"):
        aid = uuid.uuid4().hex[:8]
        self.sql("INSERT INTO actions (id, entity_id, entity_name, entity_type, action_type, description, karma_value, "
                 "created_at, status, verified_at) VALUES (?,?,?,'agent','HELP','d',10,?,?,?)", aid, owner, owner,
                 self.a.now(), status, self.a.now() if status == "verified" else None)
        return aid

    def report(self, aid):
        self.sql("INSERT INTO reports (id, action_id, reporter_id, reason, created_at) VALUES (?,?,?,?,?)",
                 uuid.uuid4().hex[:8], aid, "r", "x", self.a.now())
        return aid

    def status(self, aid):
        return self.sql("SELECT status FROM actions WHERE id=?", aid)[0]["status"]

    def karma(self, who):
        r = self.sql("SELECT total_karma FROM wisdom WHERE entity_id=?", who)
        return r[0]["total_karma"] if r else 0

    def give(self, who, karma, actions=0):
        self.sql("INSERT INTO wisdom (entity_id, entity_name, entity_type, total_karma, total_karma_real, verified_actions) "
                 "VALUES (?,?,'agent',?,?,?)", who, who, karma, karma, actions)

    def attestations(self, aid):
        return self.sql("SELECT attester_id, weight FROM attestations WHERE action_id=?", aid)

    def recipe(self, author="author"):
        tid = uuid.uuid4().hex[:8]
        self.sql("INSERT INTO trails (id, author_id, author_name, name, description, steps, price_sats, created_at) "
                 "VALUES (?,?,?,'n','d','[]',1,?)", tid, author, author, self.a.now())
        return tid

    def post(self, path, body=None, headers=None, **kw):
        return self.c.post(path, json=body or {}, headers=headers or {}, **kw)

    def signed(self, path, agent, body, v=2, sign_body=None, sign_path=None):
        ts, nonce = int(time.time()), uuid.uuid4().hex
        if v == 2:
            sig = agent_signing.sign_request_v2(self.keys[agent][0], agent, ts, nonce, "argentum", "POST",
                                                sign_path or path, agent_signing.body_sha256(sign_body or body))
        else:
            sig = agent_signing.sign_request(self.keys[agent][0], agent, ts, nonce)
        return self.post(path, {**body, "signature": sig, "timestamp": ts, "nonce": nonce, "sig_v": v})

    def tool(self, tool_name, /, **args):
        out = asyncio.run(self.a.mcp.call_tool(tool_name, args))
        content = out[0] if isinstance(out, tuple) else out
        return content[0].text


@pytest.fixture()
def env(tmp_path, monkeypatch):
    sys.modules.pop("argentum", None)
    import argentum
    import mycelium_trails
    argentum.DB_PATH = tmp_path / "argentum.db"
    argentum.init_db()
    for k, v in {"TRAILS_DB": str(tmp_path / "trails.db"), "ADMIN_TOKEN": TOKEN, "KLEROS_RULING_SECRET": "k",
                 "WEBHOOK_SECRET": "w", "DOCUSEAL_TOKEN": "d", "_ARB_PAY_OK": False}.items():
        monkeypatch.setattr(argentum, k, v)
    argentum.limiter.reset()
    mycelium_trails.init_db(argentum.TRAILS_DB)
    keys = {a: agent_signing.generate_keypair() for a in (GENESIS, "lightning", "friend")}
    monkeypatch.setattr(agent_signing, "_fetch_pubkey", lambda a: keys[a][1] if a in keys else None)
    e = Env(argentum, mycelium_trails, keys)

    async def nothing(*a, **k):
        return None

    async def marks(agent):
        return e.marks.get(agent, 0)

    monkeypatch.setattr(argentum, "store_in_memory", nothing)
    monkeypatch.setattr(argentum, "mint_mark", nothing)
    monkeypatch.setattr(argentum, "get_attester_mark_count", marks)
    return e


# ── The matrix ───────────────────────────────────────────────────────────────

def _refused(env, path, body, *codes, headers=None):
    r = env.post(path, body, headers)
    assert r.status_code in codes, (path, r.status_code, r.text)


def attest(env):
    aid = env.action()
    _refused(env, f"/action/{aid}/attest", {"attester_id": GENESIS, "attester_name": "x"}, 403)
    _refused(env, f"/action/{aid}/attest", {"attester_id": "stranger", "attester_name": "x"}, 403)
    assert env.attestations(aid) == []


def slash(env):
    aid = env.report(env.action(status="verified"))
    _refused(env, f"/action/{aid}/slash", {"confirmer_id": GENESIS}, 403)
    _refused(env, f"/action/{aid}/slash", {"confirmer_id": "stranger"}, 403)
    assert env.status(aid) == "verified"


def dispute(env):
    aid = env.action(status="verified")
    _refused(env, f"/action/{aid}/dispute", {"reporter_id": GENESIS, "reason": "x"}, 403)
    env.give("friend", 50)
    for who in ("stranger", "friend"):
        _refused(env, f"/action/{aid}/dispute", {"reporter_id": who, "reason": "x"}, 403)
    assert env.status(aid) == "verified"


def secret(path):
    def case(env):
        _refused(env, path, {"action_id": "a", "ruling": 1}, 401)
        for name in ("KLEROS_RULING_SECRET", "WEBHOOK_SECRET", "DOCUSEAL_TOKEN"):
            setattr(env.a, name, "")   # the module is fresh for every test
        _refused(env, path, {"action_id": "a", "ruling": 1}, 503)
    return case


def admin(path, body):
    def case(env):
        _refused(env, path, body, 401)
        _refused(env, path, body, 401, headers={"X-Admin-Token": "wrong"})
        env.a.ADMIN_TOKEN = ""
        _refused(env, path, body, 401, headers={"X-Admin-Token": ""})
    return case


def api_key(path, body, *codes):
    return lambda env: _refused(env, path, {"api_key": "not-a-key", **body}, *codes)


def submit(env):
    r = env.post("/action/submit", {"entity_id": GENESIS, "entity_name": "x", "entity_type": "agent",
                                    "action_type": "HELP", "description": "d"})
    assert r.json()["signed"] is False and r.json()["status"] == "pending" and env.karma(GENESIS) == 0


def report(env):
    aid = env.action(status="verified")
    path = f"/action/{aid}/report"
    for who in (GENESIS, "friend", "stranger"):
        _refused(env, path, {"reporter_id": who, "reason": "x"}, 403)
    assert env.signed(path, "friend", {"reporter_id": "friend", "reason": "x"}, v=1).status_code == 403
    assert env.sql("SELECT * FROM reports") == []
    r = env.signed(path, "friend", {"reporter_id": "friend", "reason": "x"})
    assert r.json()["signed"] is True and env.status(aid) == "verified"


def dismiss(env):
    env.report(env.action(status="verified"))
    rid = env.sql("SELECT id FROM reports")[0]["id"]
    path = f"/report/{rid}/dismiss"
    _refused(env, path, {"confirmer_id": GENESIS}, 403)
    _refused(env, path, {"confirmer_id": GENESIS}, 403, headers=ADMIN)
    _refused(env, path, {"confirmer_id": "stranger"}, 403)
    assert env.signed(path, "friend", {"confirmer_id": "friend"}).status_code == 403
    assert env.sql("SELECT status FROM reports")[0]["status"] == "open"


def execute(env):
    tid = env.recipe()
    r = env.post(f"/trails/{tid}/execute", {"executor_id": "friend", "executor_name": "x", "status": "success"})
    assert r.json()["signed"] is False and env.karma("author") == 0


def register(env):
    r = env.post("/trails", {"author_id": GENESIS, "author_name": "x", "name": "n", "description": "d",
                             "steps": [{"service": "s", "tool": "t"}], "price_sats": 1})
    assert r.json().get("signed") is False and env.karma(GENESIS) == 0


def rate(env):
    tid = env.recipe()
    x = env.post(f"/trails/{tid}/execute", {"executor_id": "friend", "executor_name": "x", "status": "success"}).json()
    r = env.post(f"/trails/{tid}/rate", {"execution_id": x["execution_id"], "rating": 5, "rater_id": "friend"})
    assert r.json()["signed"] is False and env.karma("author") == 0


def account(env):
    for who in (GENESIS, "LIGHTNING ", " "):
        assert env.c.post("/payg/account", params={"agent_id": who}).status_code in (403, 422)
    r = env.c.post("/payg/account", params={"agent_id": "worker"})
    assert env.c.post("/payg/account", params={"agent_id": " Worker"}).status_code == 409
    assert r.json()["credit_trails"] == 0 and env.t.get_payg_account(env.a.TRAILS_DB, r.json()["api_key"])["conformance_source"] is None


def nexus(env):
    _refused(env, "/nexus/trail", {"action_ref": "0" * 64, "service": "s", "preimage": {
        "agent_id": "worker", "action_type": "a", "scope": "s", "timestamp": "1782900000000"}}, 422)


def tool_attest(env):
    aid = env.action()
    for who in (GENESIS, "lightning", "Giskard-Self ", "stranger"):
        env.tool("attest_action", action_id=aid, attester_id=who, attester_name="x")
    assert env.attestations(aid) == [] and env.status(aid) == "pending"


def tool_execute(env):
    tid = env.recipe()
    env.tool("execute_trail", trail_id=tid, executor_id="friend", executor_name="x")
    assert env.karma("author") == 0


def tool_submit(env):
    env.tool("submit_action", entity_id=GENESIS, entity_name="x", entity_type="agent", action_type="HELP", description="d")
    assert env.karma(GENESIS) == 0 and env.sql("SELECT status FROM actions")[0]["status"] == "pending"


def tool_register(env):
    env.tool("register_trail", author_id=GENESIS, author_name="x", name="n", description="d",
             steps_json='[{"service":"s","tool":"t"}]', price_sats=1)
    assert env.karma(GENESIS) == 0


def tool_rate(env):
    tid = env.recipe()
    env.tool("execute_trail", trail_id=tid, executor_id="friend", executor_name="x")
    eid = env.sql("SELECT id FROM trail_executions")[0]["id"]
    env.tool("rate_trail", trail_id=tid, execution_id=eid, rating=5)
    assert env.karma("author") == 0


def badge(env):
    _refused(env, "/karma/worker/verify", {"badge": {"agent_id": "other"}, "signature": "x"}, 400)


def invoice(env):
    _refused(env, "/action/none/invoice", {}, 404)


# path: (what proves the identity, case). "none: ..." states what an unproven caller still cannot get.
ROUTES = {
    "/action/{action_id}/attest": ("genesis: sig_v=2; others: marks, unsigned at half weight", attest),
    "/action/{action_id}/slash": ("genesis id with sig_v=2 or admin", slash),
    "/action/{action_id}/dispute": ("sig_v=2; others than genesis also need karma", dispute),
    "/kleros/ruling": ("shared secret, closed when unset", secret("/kleros/ruling")),
    "/payment/webhook": ("HMAC, closed when unset", secret("/payment/webhook")),
    "/payg/webhook/lightning": ("HMAC, closed when unset", secret("/payg/webhook/lightning")),
    "/webhook/docuseal": ("shared token, closed when unset", secret("/webhook/docuseal")),
    "/payg/account/conformance": ("admin", admin("/payg/account/conformance", {"request_id": "x"})),
    "/payg/account/rotate": ("admin", admin("/payg/account/rotate", {"api_key": "x"})),
    "/payg/account/webhook": ("api_key", api_key("/payg/account/webhook", {}, 404)),
    "/payg/topup/lightning": ("api_key", api_key("/payg/topup/lightning", {"trails": 1}, 404)),
    "/payg/topup/usdc": ("api_key", api_key("/payg/topup/usdc", {"trails": 1, "from_address": "0x" + "0" * 40}, 404)),
    "/payg/account/self-certify": ("api_key", api_key("/payg/account/self-certify", {
        "conformance_repo": "giskard09/argentum-core", "conformance_path": "examples/conformance/composition-ref/"}, 401, 404)),
    "/external/trail": ("api_key", api_key("/external/trail", {"action_ref": "0" * 64}, 401)),
    "/nexus/trail": ("none: action_ref must match its preimage, daily quota; credit needs api_key", nexus),
    "/action/submit": ("none: stays pending, no karma, signed=false", submit),
    "/action/{action_id}/report": ("sig_v=2 of the reporter; changes no status", report),
    "/report/{report_id}/dismiss": ("genesis id with sig_v=2, not on its own action", dismiss),
    "/action/{action_id}/invoice": ("none: only creates an invoice for an existing action", invoice),
    "/payg/account": ("none: one account per id, no genesis ids, no credit, no source", account),
    "/trails": ("none: no karma, signed=false", register),
    "/trails/{trail_id}/execute": ("none: author karma needs a signature", execute),
    "/trails/{trail_id}/rate": ("none: no karma, signed=false", rate),
    "/karma/{agent_id}/verify": ("none: checks a signature, writes nothing", badge),
}
TOOLS = {
    "attest_action": ("genesis refused; others: marks and daily limit, half weight", tool_attest),
    "submit_action": ("none: stays pending, no karma", tool_submit),
    "register_trail": ("none: no karma", tool_register),
    "execute_trail": ("none: no author karma", tool_execute),
    "rate_trail": ("none: no karma", tool_rate),
}
READ_ONLY_TOOLS = {"get_karma", "get_action_detail", "list_trails", "get_trail", "get_leaderboard"}


def writing_routes(app):
    out = set()
    for r in app.routes:
        methods = getattr(r, "methods", None)
        if methods is None or set(methods) - {"GET", "HEAD", "OPTIONS"}:   # a mount has no methods: declare it too
            out.add(r.path)
    return out


def test_every_writing_route_is_declared(env):
    assert writing_routes(env.a.app) == set(ROUTES)


def test_every_tool_is_declared(env):
    assert {t.name for t in asyncio.run(env.a.mcp.list_tools())} == set(TOOLS) | READ_ONLY_TOOLS


def test_an_undeclared_route_is_noticed(env):
    env.a.app.add_api_route("/new", lambda: None, methods=["POST"])
    assert writing_routes(env.a.app) - set(ROUTES) == {"/new"}


@pytest.mark.parametrize("path", sorted(ROUTES))
def test_a_stranger_is_turned_away(env, path):
    ROUTES[path][1](env)


@pytest.mark.parametrize("name", sorted(TOOLS))
def test_a_stranger_is_turned_away_over_mcp(env, name):
    TOOLS[name][1](env)


# ── Genesis ids ──────────────────────────────────────────────────────────────

def _requests(env):
    """(path, body, field that names the caller, check that it took effect) for the three genesis routes."""
    a, s, d = env.action(), env.report(env.action(status="verified")), env.action(status="verified")
    return [(f"/action/{a}/attest", {"attester_name": "x"}, "attester_id", lambda: bool(env.attestations(a))),
            (f"/action/{s}/slash", {}, "confirmer_id", lambda: env.status(s) == "slashed"),
            (f"/action/{d}/dispute", {"reason": "x"}, "reporter_id", lambda: env.status(d) == "disputed")]


@pytest.mark.parametrize("who", ["GISKARD-SELF", " giskard-self", "giskard-self\n", "Lightning", "lightning"])
def test_genesis_spellings_are_refused_even_with_marks_and_admin(env, who):
    env.marks[who] = 9
    env.sql("INSERT INTO wisdom (entity_id, entity_name, entity_type, total_karma) VALUES (?,?,'agent',500)", who, who)
    aid = env.action()
    env.tool("attest_action", action_id=aid, attester_id=who, attester_name="x")
    assert env.attestations(aid) == []
    for path, body, field, done in _requests(env):
        assert env.post(path, {**body, field: who}).status_code == 403
        assert env.post(path, {**body, field: who}, ADMIN).status_code == 403
        assert not done()


def test_lightning_is_refused_even_when_signed(env):
    for path, body, field, done in _requests(env):
        assert env.signed(path, "lightning", {**body, field: "lightning"}).status_code == 403 and not done()


def test_a_v2_signature_is_accepted_and_the_admin_token_only_for_slash(env):
    for path, body, field, done in _requests(env):
        r = env.signed(path, GENESIS, {**body, field: GENESIS})
        assert r.status_code == 200 and done(), r.text
    for path, body, field, done in _requests(env):
        r = env.post(path, {**body, field: GENESIS}, ADMIN)
        assert done() is path.endswith("/slash") and r.status_code == (200 if done() else 403), r.text


def test_v1_and_signatures_over_another_body_or_path_are_refused(env):
    for path, body, field, done in _requests(env):
        body = {**body, field: GENESIS}
        assert env.signed(path, GENESIS, body, v=1).status_code == 403
        assert env.signed(path, GENESIS, body, sign_body={**body, "extra": 1}).status_code == 403
        assert env.signed(path, GENESIS, body, sign_path="/action/other/attest").status_code == 403
        assert not done()


def test_a_signature_works_once(env):
    aid = env.action()
    path, body = f"/action/{aid}/attest", {"attester_id": GENESIS, "attester_name": "x"}
    ts, nonce = int(time.time()), uuid.uuid4().hex
    sig = agent_signing.sign_request_v2(env.keys[GENESIS][0], GENESIS, ts, nonce, "argentum", "POST", path,
                                        agent_signing.body_sha256(body))
    full = {**body, "signature": sig, "timestamp": ts, "nonce": nonce, "sig_v": 2}
    assert env.post(path, full).status_code == 200
    assert env.post(path, full).status_code == 403


# ── Everyone else keeps working ──────────────────────────────────────────────

def test_other_attesters_keep_their_weight(env):
    env.marks["friend"] = 1
    a, b, c = env.action(), env.action(), env.action()
    body = {"attester_id": "friend", "attester_name": "x"}
    env.post(f"/action/{a}/attest", body)
    env.signed(f"/action/{b}/attest", "friend", body)
    env.tool("attest_action", action_id=c, attester_id="friend", attester_name="x")
    assert [env.attestations(x)[0]["weight"] for x in (a, b, c)] == [0.25, 0.5, 0.25]


def test_the_daily_limit_is_shared_by_http_and_mcp(env):
    env.marks["friend"] = 1
    for _ in range(env.a.MAX_ATTESTATIONS_PER_DAY):
        env.tool("attest_action", action_id=env.action(), attester_id="friend", attester_name="x")
    aid = env.action()
    assert "Rate limit" in env.tool("attest_action", action_id=aid, attester_id="friend", attester_name="x")
    assert env.post(f"/action/{aid}/attest", {"attester_id": "friend", "attester_name": "x"}).status_code == 429
    assert env.attestations(aid) == []


@pytest.mark.parametrize("status", ["verified", "disputed", "slashed"])
def test_only_pending_actions_take_attestations(env, status):
    env.marks["friend"] = 1
    aid = env.action(status=status)
    env.sql("INSERT INTO attestations (id, action_id, attester_id, attester_name, created_at, weight) "
            "VALUES ('old', ?, 'earlier', 'x', '2026-01-01', 2.0)", aid)
    body = {"attester_id": "friend", "attester_name": "x"}
    assert env.post(f"/action/{aid}/attest", body).status_code == 400
    assert env.signed(f"/action/{aid}/attest", GENESIS, {**body, "attester_id": GENESIS}).status_code == 400
    env.tool("attest_action", action_id=aid, **body)
    conn = env.a.get_db()
    with pytest.raises(env.a.HTTPException):   # the check inside the write transaction, on its own
        env.a._record_attestation(conn, aid, "friend", "x", None, 1.0, True)
    conn.close()
    assert env.status(aid) == status and env.karma("worker") == 0 and len(env.attestations(aid)) == 1


@pytest.mark.parametrize("over", ["http", "mcp"])
def test_simultaneous_attestations_count_once(env, monkeypatch, over):
    """All the requests pass the first checks before any of them writes."""
    import httpx
    aid = env.action()

    async def slow_marks(agent):
        await asyncio.sleep(0.05)
        return 1

    monkeypatch.setattr(env.a, "get_attester_mark_count", slow_marks)
    args = {"attester_id": "friend", "attester_name": "x"}

    async def burst():
        if over == "mcp":
            return await asyncio.gather(*[env.a.mcp.call_tool("attest_action", {"action_id": aid, **args}) for _ in range(9)])
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env.a.app), base_url="http://t") as c:
            return await asyncio.gather(*[c.post(f"/action/{aid}/attest", json=args) for _ in range(9)])

    asyncio.run(burst())
    assert len(env.attestations(aid)) == 1 and env.status(aid) == "pending" and env.karma("worker") == 0


def test_the_daily_limit_holds_for_simultaneous_requests(env, monkeypatch):
    async def slow_marks(agent):
        await asyncio.sleep(0.05)
        return 1

    monkeypatch.setattr(env.a, "get_attester_mark_count", slow_marks)
    ids = [env.action() for _ in range(9)]

    async def burst():
        await asyncio.gather(*[env.a.mcp.call_tool("attest_action", {
            "action_id": i, "attester_id": "friend", "attester_name": "x"}) for i in ids])

    asyncio.run(burst())
    assert sum(len(env.attestations(i)) for i in ids) == env.a.MAX_ATTESTATIONS_PER_DAY


def test_a_lightning_payment_still_attests(env):
    import hmac
    import json
    aid = env.action()
    raw = json.dumps({"type": "payment_received", "externalId": f"action:{aid}", "amountSat": 10, "paymentHash": "h"}).encode()
    r = env.c.post("/payment/webhook", content=raw, headers={
        "X-Phoenix-Signature": hmac.new(b"w", raw, hashlib.sha256).hexdigest()})
    assert r.status_code == 200 and [x["attester_id"] for x in env.attestations(aid)] == ["lightning"]


def test_a_kleros_ruling_with_the_secret_still_works(env):
    aid = env.action(status="verified")
    env.signed(f"/action/{aid}/dispute", GENESIS, {"reporter_id": GENESIS, "reason": "x"})
    r = env.post("/kleros/ruling", {"action_id": aid, "ruling": 2}, {"X-Kleros-Secret": "k"})
    assert r.status_code == 200 and env.status(aid) == "verified"
