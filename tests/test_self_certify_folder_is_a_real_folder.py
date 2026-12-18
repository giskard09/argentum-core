"""POST /payg/account/self-certify checks that examples/conformance/<folder> exists in argentum-core.

folder comes from the request. '.' and '..' are collapsed by the HTTP client, so the check ran on
examples/conformance or on examples, which always exist and have content, and the name was stored
as the account's conformance_source (karma weight 0.7 and no daily/monthly trail limit).
GitHub is simulated in process with httpx.MockTransport; nothing is sent.
"""
import os
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

TREE = {"examples", "examples/conformance", "examples/conformance/delegation-chain-ref"}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    for m in [m for m in list(sys.modules) if m == "argentum"]:
        del sys.modules[m]
    import argentum
    import mycelium_trails
    argentum.DB_PATH = tmp_path / "argentum.db"
    argentum.init_db()
    monkeypatch.setattr(argentum, "TRAILS_DB", str(tmp_path / "trails.db"))
    mycelium_trails.init_db(argentum.TRAILS_DB)
    asked = []

    def handler(req: httpx.Request):
        asked.append(req.url.path)
        p = req.url.path.removeprefix("/repos/giskard09/argentum-core/contents/")
        return httpx.Response(200, json=[{"name": "f"}]) if p in TREE else httpx.Response(404, json={})

    real = httpx.AsyncClient
    monkeypatch.setattr(argentum.httpx, "AsyncClient",
                        lambda *a, **k: real(transport=httpx.MockTransport(handler),
                                             **{x: y for x, y in k.items() if x != "transport"}))
    return argentum, mycelium_trails, TestClient(argentum.app), asked


def _certify(env, path, agent):
    argentum, trails, client, _ = env
    key = trails.create_payg_account(argentum.TRAILS_DB, agent)
    r = client.post("/payg/account/self-certify",
                    json={"api_key": key, "conformance_repo": "giskard09/argentum-core", "conformance_path": path})
    return r, trails.get_payg_account(argentum.TRAILS_DB, key)["conformance_source"]


@pytest.mark.parametrize("path", ["examples/conformance/./x", "examples/conformance/../x", "examples/conformance/.",
                                  "examples/conformance/..", "examples/conformance/mine/",
                                  "examples/conformance/delegation-chain-ref?ref=abc/x",
                                  "examples/conformance/delegation-chain-ref#frag/x"])
def test_folder_that_is_not_a_real_folder_is_not_certified(env, path):
    r, stored = _certify(env, path, "agent-" + str(abs(hash(path)) % 10**6))
    assert r.status_code == 422
    assert stored is None


def test_a_real_folder_still_certifies_and_the_url_is_that_folder(env):
    r, stored = _certify(env, "examples/conformance/delegation-chain-ref/", "agent-real")
    assert r.status_code == 200 and stored == "delegation-chain-ref"
    assert env[3][-1] == "/repos/giskard09/argentum-core/contents/examples/conformance/delegation-chain-ref"


def test_dot_folders_never_reach_github(env):
    _certify(env, "examples/conformance/./x", "agent-dot")
    _certify(env, "examples/conformance/../x", "agent-dotdot")
    assert env[3] == []
