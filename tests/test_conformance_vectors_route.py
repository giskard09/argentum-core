"""/.well-known/conformance-vectors.json must answer 200 with the committed export.

The export carries one integer outside +/-(2^53-1) on purpose (the delegation-chain-ref
vector whose point is that the chain cannot be canonicalized). jcs.py refuses such an
integer, so a route that re-encoded the file with jcs_bytes() raised ValueError and the
endpoint returned HTTP 500 (seen on the VPS after the export reached 75 sets).

The route serves JCS bytes EXCEPT that integer, which is emitted literally. These tests pin
exactly that, and do not claim the body as a whole is JCS:
  - 200, and the body parses to the same document as the file, exact integer included;
  - every set that has no out-of-profile integer is, byte for byte, what jcs.py emits for it;
  - the set that has one differs from jcs.py's output only at that integer token;
  - jcs.py still refuses the integer (it is not changed by this fix).
"""
import json
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import jcs  # noqa: E402

FILE = ROOT / "examples" / "conformance" / "conformance-vectors.json"
BIG = 9007199254740993


def _client(tmp_path):
    for mod in [m for m in list(sys.modules) if m == "argentum"]:
        del sys.modules[mod]
    import argentum  # noqa: WPS433
    argentum.DB_PATH = tmp_path / "argentum.db"
    argentum.init_db()
    return TestClient(argentum.app)


def _has_oop_int(o):
    if isinstance(o, bool):
        return False
    if isinstance(o, int):
        return abs(o) > 2**53 - 1
    if isinstance(o, dict):
        return any(_has_oop_int(v) for v in o.values())
    if isinstance(o, list):
        return any(_has_oop_int(v) for v in o)
    return False


def _set_slices(body: str) -> dict:
    """Byte-exact slice of each entry of the top-level "sets" object in the served body."""
    dec = json.JSONDecoder()
    i = body.index('"sets":{') + len('"sets":{')
    out = {}
    while body[i] != "}":
        key, i = dec.raw_decode(body, i)
        assert body[i] == ":"
        start = i + 1
        _, i = dec.raw_decode(body, start)
        out[key] = body[start:i]
        if body[i] == ",":
            i += 1
    return out


@pytest.fixture()
def served(tmp_path):
    r = _client(tmp_path).get("/.well-known/conformance-vectors.json")
    return r


def test_returns_200_json(served):
    assert served.status_code == 200
    assert served.headers["content-type"].startswith("application/json")


def test_body_parses_to_the_committed_file_with_the_exact_integer(served):
    from_file = json.loads(FILE.read_text())
    assert json.loads(served.content) == from_file
    assert str(BIG) in json.dumps(from_file) and str(BIG).encode() in served.content


def test_jcs_py_still_refuses_the_integer():
    with pytest.raises(ValueError):
        jcs.jcs_bytes({"n": BIG})


def test_sets_without_the_integer_are_byte_for_byte_jcs(served):
    doc = json.loads(FILE.read_text())
    slices = _set_slices(served.content.decode())
    assert set(slices) == set(doc["sets"])
    checked = 0
    for name, st in doc["sets"].items():
        if _has_oop_int(st):
            continue
        assert slices[name].encode() == jcs.jcs_bytes(st, ensure_ascii=False), name
        checked += 1
    assert checked == len(doc["sets"]) - 1


def test_the_set_with_the_integer_differs_from_jcs_only_at_that_token(served):
    doc = json.loads(FILE.read_text())
    slices = _set_slices(served.content.decode())
    oop = [n for n, st in doc["sets"].items() if _has_oop_int(st)]
    assert oop == ["delegation-chain-ref"]

    def _round(o):  # the same set with the integer rounded to the double jcs.py would need
        if isinstance(o, bool):
            return o
        if isinstance(o, int) and abs(o) > 2**53 - 1:
            return float(o)
        if isinstance(o, dict):
            return {k: _round(v) for k, v in o.items()}
        if isinstance(o, list):
            return [_round(v) for v in o]
        return o

    rounded = jcs.jcs_bytes(_round(doc["sets"]["delegation-chain-ref"]), ensure_ascii=False).decode()
    served_set = slices["delegation-chain-ref"]
    norm = lambda t: t.replace("9007199254740993", "N").replace("9007199254740992", "N")  # noqa: E731
    assert norm(served_set) == norm(rounded)
    # and the literal integer really is in the served set as a number token
    assert '"n":9007199254740993' in served_set


def test_contract_states_the_exception(served):
    note = json.loads(served.content)["contract"]["canonicalization"]["served_bytes_exception"]
    assert "outside +/-(2^53-1)" in note and "emitted literally" in note
