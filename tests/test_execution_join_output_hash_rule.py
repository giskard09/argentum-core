"""execution-join-ref-v1.4: output_hash_rule is optional and additive.

- Every existing vector still verifies exactly as declared, so no published
  result_id or verdict moved.
- A result_id preimage without output_hash_rule hashes as before (the
  positive vector's result_id is the hash of its preimage as published).
- When present, output_hash_rule enters the result_id hash: a record that
  adds the field and recomputes result_id verifies; one that adds it but keeps
  the old result_id fails canonical_envelope.
- The verifier needs no change to accept the field.
"""

import copy
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "examples" / "conformance" / "execution-join-ref"
SPEC = ROOT / "docs" / "spec" / "execution-join-ref-v1.md"


def _load_verify():
    spec = importlib.util.spec_from_file_location("ejr_verify_ohr", DIR / "verify.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


V = _load_verify()
VECTORS = json.loads((DIR / "vectors.json").read_text(encoding="utf-8"))["vectors"]


def _positive():
    return next(v for v in VECTORS if v["id"] == "execution-join-positive-001")


def test_existing_vectors_unchanged():
    for vec in VECTORS:
        conforms, failures, computed = V.verify_vector(vec)
        if vec["expected"] == "PASS":
            assert conforms, (vec["id"], failures)
        else:
            assert not conforms and V._expected_reason_confirmed(vec, computed, failures), vec["id"]


def test_result_id_without_rule_hashes_as_before():
    vec = _positive()
    pre = vec["preimages"]["result_id"]
    assert "output_hash_rule" not in pre
    assert V.recompute(pre) == vec["envelope"]["result_id"]


def test_rule_enters_hash_when_present():
    vec = copy.deepcopy(_positive())
    vec["preimages"]["result_id"]["output_hash_rule"] = "jcs-rfc8785"
    new_rid = V.recompute(vec["preimages"]["result_id"])
    assert new_rid != vec["envelope"]["result_id"]

    stale = copy.deepcopy(vec)
    conforms, failures, computed = V.verify_vector(stale)
    assert computed.get("canonical_envelope") is False, failures

    vec["envelope"]["result_id"] = new_rid
    for ref in ("proof_ref", "post_commit_ref"):
        assert vec["preimages"].get(ref, {}).get("result_id") is None
    conforms, failures, computed = V.verify_vector(vec)
    assert conforms, failures
    assert computed.get("canonical_envelope") is True


def test_explicit_raw_bytes_is_a_different_but_valid_result_id():
    vec = copy.deepcopy(_positive())
    vec["preimages"]["result_id"]["output_hash_rule"] = "raw-bytes"
    vec["envelope"]["result_id"] = V.recompute(vec["preimages"]["result_id"])
    assert vec["envelope"]["result_id"] != _positive()["envelope"]["result_id"]
    conforms, failures, _ = V.verify_vector(vec)
    assert conforms, failures


def test_spec_states_the_rule():
    text = SPEC.read_text(encoding="utf-8")
    assert "**Version:** 1.5" in text
    assert "**v1.4 (2026-12-06, additive):**" in text
    assert '"output_hash_rule": "<string, optional, v1.4>"' in text
    for value in ("`raw-bytes`", "`jcs-rfc8785`"):
        assert value in text


def test_join_action_ref_is_not_claimed_as_action_ref_v1():
    """v1.5: the join's action_ref has its own preimage (actor_id, input_hash,
    scope, ts_ms), so the spec must not call it the action-ref-v1 value."""
    text = SPEC.read_text(encoding="utf-8")
    assert "**Version:** 1.5" in text
    assert "is the same\n`action_ref` used in `action-ref-v1`" not in text
    assert "action_ref is the same primitive" not in text
    assert "it is not the `action_ref` of `action-ref-v1`" in text
