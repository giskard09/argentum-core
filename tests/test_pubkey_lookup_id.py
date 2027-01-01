"""The id whose key is looked up is the id that signed: it cannot reach another id's key. Nothing leaves the process."""
import pytest

import agent_signing


@pytest.fixture()
def asked(monkeypatch):
    urls = []

    class Found:
        status_code = 200

        def json(self):
            return {"pub_key": "k"}

    monkeypatch.setattr(agent_signing.httpx, "get", lambda url, **kw: urls.append(url) or Found())
    return urls


LOOKUPS = [agent_signing._fetch_pubkey, lambda a: agent_signing._fetch_pubkey_at(a, 1)]


@pytest.mark.parametrize("lookup", LOOKUPS)
@pytest.mark.parametrize("agent_id, segment", [("alice", "alice"), ("did:x:alice", "did:x:alice"), ("alice#1", "alice%231"),
                                               ("alice?a=1", "alice%3Fa%3D1"), ("bob/../alice", "bob%2F..%2Falice")])
def test_the_id_is_one_path_segment(asked, lookup, agent_id, segment):
    lookup(agent_id)
    assert asked == [f"{agent_signing.MARKS_URL}/pubkey/{segment}"]


@pytest.mark.parametrize("lookup", LOOKUPS)
@pytest.mark.parametrize("agent_id", [".", ".."])
def test_a_dot_segment_has_no_key(asked, lookup, agent_id):
    assert lookup(agent_id) is None and asked == []
