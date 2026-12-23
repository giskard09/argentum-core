"""A conformance_source becomes active only through the admin route. GitHub is simulated in process; nothing is sent."""
import hashlib
import os
import sqlite3
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

FOLDER, OTHER, TOKEN = "delegation-chain-ref", "composition-ref", "test-token"
ADMIN = {"X-Admin-Token": TOKEN}


class Env:
    def __init__(self, argentum, trails):
        self.a, self.t, self.db, self.c = argentum, trails, argentum.TRAILS_DB, TestClient(argentum.app)
        self.folders = {FOLDER, OTHER}

    def account(self, agent):
        return self.t.create_payg_account(self.db, agent)

    def ask(self, key, folder=FOLDER):
        self.a._self_certify_last.clear()
        return self.c.post("/payg/account/self-certify", json={
            "api_key": key, "conformance_repo": "giskard09/argentum-core",
            "conformance_path": f"examples/conformance/{folder}/"})

    def admin(self, headers=ADMIN, **body):
        return self.c.post("/payg/account/conformance", json=body, headers=headers)

    def pending(self, headers=ADMIN):
        return self.c.get("/payg/conformance/requests", headers=headers)

    def source(self, key):
        return self.t.get_payg_account(self.db, key)["conformance_source"]

    def trail(self, key, n):
        return self.c.post("/external/trail", json={"api_key": key, "action_ref": hashlib.sha256(f"{key}{n}".encode()).hexdigest()})


@pytest.fixture()
def env(tmp_path, monkeypatch):
    sys.modules.pop("argentum", None)
    import argentum
    import mycelium_trails
    argentum.DB_PATH = tmp_path / "argentum.db"
    argentum.init_db()
    monkeypatch.setattr(argentum, "TRAILS_DB", str(tmp_path / "trails.db"))
    monkeypatch.setattr(argentum, "ADMIN_TOKEN", TOKEN)
    mycelium_trails.init_db(argentum.TRAILS_DB)
    e = Env(argentum, mycelium_trails)

    def handler(req):
        name = req.url.path.removeprefix("/repos/giskard09/argentum-core/contents/examples/conformance/")
        return httpx.Response(200, json=[{"name": "f"}]) if name in e.folders else httpx.Response(404, json={})

    real = httpx.AsyncClient
    monkeypatch.setattr(argentum.httpx, "AsyncClient",
                        lambda *a, **k: real(transport=httpx.MockTransport(handler), timeout=k.get("timeout")))
    return e


def test_a_request_does_not_activate_the_account(env):
    key = env.account("agent-real")
    r = env.ask(key)
    assert r.status_code == 202 and r.json()["status"] == "pending"
    assert not {"karma_weight", "trail_limit", "api_key", "ok"} & set(r.json())
    assert env.source(key) is None


def test_a_pending_account_gets_default_weight_and_normal_limits(env, monkeypatch):
    monkeypatch.setattr(env.t, "RATE_LIMIT_DEFAULT", 2)
    key = env.account("agent-real"); env.ask(key)
    got = [env.trail(key, n).json() for n in range(3)]
    assert {g["karma_delta"] for g in got} == {env.a.KARMA_DEFAULT_WEIGHT}
    assert [bool(g["mycelium_trail_id"]) for g in got] == [True, True, False]


def test_approval_activates_and_reports_what_external_trail_applies(env, monkeypatch):
    monkeypatch.setattr(env.t, "RATE_LIMIT_DEFAULT", 2)
    key = env.account("agent-real"); rid = env.ask(key).json()["request_id"]
    r = env.admin(request_id=rid)
    assert r.status_code == 200 and env.source(key) == FOLDER and "api_key" not in r.json()
    got = [env.trail(key, n).json() for n in range(3)]
    assert all(g["mycelium_trail_id"] for g in got) and r.json()["trail_limit"] == "unlimited"
    assert {g["karma_delta"] for g in got} == {r.json()["karma_weight"]} == {env.a.KARMA_PROVIDER_WEIGHT}
    assert {g["tier"] for g in got} == {r.json()["tier"]}
    assert env.pending().json()["total"] == 0
    assert env.admin(request_id=rid).status_code == 404


@pytest.mark.parametrize("headers", [{}, {"X-Admin-Token": ""}, {"X-Admin-Token": "wrong"}])
def test_admin_routes_need_the_token(env, headers):
    key = env.account("agent-real"); rid = env.ask(key).json()["request_id"]
    assert env.pending(headers).status_code == 401
    assert env.admin(headers, request_id=rid).status_code == 401
    assert env.admin(headers, api_key=key, source=FOLDER).status_code == 401
    assert env.source(key) is None


def test_admin_routes_stay_closed_when_no_token_is_configured(env, monkeypatch):
    monkeypatch.setattr(env.a, "ADMIN_TOKEN", "")
    assert env.pending({"X-Admin-Token": ""}).status_code == 401


def test_listing_shows_the_request_without_api_keys(env):
    keys = [env.account("agent-a"), env.account("agent-b")]
    for k in keys: env.ask(k)
    r = env.pending()
    assert [x["agent_id"] for x in r.json()["requests"]] == ["agent-a", "agent-b"]
    assert {x["folder"] for x in r.json()["requests"]} == {FOLDER}
    assert not any(k in r.text for k in keys)


def test_listing_flags_other_accounts_with_the_same_folder_or_agent_id(env):
    flags = ("others_active_same_folder", "others_pending_same_folder", "others_same_agent_id")
    a = env.account("author"); env.ask(a)
    assert [env.pending().json()["requests"][0][f] for f in flags] == [0, 0, 0]
    env.ask(env.account("author"))                                  # same declared agent_id, same folder
    env.admin(api_key=env.account("third"), source=FOLDER)          # folder already active elsewhere
    assert [[x[f] for f in flags] for x in env.pending().json()["requests"]] == [[1, 1, 1], [1, 1, 1]]


def test_a_full_list_neither_hides_a_request_nor_its_total(env):
    for n in range(200): env.t.request_conformance(env.db, env.account(f"a{n}"), FOLDER)
    rid = env.t.request_conformance(env.db, env.account("last"), OTHER)
    full = env.pending().json()
    assert (full["total"], full["returned"]) == (201, 200) and rid not in [x["request_id"] for x in full["requests"]]
    one = env.c.get("/payg/conformance/requests", params={"request_id": rid}, headers=ADMIN).json()
    assert one["total"] == 201 and [(x["request_id"], x["agent_id"]) for x in one["requests"]] == [(rid, "last")]


def test_repeating_keeps_one_request_and_changing_folder_changes_its_id(env):
    key = env.account("agent-real")
    first, again = env.ask(key).json()["request_id"], env.ask(key).json()["request_id"]
    assert first == again and env.pending().json()["total"] == 1
    changed = env.ask(key, OTHER).json()["request_id"]
    assert changed != first and env.pending().json()["total"] == 1
    assert env.admin(request_id=first).status_code == 404      # what was reviewed is no longer what is asked
    assert env.source(key) is None


def test_an_active_account_is_not_altered_by_a_new_request(env):
    key = env.account("agent-active"); env.admin(api_key=key, source=FOLDER)
    r = env.ask(key)
    assert r.status_code == 200 and r.json()["status"] == "active" and env.pending().json()["total"] == 0
    r = env.ask(key, OTHER)
    assert r.status_code == 202 and env.source(key) == FOLDER
    assert env.trail(key, 1).json()["karma_delta"] == env.a.KARMA_PROVIDER_WEIGHT


def test_reject_discards_the_request_and_leaves_the_account(env):
    key = env.account("agent-active"); env.admin(api_key=key, source=FOLDER)
    rid = env.ask(key, OTHER).json()["request_id"]
    assert env.admin(request_id=rid, reject=True).status_code == 200
    assert env.source(key) == FOLDER and env.pending().json()["total"] == 0


def test_approval_checks_the_folder_again(env):
    key = env.account("agent-real"); rid = env.ask(key).json()["request_id"]
    env.folders.clear()
    assert env.admin(request_id=rid).status_code == 422
    assert env.source(key) is None and env.pending().json()["total"] == 1


def test_direct_admin_source_must_be_a_tier_or_an_existing_folder(env):
    key = env.account("agent-real")
    for bad in ("no-such-folder", ".", "..", "a/b"):
        assert env.admin(api_key=key, source=bad).status_code == 422 and env.source(key) is None
    r = env.admin(api_key=key, source="APS")
    assert r.status_code == 200 and env.source(key) == "aps" and r.json()["karma_weight"] == env.a.CONFORMANCE_TIER["aps"]
    assert r.json()["tier"] == "conformance_verified" == env.trail(key, 1).json()["tier"]


@pytest.mark.parametrize("extra", [{}, {"source": ""}])
def test_reset_with_empty_source(env, extra):
    key = env.account("agent-real"); env.admin(api_key=key, source=FOLDER)
    r = env.admin(api_key=key, **extra)
    assert r.status_code == 200 and env.source(key) is None
    assert r.json()["karma_weight"] == env.a.KARMA_DEFAULT_WEIGHT and r.json()["trail_limit"] == "standard"


@pytest.mark.parametrize("body", [{}, {"request_id": "x", "api_key": "y"}, {"request_id": "x", "source": "aps"},
                                  {"api_key": "y", "reject": True}])
def test_ambiguous_admin_bodies_are_refused(env, body):
    assert env.admin(**body).status_code == 422


def test_unknown_account_or_request_is_404(env):
    assert env.admin(api_key="nope", source="aps").status_code == 404
    assert env.admin(request_id="nope").status_code == 404


def test_rotating_the_key_keeps_the_pending_request(env):
    key = env.account("agent-real"); rid = env.ask(key).json()["request_id"]
    new = env.t.rotate_payg_account(env.db, key)["api_key"]
    assert env.pending().json()["total"] == 1
    assert env.admin(request_id=rid).status_code == 200 and env.source(new) == FOLDER


def test_the_table_is_added_to_an_existing_wal_database_without_touching_accounts(env, tmp_path):
    db = str(tmp_path / "old.db"); env.t.init_db(db)
    key = env.t.create_payg_account(db, "agent-old"); env.t.set_conformance_source(db, key, FOLDER)
    c = sqlite3.connect(db); c.execute("DROP TABLE payg_conformance_requests"); c.commit()
    before = c.execute("SELECT * FROM payg_accounts").fetchall()
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    env.t.init_db(db); env.t.init_db(db)          # with another connection open, twice
    assert c.execute("SELECT * FROM payg_accounts").fetchall() == before
    assert env.t.list_conformance_requests(db) == []; c.close()
