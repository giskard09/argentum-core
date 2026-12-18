"""The marks gate of POST /action/{id}/attest must not be satisfied by another id's marks.

attester_id is request input. Interpolated raw into /marks/{attester_id}, 'sybil-1/../holder'
was asked to marks as /marks/holder and inherited its marks, so invented ids passed the gate
(and the 5-per-day limit, which is per id) until an action reached 'verified'.
Marks is simulated in process with httpx.MockTransport; nothing is sent.
"""
import asyncio
import os
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

HOLDER = "holder"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    for m in [m for m in list(sys.modules) if m == "argentum"]:
        del sys.modules[m]
    import argentum
    argentum.DB_PATH = tmp_path / "argentum.db"
    argentum.init_db()
    asked = []

    def handler(req: httpx.Request):
        asked.append(req.url.path)
        if req.url.path == f"/marks/{HOLDER}":
            return httpx.Response(200, json={"marks": [{"id": 1}]})
        return httpx.Response(404, json={})

    real = httpx.AsyncClient
    monkeypatch.setattr(argentum.httpx, "AsyncClient",
                        lambda *a, **k: real(transport=httpx.MockTransport(handler),
                                             **{x: y for x, y in k.items() if x != "transport"}))
    monkeypatch.setattr(argentum, "GENESIS_ATTESTORS", set())
    return argentum, TestClient(argentum.app), asked


def _submit(client):
    r = client.post("/action/submit", json={"entity_id": "author", "entity_name": "author",
                                            "entity_type": "agent", "action_type": "HELP", "description": "d"})
    assert r.status_code == 200
    return r.json()["action_id"]


def _status(argentum, action_id):
    return argentum.get_db().execute("SELECT status FROM actions WHERE id = ?", (action_id,)).fetchone()["status"]


@pytest.mark.parametrize("template", ["sybil-{i}/../" + HOLDER, "sybil-{i}?x=1/../" + HOLDER, HOLDER + "?{i}", HOLDER + "#{i}"])
def test_invented_ids_do_not_inherit_a_holders_marks(env, template):
    argentum, client, asked = env
    action_id = _submit(client)
    codes = [client.post(f"/action/{action_id}/attest", json={"attester_id": template.format(i=i), "attester_name": "x"}).status_code
             for i in range(12)]
    assert codes == [403] * 12
    assert _status(argentum, action_id) == "pending"
    assert f"/marks/{HOLDER}" not in asked


def test_dot_segments_count_zero_and_ask_nothing(env):
    argentum, _client, asked = env
    assert asyncio.run(argentum.get_attester_mark_count("..")) == 0
    assert asyncio.run(argentum.get_attester_mark_count(".")) == 0
    assert asked == []


def test_a_real_holder_still_attests(env):
    argentum, client, _asked = env
    action_id = _submit(client)
    r = client.post(f"/action/{action_id}/attest", json={"attester_id": HOLDER, "attester_name": "holder"})
    assert r.status_code == 200
