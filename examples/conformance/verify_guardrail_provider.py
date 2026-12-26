#!/usr/bin/env python3
"""Offline verifier for guardrail-provider-v1.fixture.json (stdlib only).

Checks the argument and authorization_ref bindings of the trail described in
docs/spec/action-ref.md. Exit 0 only if every case below scores as declared.

Not checked here: the decision time window and the live policy snapshot
(verifier_precedence steps 3 and 5, and so the reason codes of NEG-4). The
fixture states no window and carries no live policy to compare against. A decision record
without `outcome` is read as `allow` (POS-1 has none), and the arguments of POS-1 are not
checked.

Limit: `revised` is declared by whoever writes the pre-execution record. A
record that sets it passes; this does not show the revision was authorized.
"""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from jcs import jcs_bytes  # noqa: E402

FIXTURE = HERE / "guardrail-provider-v1.fixture.json"


def digest(obj) -> str:
    return hashlib.sha256(jcs_bytes(obj)).hexdigest()


def check_trail(action_ref, pre, receipt, proposed_args, dispatched_args):
    """First failing check of the trail, or None. action_ref is recomputed by the caller from the intent tuple."""
    if pre["action_ref"] != action_ref or receipt["action_ref"] != action_ref:
        return "action_ref_mismatch"
    original, effective = pre["original_args_digest"], pre["effective_args_digest"]
    if pre.get("revised") is True and original == effective:
        return "args_revision_unauditable"
    if original != digest(proposed_args) or effective != digest(dispatched_args):
        return "argument_digest_mismatch"
    if original != effective and pre.get("revised") is not True:
        return "argument_digest_mismatch"
    if pre["authorization_ref"] != receipt["authorization_ref"]:
        return "authorization_ref_mismatch"
    return None


def check_binding(action_ref, receipt, decisions):
    """Receipt that carries decision_binding_ref, resolved against {ref: decision record}."""
    ref = receipt.get("decision_binding_ref")
    if ref is None:
        return "missing_decision_binding_ref"
    decision = decisions[ref]
    if decision["action_ref"] != receipt["action_ref"] or receipt["action_ref"] != action_ref:
        return "action_ref_mismatch"
    if decision.get("outcome", "allow") != "allow":
        return "decision_outcome_not_allow"
    return None


def auth_preimage(record):
    return {k: record[k] for k in ("action_ref", "authorized_scope", "decision_ts", "policy_id")}


def results(fx):
    """[(case id, expected reason code, got)]"""
    pos = fx["positive_path"]
    action_ref = digest(pos["step_1_action_ref"]["preimage"])
    args = pos["step_2_args_digests"]
    proposed, dispatched = args["original_args"], args["effective_args"]
    pre = pos["step_3_pre_execution_record"]["record"]
    receipt = pos["step_4_receipt"]["record"]
    neg = {c["id"]: c for c in fx["negative_cases"]}
    out = [("positive_path", None, check_trail(action_ref, pre, receipt, proposed, dispatched))]
    out.append(("positive_path/authorization_ref", receipt["authorization_ref"],
                digest(pos["step_2b_authorization_ref"]["preimage"])))

    out.append(("NEG-1", "action_ref_mismatch", check_trail(
        action_ref, dict(pre, action_ref=neg["NEG-1"]["wrong_action_ref"]), receipt, proposed, dispatched)))
    out.append(("NEG-2", "args_revision_unauditable", check_trail(
        action_ref, neg["NEG-2"]["wrong_pre_execution_record"], receipt, proposed, dispatched)))
    out.append(("NEG-3", "action_ref_mismatch", check_trail(
        action_ref, pre, dict(receipt, action_ref=neg["NEG-3"]["wrong_receipt_action_ref"]), proposed, dispatched)))
    out.append(("NEG-4/ref_only", "authorization_ref_mismatch", check_trail(
        action_ref, pre, neg["NEG-4"]["wrong_receipt_record"], proposed, dispatched)))

    # NEG-5: changed after approval. Both places the change can show up.
    n5 = neg["NEG-5"]
    ar5 = digest(n5["intent_tuple"])
    approved, attempted = n5["approved_args"], n5["attempted_effective_args"]
    rec5 = {"action_ref": ar5, "authorization_ref": n5["authorization_ref"]}
    early = dict(rec5, original_args_digest=digest(approved), effective_args_digest=digest(attempted))
    out.append(("NEG-5/before_pre_execution_record", "argument_digest_mismatch",
                check_trail(ar5, early, rec5, approved, attempted)))
    late = dict(rec5, original_args_digest=digest(approved), effective_args_digest=digest(approved))
    out.append(("NEG-5/after_pre_execution_record", "argument_digest_mismatch",
                check_trail(ar5, late, rec5, approved, attempted)))

    pos1 = fx["positive_cases"][0]
    allow = pos1["referenced_decision_preimage"]
    allow_ref = digest(auth_preimage(allow))
    out.append(("POS-1", None, check_binding(action_ref, pos1["receipt"], {allow_ref: allow})))
    out.append(("NEG-6", "missing_decision_binding_ref", check_binding(action_ref, neg["NEG-6"]["receipt"], {})))
    block = neg["NEG-7"]["pre_execution_decision_record"]
    out.append(("NEG-7", "decision_outcome_not_allow", check_binding(
        action_ref, neg["NEG-7"]["terminal_receipt"], {digest(auth_preimage(block)): block})))
    other = neg["NEG-8"]["referenced_decision_preimage"]
    out.append(("NEG-8", "action_ref_mismatch", check_binding(
        action_ref, neg["NEG-8"]["receipt"], {digest(auth_preimage(other)): other})))
    return out


def main() -> int:
    rows = results(json.loads(FIXTURE.read_text(encoding="utf-8")))
    bad = 0
    for case, expected, got in rows:
        ok = expected == got
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'} {case}: expected={expected} got={got}")
    print(f"{len(rows) - bad}/{len(rows)}")
    return 1 if bad or not rows else 0


if __name__ == "__main__":
    sys.exit(main())
