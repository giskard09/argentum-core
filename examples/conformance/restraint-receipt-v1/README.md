# restraint-receipt-v1 — Conformance Surface

Conformance vectors for `restraint-receipt-v1`. A restraint receipt is the
verifiable record produced when an agent receives a deny or defer verdict.
Silence is not conformant — the accountability layer covers denied and deferred
actions with the same fidelity as executed ones.

## What the reference covers

`restraint_receipt_ref` is computed from the five fields in `docs/spec/restraint-receipt.md`:
`action_ref`, `decision_id`, `verdict`, `reason_code`, `timestamp_ms`. `audit_checkpoints` is an
optional envelope field outside the preimage (RR-ACCEPT-003). Changing it does not change the
reference, so the reference does not fix which verifier or which policy bundle produced the
decision. To check those claims a verifier needs something outside the receipt: the policy bundle
(RR-REJECT-005) or the decision record (RR-REJECT-006).

## Vector coverage

### Base vectors (RR-ACCEPT-001, RR-ACCEPT-002, RR-REJECT-001)

Cover the five required preimage fields (`action_ref`, `decision_id`,
`verdict`, `reason_code`, `timestamp_ms`). A receipt missing any field is
non-conformant.

### audit_checkpoints vectors (RR-ACCEPT-003 to RR-REJECT-006)

| Vector | Description |
|--------|-------------|
| RR-ACCEPT-003 | `audit_checkpoints` in the envelope; the reference recomputes from the five fields |
| RR-REJECT-004 | Rejected because `audit_checkpoints` declares a verifier surface the reference does not cover (see below) |
| RR-REJECT-005 | `policy_bundle` digest does not match the presented bundle |
| RR-REJECT-006 | `verifier_id` does not match the one in the decision record |

**Known inconsistency.** RR-REJECT-004 and RR-ACCEPT-003 have the same shape: `audit_checkpoints`
with `verifier_id` and `policy_bundle`, outside the preimage, and a reference computed from the five
fields. One is marked conformant and the other is not. The spec does not require rejecting that
shape. The vectors are left as published.

## Spec

`docs/spec/restraint-receipt.md`

## Verification

```
python3 verify.py
```

All vectors must pass. Output: `N/N passed`.
