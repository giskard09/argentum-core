"""Disputes and slashes undo exactly what an action gave, and unpaid anchors have a daily quota. Nothing leaves the process."""
import hashlib
import hmac
import json
import threading

import pytest

from tests.test_route_identity_matrix import ADMIN, GENESIS, env  # noqa: F401  (fixture)


def pay(env, aid, payment="h"):
    raw = json.dumps({"type": "payment_received", "externalId": f"action:{aid}", "amountSat": 10, "paymentHash": payment}).encode()
    return env.c.post("/payment/webhook", content=raw, headers={"X-Phoenix-Signature": hmac.new(b"w", raw, hashlib.sha256).hexdigest()})


def attested(env, aid, who, weight):
    env.sql("INSERT INTO attestations (id, action_id, attester_id, attester_name, created_at, weight) VALUES (?,?,?,?,?,?)",
            f"{aid}{who}", aid, who, who, "2026-01-01", weight)


def dispute(env, aid):
    r = env.signed(f"/action/{aid}/dispute", GENESIS, {"reporter_id": GENESIS, "reason": "x"})
    assert r.status_code == 200, r.text


def rule(env, aid, n):
    return env.post("/kleros/ruling", {"action_id": aid, "ruling": n}, {"X-Kleros-Secret": "k"})


# ── Payment counts by weight ─────────────────────────────────────────────────

@pytest.mark.parametrize("weight, status", [(0.25, "pending"), (1.0, "verified")])
def test_a_payment_verifies_only_when_the_weight_is_enough(env, weight, status):
    aid = env.action()
    attested(env, aid, "friend", weight)
    assert pay(env, aid).status_code == 200
    assert env.status(aid) == status and env.karma("worker") == (10 if status == "verified" else 0)
    assert pay(env, aid).status_code == 200 and len(env.attestations(aid)) == 2 and env.karma("lightning") == 0


# ── A ruling restores the previous status ────────────────────────────────────

@pytest.mark.parametrize("ruling", [0, 2])
@pytest.mark.parametrize("before", ["pending", "verified"])
def test_a_cleared_dispute_returns_to_the_previous_status(env, before, ruling):
    aid = env.action(status=before)
    dispute(env, aid)
    assert env.status(aid) == "disputed"
    assert rule(env, aid, ruling).json()["action_status"] == before == env.status(aid)


# ── Karma is taken back only where it was given ──────────────────────────────

@pytest.mark.parametrize("over", ["slash", "ruling"])
@pytest.mark.parametrize("before, left", [("pending", (30, 2)), ("verified", (20, 1))])
def test_a_slash_takes_back_what_the_action_gave(env, over, before, left):
    env.give("worker", 30, actions=2)
    env.give("friend", 9)
    aid = env.action(status=before)
    attested(env, aid, "friend", 0.5)
    if over == "slash":
        assert env.post(f"/action/{env.report(aid)}/slash", {"confirmer_id": GENESIS}, ADMIN).json()["attestors_slashed"] == 1
    else:
        dispute(env, aid)
        rule(env, aid, 1)
    row = env.sql("SELECT total_karma k, verified_actions n FROM wisdom WHERE entity_id='worker'")[0]
    assert env.status(aid) == "slashed" and (row["k"], row["n"]) == left and env.karma("friend") == 4


def test_the_slash_survives_the_next_activity(env):
    env.give("worker", 30, actions=2)
    aid = env.report(env.action(status="verified"))
    env.post(f"/action/{aid}/slash", {"confirmer_id": GENESIS}, ADMIN)
    conn = env.a.get_db()
    env.a.upsert_wisdom(conn, "worker", "worker", "agent", karma_delta=1)
    conn.commit(); conn.close()
    assert env.karma("worker") == 21


def test_a_disputed_action_is_not_slashed_apart_from_its_ruling(env):
    aid = env.report(env.action(status="verified"))
    dispute(env, aid)
    assert env.post(f"/action/{aid}/slash", {"confirmer_id": GENESIS}, ADMIN).status_code == 400
    assert env.status(aid) == "disputed" and rule(env, aid, 1).status_code == 200


def test_simultaneous_slashes_count_once(env):
    env.give("worker", 30, actions=2)
    aid = env.report(env.action(status="verified"))
    ts = [threading.Thread(target=env.post, args=(f"/action/{aid}/slash", {"confirmer_id": GENESIS}, ADMIN)) for _ in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert env.karma("worker") == 20


# ── Credit and quota on /nexus/trail ─────────────────────────────────────────

@pytest.fixture()
def nexus(env, monkeypatch):
    class Pay:
        sent = []

        def anchor_action_ref(self, ref):
            self.sent.append(ref)
            return None

    class Now:
        def __init__(self, target, args=(), daemon=None):
            self.run = lambda: target(*args)

        def start(self):
            self.run()

    pay_ = Pay()
    pay_.sent = []
    monkeypatch.setattr(env.a, "_ARB_PAY_OK", True)
    monkeypatch.setattr(env.a, "_arb_pay", pay_, raising=False)
    monkeypatch.setattr(env.a, "_SMTP_OK", False)
    monkeypatch.setattr(env.a, "_threading", type("T", (), {"Thread": Now}))

    def send(n, agent="worker", **extra):
        pre = {"agent_id": agent, "action_type": "a", "scope": "s", "timestamp": str(1782900000000 + n)}
        ref = hashlib.sha256(env.a.jcs_bytes(pre)).hexdigest()
        return env.post("/nexus/trail", {"action_ref": ref, "service": "s", "preimage": pre, **extra})

    send.anchored = pay_.sent
    return send


def credit(env, key):
    return env.t.get_payg_account(env.a.TRAILS_DB, key)["credit_trails"]


def test_credit_is_spent_only_with_the_api_key(env, nexus):
    key = env.t.create_payg_account(env.a.TRAILS_DB, "worker")
    env.t.topup_payg(env.a.TRAILS_DB, key, 5)
    assert nexus(1).status_code == 201 and nexus(2, api_key="wrong").status_code == 201 and credit(env, key) == 5
    assert nexus(3, api_key=key).status_code == 201 and nexus(4, agent="sub-agent", api_key=key).status_code == 201
    assert credit(env, key) == 3


@pytest.mark.parametrize("limit", ["RATE_LIMIT_DEFAULT", "MONTHLY_LIMIT_FREE"])
def test_a_trail_paid_with_credit_has_no_daily_or_monthly_limit(env, nexus, monkeypatch, limit):
    monkeypatch.setattr(env.t, limit, 1)
    key = env.t.create_payg_account(env.a.TRAILS_DB, "worker")
    env.t.topup_payg(env.a.TRAILS_DB, key, 3)
    assert [nexus(n).status_code for n in (1, 2)] == [201, 429]
    assert [nexus(n, api_key=key).status_code for n in (3, 4, 5, 6)] == [201, 201, 201, 429]
    assert credit(env, key) == 0


@pytest.mark.parametrize("total, client, scope", [(2, 9, "total"), (9, 2, "client")])
def test_the_daily_anchor_quota(env, nexus, monkeypatch, total, client, scope):
    monkeypatch.setattr(env.a, "ANCHORS_PER_DAY", total)
    monkeypatch.setattr(env.a, "ANCHORS_PER_DAY_PER_CLIENT", client)
    assert [nexus(n, agent=f"new-{n}").status_code for n in range(3)] == [201, 201, 429]
    r = nexus(9, agent="new-9")
    assert r.json()["scope"] == scope and len(nexus.anchored) == 2
    assert nexus(0, agent="new-0").status_code == 200      # a repeat of a recorded one costs nothing
    key = env.t.create_payg_account(env.a.TRAILS_DB, "payer")
    assert nexus(10, api_key=key).status_code == 429       # a free account is not a way around it
    env.t.topup_payg(env.a.TRAILS_DB, key, 1)
    assert nexus(10, api_key=key).status_code == 201 and credit(env, key) == 0
    env.t.set_conformance_source(env.a.TRAILS_DB, key, "aps")
    assert nexus(11, api_key=key).status_code == 201


def test_the_quota_is_per_utc_day_and_exact_under_concurrency(env):
    db, got = env.a.TRAILS_DB, []
    ts = [threading.Thread(target=lambda i=i: got.append(env.t.take_anchor_quota(db, f"c{i % 4}", 10, 5, now=86400 * 9))) for i in range(24)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert got.count(None) == 10
    assert env.t.take_anchor_quota(db, "c0", 10, 5, now=86400 * 10) is None


def test_over_the_limit_external_trail_gives_no_karma_and_can_be_retried(env, monkeypatch):
    key = env.t.create_payg_account(env.a.TRAILS_DB, "worker")
    monkeypatch.setattr(env.t, "RATE_LIMIT_DEFAULT", 1)
    body = [{"api_key": key, "action_ref": hashlib.sha256(bytes([n])).hexdigest()} for n in range(2)]
    real = lambda: env.sql("SELECT total_karma_real r FROM wisdom WHERE entity_id='worker'")[0]["r"]
    assert env.post("/external/trail", body[0]).status_code == 201
    before = real()
    assert env.post("/external/trail", body[1]).status_code == 429 and real() == before
    monkeypatch.setattr(env.t, "RATE_LIMIT_DEFAULT", 5)
    assert env.post("/external/trail", body[1]).status_code == 201 and real() > before
    assert env.post("/external/trail", body[1]).status_code == 409
