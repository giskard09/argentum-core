"""The guardrail-provider-v1 fixture, scored by its offline verifier."""
import importlib.util
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "examples", "conformance", "verify_guardrail_provider.py")
spec = importlib.util.spec_from_file_location("verify_guardrail_provider", PATH)
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


def test_every_case_scores_as_declared():
    assert v.main() == 0


@pytest.mark.parametrize("revised,expected", [(False, "argument_digest_mismatch"), (True, None)])
def test_change_before_pre_execution_record(revised, expected):
    """True -> None pins the limit: a declared revision is accepted, not proven authorized."""
    approved, altered = {"cap": "120", "seller": "s1"}, {"cap": "120", "seller": "s2"}
    pre = {"action_ref": "a", "authorization_ref": "z", "revised": revised,
           "original_args_digest": v.digest(approved), "effective_args_digest": v.digest(altered)}
    receipt = {"action_ref": "a", "authorization_ref": "z"}
    assert v.check_trail("a", pre, receipt, approved, altered) == expected


def test_allow_and_block_decisions_share_a_ref():
    """authorization_ref does not cover the outcome: the fixture's allow and block decisions hash alike."""
    with open(v.FIXTURE, encoding="utf-8") as fh:
        fx = json.load(fh)
    allow = fx["positive_cases"][0]["referenced_decision_preimage"]
    block = next(c for c in fx["negative_cases"] if c["id"] == "NEG-7")["pre_execution_decision_record"]
    assert v.digest(v.auth_preimage(allow)) == v.digest(v.auth_preimage(block))
