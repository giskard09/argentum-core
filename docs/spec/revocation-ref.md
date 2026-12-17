# revocation-ref-v1 — Specification

**Stable tag:** `revocation-ref-v1.0`  
**Status:** stable  
**Canonical fixture:** [`examples/conformance/revocation-ref-v1.fixture.json`](../../examples/conformance/revocation-ref-v1.fixture.json)

---

## What is revocation-ref

`revocation_ref` is a SHA-256 hex pointer to a revocation artifact — a structured document that records when and why a prior authorization became invalid.

**What it enables:** a Mycelium verifier who holds both a delegation artifact and a revocation artifact can establish the window during which an agent held valid authority, from the times each artifact declares and, where present, external receipts or anchors, each of which bounds only what it covers (see below). A trail record with `revocation_ref` is the tamper-evident record of an invalidation event — it does not delete the prior `delegation_ref`, it appends a new record that asserts the prior one is no longer in force.

**The dual-timestamp connection:** `revocation_check_at_ms` in [`action-ref.md`](./action-ref.md) records the last non-revocation check performed before execution. `revocation_ref` records the revocation event itself. Together they narrow the audit gap: `revocation_check_at_ms` records the issuer's claim that "it was valid when I checked"; `revocation_ref` records the revoker's claimed time of invalidation (`revoked_at`). The hash makes that claim tamper-evident, but does not independently establish when the revocation took effect.

**What an anchor bounds:** an anchor over `revocation_ref` shows that the artifact's content had been composed by the anchor time. It does not show that the revocation had been issued or had taken effect by then, because the whole preimage, `revoked_at` included, can be composed in advance. To bound issuance from above, the anchor has to cover evidence of issuance, such as the signed bytes: a hash over bytes that include the signature cannot be computed before the signature exists (as applied by altrudev in [agent-evidence-vectors#352](https://github.com/probityai/agent-evidence-vectors/issues/352#issuecomment-7818730357), 17 December 2026). That bounds when the artifact was signed, not when it reached a verifier or took effect. This spec defines no signature for the revocation artifact.

**The authority gap:** `revocation_check_at_ms` proves a check happened, not what it was checked against. A receipt can carry a fresh check timestamp while consulting a stale or compromised revocation source — same appearance of compliance, no real guarantee. `revocation_authority_ref` (also in [`action-ref.md`](./action-ref.md#updated-canonical-receipt-envelope--v10-with-optional-rotation-fields)) binds the check to a specific, independently identifiable authority (`permissionless-registry` | `private-endpoint` | `third-party-oracle`). Together with `revocation_check_at_ms`, it answers "checked when, against what" instead of just "checked when."

**What it does not do:** `revocation_ref` does not retroactively invalidate COMMITTED trail records. A COMMITTED record with a prior `delegation_ref` that was later revoked is still a valid historical record of what happened. The revocation applies to future use of that delegation, not to the past action.

---

## Derivation

`revocation_ref` is `SHA-256(JCS(revocation_artifact))` where:

- **JCS** is RFC 8785 canonical JSON: object keys sorted recursively by UTF-16 code units (§3.2.3), no whitespace, literal UTF-8 — **not** `json.dumps(sort_keys=True)`, which sorts by code point and diverges for keys outside the BMP. Reference implementation: [`jcs.py`](../../jcs.py)
- **SHA-256** lowercase hex
- `revocation_artifact` must contain at minimum: `revoker`, `revoked_at`, `reason`, `scope`, `version`, and at least one of `revoked_action_ref` or `revoked_delegation_ref` (see ["`revoked_delegation_ref` (additive, optional)"](#revoked_delegation_ref-additive-optional) below) — an artifact with neither has nothing for a verifier to link the revocation event to.

```python
import hashlib, json

def jcs(obj):
    # RFC 8785 §3.2.3: object keys sorted recursively by UTF-16 code units.
    # Not json.dumps(sort_keys=True): that sorts by code point and diverges
    # from RFC 8785 for keys outside the BMP. Floats additionally need
    # ECMA-262 Number::toString formatting -- see jcs.py.
    def canon(o):
        if isinstance(o, dict):
            return {k: canon(o[k]) for k in sorted(o, key=lambda k: k.encode("utf-16-be", "surrogatepass"))}
        if isinstance(o, list):
            return [canon(v) for v in o]
        return o
    return json.dumps(canon(obj), separators=(',', ':'), ensure_ascii=False)

revocation_artifact = {
    "reason":             "credential_expired",
    "revocation_key":     "rev_a9f3b1c2d4e5",
    "revoked_action_ref": "584bc79bb11ce3af5058b3da84d03f85e4aa464a175bd4f913aeb82a22cef60f",
    "revoked_at":         "2026-05-24T11:00:00.000Z",
    "revoker":            "giskard-self",
    "scope":              "mycelium:payment",
    "version":            "revocation-ref-v1",
}
revocation_ref = hashlib.sha256(jcs(revocation_artifact).encode()).hexdigest()
# 50cb4f3d564763cd11dde45950ef8298e92f468070a27f125dfd658d45d5eca5
```

---

## Invariants

**1. envelope-only — does not enter action_ref preimage**

`revocation_ref` is carried in the trail envelope of the revocation action. It never enters the four-field preimage. The revocation action itself has its own `action_ref` derived from its own preimage.

**2. revocation is append-only**

Revocation does not mutate the original trail record. It creates a new trail record with `action_type: authorization.revoke` that carries `revocation_ref`. The original record remains intact with its original `delegation_ref`.

**3. revoked_action_ref, when present, links back to the delegation**

When present, the `revoked_action_ref` field inside the revocation artifact references the `action_ref` of the trail record that used the now-revoked delegation. Because `revoked_action_ref` enters the artifact's hash, the link from the revocation to that action is fixed by `revocation_ref`.

The link from that action to the delegation is not. `delegation_ref` is carried in the trail envelope and does not enter the action preimage ([`delegation-ref.md`](./delegation-ref.md), invariant 1), so `action_ref` alone does not say which delegation the action used. To walk delegation → action → revocation, a verifier needs more than the hashes:

- the trail record of the action, carrying both `action_ref` and `delegation_ref`;
- evidence that this record was committed, and when, from something the producer does not control (for example, inclusion in a log the producer cannot rewrite);
- the delegation artifact, recomputed to that `delegation_ref`;
- a matching `scope` between the delegation artifact and the action preimage ([`delegation-ref.md`](./delegation-ref.md), invariant 3, SHOULD).

Without these, the action → delegation step stays an unresolved reference. A revocation artifact that names the delegation directly with `revoked_delegation_ref` avoids this indirection. An artifact carrying only `revoked_delegation_ref` (see ["`revoked_delegation_ref` (additive, optional)"](#revoked_delegation_ref-additive-optional) below) has no `revoked_action_ref` for this invariant to check.

**4. reason is informational, not normative**

The `reason` field is part of the artifact and enters the hash. Its value is implementer-defined. Mycelium does not validate it.

**5. revocation_key scopes uniqueness**

The `revocation_key` is client-generated to ensure uniqueness of the revocation artifact. Without it, two identical revocations (same revoker, same target, same timestamp) would produce the same `revocation_ref`, making it impossible to distinguish independent revocation events.

---

## What `revoker` identifies

`revoker` identifies the party that declares the withdrawal of the authority (the declarant). It is a declared identity: it does not establish that this party produced the artifact (attribution, which needs a signature or other evidence) nor that it had the right to revoke (standing). It may or may not equal the `agent_id` of the revocation action's preimage in the trail. Like every member, `revoker` enters the hash, so `revocation_ref` fixes what was declared, not that the declaration is true.

In the vectors under [`examples/conformance/delegation-chain-ref/`](../../examples/conformance/delegation-chain-ref/) that carry a revocation (`mid-hop-revocation/`, `revoked-ancestor/`), `revoker` is the `delegator` of the revoked hop; in `mid-hop-revocation/` it is also the `agent_id` of the revocation action. That is one case of the rule above, not a requirement.

---

## `revoked_delegation_ref` (additive, optional)

`revoked_action_ref` (invariant 3) links a revocation artifact to a trail action's `action_ref` — the action that *consumed* a delegation. It has no field for revoking a delegation hop directly: a grant that was never consumed by any action, or an ancestor hop inside a [`delegation_chain_ref`](./delegation-chain-ref.md) that carries no `action_ref` of its own.

`revoked_delegation_ref` closes that gap: a revocation artifact MAY carry `revoked_delegation_ref` — a SHA-256 hex pointer to the `delegation_ref` of the hop being revoked (per [`delegation-ref.md`](./delegation-ref.md)) — instead of, or alongside, `revoked_action_ref`.

- **Optional and additive.** A revocation artifact without `revoked_delegation_ref` conforms exactly as before this field was defined. Existing artifacts that do not carry the field retain their `revocation_ref` digests; an artifact that includes it hashes it like any other member.
- **Distinct target from `revoked_action_ref`, never interchangeable.** `revoked_action_ref` points at an `action_ref` — the hash of a four-field action preimage (`action_type`, `agent_id`, `scope`, `timestamp`, per [`action-ref.md`](./action-ref.md)). `revoked_delegation_ref` points at a `delegation_ref` — the hash of a delegation grant artifact. These hash two different document shapes; a verifier MUST NOT compare one against the other or treat a match/mismatch between them as meaningful.
- **At least one target MUST be present.** A revocation artifact MUST carry `revoked_action_ref`, `revoked_delegation_ref`, or both (see the Derivation section above) — an artifact with neither has nothing for a verifier to link the revocation event to.
- **Does not add a check to `delegation_chain_ref`'s invariants.** As stated in [`delegation-chain-ref.md`](./delegation-chain-ref.md#what-is-delegation-chain-ref) ("What it does not do"), `delegation_chain_ref`'s structural invariants make no reference to `revocation_ref` or either target field. `revoked_delegation_ref` gives a verifier that *does* want to cross-reference revocation state against a chain's hops a well-defined field to resolve — it does not, by itself, make the reference chain verifier perform that cross-reference.

---

## Trail record for a revocation event

A revocation is itself a trail action:

```json
{
  "packet_version":  "1.0",
  "action_ref":      "<sha256 hex — action_ref of the revocation action>",
  "revocation_ref":  "<sha256 hex — derived from revocation_artifact>",
  "hash_algo":       "sha256",
  "preimage_format": "jcs-rfc8785-v1",
  "preimage": {
    "action_type": "authorization.revoke",
    "agent_id":    "giskard-self",
    "scope":       "mycelium:payment",
    "timestamp":   "2026-05-24T11:00:00.000Z"
  }
}
```

---

## Cross-references

- `action_ref` derivation + `revocation_check_at_ms`: [`docs/spec/action-ref.md`](./action-ref.md)
- `delegation_ref` (what is being revoked): [`docs/spec/delegation-ref.md`](./delegation-ref.md)
- `idempotency_ref`: [`docs/spec/idempotency-ref.md`](./idempotency-ref.md)
- TrailRecord schema: [`docs/MYCELIUM_TRAILS_REFERENCE.md`](../MYCELIUM_TRAILS_REFERENCE.md)
