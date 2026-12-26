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

NAMES = ("user", "a", "b", "c")
# How a revocation can name hop 1 or hop 0, and what the caller must supply.
FIELDS = ("revoked_delegation_ref", "revoked_action_ref")


def chain(depth):
    return {"hops": [{"delegator": NAMES[i], "delegatee": NAMES[i + 1], "delegation_ref": f"ref-{i}"}
                     for i in range(depth)]}


def enforce(depth, field, hop_ref, version="revocation-ref-v1"):
    if field == "revoked_delegation_ref":
        return enforce_7_5(chain(depth), [{"version": version, field: hop_ref}])
    revocation = {"version": version, field: f"action-under-{hop_ref}"}
    return enforce_7_5(chain(depth), [revocation],
                       action_delegations={f"action-under-{hop_ref}": hop_ref})


@pytest.mark.parametrize("field", FIELDS)
def test_revoked_delegatee_cannot_act(field):
    ok, failures = enforce(2, field, "ref-1")
    assert not ok
    assert failures[0].startswith("leaf_action_under_revoked_delegation")


@pytest.mark.parametrize("field", FIELDS)
def test_descendant_of_revoked_hop_cannot_act(field):
    ok, failures = enforce(3, field, "ref-1")
    assert not ok
    assert failures[0].startswith("descendant_of_revoked_ancestor")


@pytest.mark.parametrize("field", FIELDS)
def test_delegator_keeps_its_own_authority(field):
    assert enforce(1, field, "ref-1") == (True, [])


@pytest.mark.parametrize("field", FIELDS)
def test_other_version_is_ignored(field):
    assert enforce(1, field, "ref-0", version="other") == (True, [])


def test_action_ref_without_its_delegation_is_refused_as_unresolved():
    stand_in = [{"version": "revocation-ref-v1", "revoked_action_ref": "ref-0"}]
    ok, failures = enforce_7_5(chain(1), stand_in)
    assert not ok
    assert [f.split(":")[0] for f in failures] == ["unresolved_revocation_target"]
    legacy = enforce_7_5(chain(1), stand_in, action_ref_as_delegation_ref=True)[1]
    assert [f.split(":")[0] for f in legacy] == ["leaf_action_under_revoked_delegation"]


def test_resolved_action_under_another_delegation_does_not_block():
    other = [{"version": "revocation-ref-v1", "revoked_action_ref": "action-x"}]
    assert enforce_7_5(chain(1), other, action_delegations={"action-x": "ref-9"}) == (True, [])


def test_unmapped_action_is_unresolved_even_with_an_off_chain_delegation_ref():
    both = [{"version": "revocation-ref-v1", "revoked_delegation_ref": "ref-9",
             "revoked_action_ref": "action-x"}]
    ok, failures = enforce_7_5(chain(1), both)
    assert not ok
    assert [f.split(":")[0] for f in failures] == ["unresolved_revocation_target"]


@pytest.mark.parametrize("delegation", [None, ""])
def test_action_mapped_to_no_delegation_is_unresolved(delegation):
    revocation = [{"version": "revocation-ref-v1", "revoked_action_ref": "action-x"}]
    ok, failures = enforce_7_5(chain(1), revocation, action_delegations={"action-x": delegation})
    assert not ok
    assert [f.split(":")[0] for f in failures] == ["unresolved_revocation_target"]


@pytest.mark.parametrize("extra", [{}, {"revoked_delegation_ref": None}, {"revoked_action_ref": ""}])
def test_revocation_without_a_target_is_refused(extra):
    ok, failures = enforce_7_5(chain(1), [{"version": "revocation-ref-v1", **extra}])
    assert not ok
    assert all(f.startswith("unresolved_revocation_target") for f in failures)
