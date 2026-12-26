"""enforce_7_5: the revoked delegation itself and both revocation target fields."""

import importlib.util
import sys
from pathlib import Path

import pytest

HERE = (Path(__file__).resolve().parents[1]
        / "examples/conformance/delegation-chain-ref/revoked-ancestor")


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Several conformance sets ship a module called "verify": bind this one only
# while verify_enforcement is imported, then put back whatever was there.
_previous = sys.modules.get("verify")
sys.modules["verify"] = _load("revoked_ancestor_verify", "verify.py")
try:
    enforce_7_5 = _load("revoked_ancestor_enforcement", "verify_enforcement.py").enforce_7_5
finally:
    if _previous is None:
        del sys.modules["verify"]
    else:
        sys.modules["verify"] = _previous

FIELDS = ("revoked_delegation_ref", "revoked_action_ref")
NAMES = ("user", "a", "b", "c")


def chain(depth):
    return {"hops": [{"delegator": NAMES[i], "delegatee": NAMES[i + 1], "delegation_ref": f"ref-{i}"}
                     for i in range(depth)]}


def revocation(field, target):
    return {"version": "revocation-ref-v1", field: target}


@pytest.mark.parametrize("field", FIELDS)
def test_revoked_delegatee_cannot_act(field):
    ok, failures = enforce_7_5(chain(2), [revocation(field, "ref-1")])
    assert not ok
    assert failures[0].startswith("leaf_action_under_revoked_delegation")


@pytest.mark.parametrize("field", FIELDS)
def test_descendant_of_revoked_hop_cannot_act(field):
    ok, failures = enforce_7_5(chain(3), [revocation(field, "ref-1")])
    assert not ok
    assert failures[0].startswith("descendant_of_revoked_ancestor")


@pytest.mark.parametrize("field", FIELDS)
def test_delegator_keeps_its_own_authority(field):
    assert enforce_7_5(chain(1), [revocation(field, "ref-1")]) == (True, [])


def test_other_version_is_ignored():
    other = {"version": "other", "revoked_delegation_ref": "ref-0"}
    assert enforce_7_5(chain(1), [other]) == (True, [])
