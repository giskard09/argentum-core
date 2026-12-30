# execution-join-ref-v1

**Version:** 1.7

**v1.7 (2026-12-29, correction, some example digests change):** The spec has
required `canonicalization_profile_id` in the decision preimage since
2026-06-29, but the reference verifier accepted a decision without it, and
10 of the vectors omitted it. The verifier now reports
`UNSUPPORTED_CANONICAL_PROFILE` when the field is absent. Those vectors now
carry `jcs-rfc8785-v1`, so their `decision_id` values changed, and a new
vector `MISSING_CANONICAL_PROFILE` covers the absent field. No rule or
preimage shape changed.

| Previous `decision_id` | Current `decision_id` |
|---|---|
| `e84fbc5834ef…` | `06d8fdef5c7e…` |
| `8361ac05f898…` | `8b4c618688e5…` |
| `be2898bf6585…` | `fd9b2cfdcc8c…` |
| `99ceb0c244c1…` | `33d3fcdbfebc…` |
| `cf27fa37d7d4…` | `3df67416e64e…` |
| `562e43487d1e…` | `f79dc78616a8…` |
| `a11faeb239dc…` | `24fb2edfedfb…` |
| `102dfbd20cf1…` | `f5dda1e80d6c…` |

An execution join binds the outcome of a tool call back to the exact guardrail
decision that authorized it. Four identifiers form a chain; each is a
SHA-256(JCS(canonical preimage)) computed at the moment described, not at
record time.

**v1.6 (2026-12-29, correction, no digest changes):** Until this version
invariant 2 required `decision_id`'s preimage to include the original
`action_ref`, while invariant 6 requires a decision covering
`effective_action_ref` after a rewrite. A single envelope could not meet
both, so the reference verifier rejected an authorized rewrite. Invariant 2
now also accepts `effective_action_ref`, under the conditions it lists;
invariant 6 still requires a permit on the dispatched call, and for a rewritten
call now states the order already described under
`EFFECTIVE_CALL_REBINDING_FAILED`: the permit precedes the attempt. No existing digest, vector or
verdict changes. Found while checking the file-write profile proposed in
`probityai/agent-evidence-vectors#1099` against this spec.

**v1.5 (2026-12-07, correction, no digest changes):** Until this version
the Fields section and the "Relationship to existing primitives" note said
this spec's `action_ref` is "the same `action_ref` used in `action-ref-v1`".
It is not. The preimage this spec defines (`actor_id`, `input_hash`,
`scope`, `ts_ms`, `version: "execution-join-ref-v1"`) differs from the
four-field preimage of `action-ref-v1` (`agent_id`, `action_type`, `scope`,
`timestamp`), so the two digests differ for the same action. The field
keeps its name on the wire, and no existing `action_ref`, `decision_id`,
`attempt_id`, `result_id`, vector or verdict changes; the text now
describes it as the join's own identifier for the proposed action. This
spec does not carry or bind an `action-ref-v1` value, so a mapping between
the two specs should treat them as two identifiers. Reported in
`NOSAI-Federation/agent-governance-vocabulary#311` (comment 7499287464).

**v1.4 (2026-12-06, additive):** `output_hash` now says which bytes it is
computed over. Until this version the spec named the field but not its
input, so two emitters hashing the same logical result with different byte
rules (the stored bytes, or the JCS form of a JSON value) produced
different digests, and nothing in the record said which rule was used. A
field-level mapping between two such records needs the byte rule stated
(`google-agentic-commerce/AP2#290`, comment 7462753095). The default is now the exact bytes of the
result as stored or received; an emitter that hashes another form declares
it in a new optional field, `output_hash_rule`, which enters `result_id`'s
hash only when present. No existing `result_id`, vector or verdict changes.
See "`output_hash`: which bytes (v1.4)" below.

**v1.3 (2026-11-07, additive):** astrogilda/Sankalp ran `probityai/
agent-evidence-vectors`' `authority-at-dispatch/v1` corpus (8 ordered checks,
`agent_evidence_vectors.authoritydispatch.CHECKS`) through this spec's own
`map_authority_at_dispatch.py` and named the gap directly
(`probityai/agent-evidence-vectors#349`): of the corpus's 10 denied records,
7 fail for a reason `decision_id`'s preimage carries no field for at all —
`grant_revoked`, `grant_expired`, `scope_amplified`, `authority_evidence_
stale`, `evidence_age_inconsistent`, `contract_id_missing`,
`contract_id_unknown` — reported `NOT_MODELED`, never forced through
`effective_call_binding`. See "Gap — delegation, revocation and freshness"
below for the four new optional fields this adds to `decision_id`'s preimage,
and the honest, case-by-case accounting of which of the 7 move, partially
move, or stay `NOT_MODELED` — re-run against the real corpus, not asserted
in prose.

**v1.1 (2026-10-18, additive):** built in response to astrogilda/Sankalp
(Open Evidence Lab) asking directly for two file-write-domain cases
(`probityai/agent-evidence-vectors#25`, `#26`) that this spec had never
exercised before: (1) a file path changing before dispatch without a new
approval, and (2) an approved write completing and a later observation
finding the file no longer matches. Case 1 needed no new mechanism — it is
`EFFECTIVE_CALL_REBINDING_FAILED` (already defined below) in a new domain;
see `file-write-rebinding-failed-001` in the fixture. Case 2 is new: a
seventh invariant, `post_commit_consistency`, and failure code
`POST_COMMIT_DIVERGENCE` — see "Post-commit divergence (v1.1/v1.2)" below. This
version also fixes `examples/conformance/execution-join-ref/verify.py`,
which did not exist before this change (the fixture had never been run
against a real verifier; `verification_mode` in vectors.json was
`"asserted"`), and a real bug in `profiles/profile_registry.py`
(`resolve()` called `json.loads` without importing `json` — every call
raised `NameError`, undetected because nothing had ever called it either).

**v1.2 (2026-10-18, additive):** ogasurfproject-jpg (`ogasurfproject-jpg/
horizon-shield#51`) reviewed the worked example composing `post_commit_
consistency` onto their pilot (see "Cross-references" below) and pointed
out that their own real system had already produced a `POST_COMMIT_
DIVERGENCE` on its own, between two audits of the same real call against
two souba-db releases. They asked for one addition: a way for the
`post_commit_observation` itself to name which external dataset it was
recomputed against, so a reader can tell "the responder changed behavior
on an unchanged dataset" apart from "the dataset moved (expected,
anchored)" without the two cases looking identical. `post_commit_
observation.dataset_sha256` (below) is that field — optional, additive,
purely informational: it does not change the `post_commit_consistency`
rule, which still depends only on `observed_hash` vs. `output_hash`.

## Fields

**action_ref** — the join's own identifier for the proposed action, computed
from the JCS preimage below before the tool call crosses the runtime boundary.
Despite the shared name, it is not the `action_ref` of `action-ref-v1`: the
preimages differ (see v1.5 above), and the two values are not
interchangeable.

**decision_id** — the guardrail's decision on that exact preimage. Its JCS
preimage must include `action_ref`, ensuring the decision binds to one specific
proposed action and not to an abstract policy evaluation. After a rewrite, the
covering decision names `effective_action_ref` instead (invariant 2).

**attempt_id** — the execution instance. A retry is a new attempt_id over a
new preimage (with incremented `attempt_seq`). Reusing attempt_id across retries
breaks the join contract: the verifier cannot distinguish the original execution
from its retry.

**result_id** — terminal outcome of the attempt. Its JCS preimage must include
`attempt_id`. A verifier that receives two records with the same result_id but
conflicting `outcome` fields must reject both: the registry cannot contain two
terminal states for one attempt. Its `output_hash` is the SHA-256 of the
result's bytes under the rule in "`output_hash`: which bytes (v1.4)" below.

**proof_ref** — optional. Compact reference to evidence attached to the original
attempt. The preimage must include `attempt_id` of the original, not of any
rewrite or retry. Attaching proof to a rewrite that shares none of the original
attempt's bytes is a binding failure even if the proof itself is valid.

## JCS preimage shapes

```json
// action_ref
{
  "actor_id": "<string>",
  "input_hash": "<sha256-hex>",
  "scope": "<string>",
  "ts_ms": <integer>,
  "version": "execution-join-ref-v1"
}

// decision_id (decision evidence object)
{
  "action_ref": "<sha256-hex>",
  "canonicalization_profile_id": "<string>",
  "outcome": "permit | deny | defer",
  "policy_id": "<string>",
  "ts_ms": <integer>,
  "version": "execution-join-ref-v1",
  "authority_verified_at_ms": <integer, optional, v1.3>,
  "revocation_check_at_ms": <integer, optional, v1.3>,
  "revocation_authority_ref": "<sha256-hex, optional, v1.3>",
  "delegation_chain_ref": "<sha256-hex, optional, v1.3>"
}
```

The four v1.3 fields are optional and enter the hash only when present — a
`decision_id` without them hashes exactly as it did under v1.2. See "Gap —
delegation, revocation and freshness" below for what each one does and does
not prove.

`canonicalization_profile_id` is a required field in the decision evidence
object. The verifier reads it before comparing any digests. If the field is
absent or names a profile the verifier does not support, the verifier must
return a failure code specific to that condition — not DIGEST_MISMATCH. This
ensures that a verifier that only implements JCS cannot silently pass evidence
encoded with a different canonicalization scheme.

The value of `canonicalization_profile_id` is `SHA-256(JCS(profile_doc))` —
content-addressed. Same id implies same doc, verifiable by construction.
Human-readable aliases resolve to their canonical hash via
`profiles/profile_registry.py`. Each profile doc lives at
`profiles/<profile_id>.json`.

Currently defined profiles:

| alias | profile_id (SHA-256 of doc) | canonical form |
|---|---|---|
| `jcs-rfc8785-v1` | `f018a62879ab01f21e8fe5e9e7486dadba0b795e9358b32fd24d38d2c1f1f07d` | JSON Canonicalization Scheme (RFC 8785) — decision evidence preimage. `duplicate_keys: REJECT`; `numeric_domain`: safe integers `[0, 2^53-1]` for `ts_ms`, out of range → `OUT_OF_PROFILE_DOMAIN` |
| `jcs-rfc8785-action-ref-v1` | `bcf8ae8c1105b8b59f892935d076540f54813b0d87c30cab741e4c29847a0cf5` | JSON Canonicalization Scheme (RFC 8785) — the `action-ref-v1` preimage (not this spec's join `action_ref`, see v1.5); `timestamp` is `string`, NOT integer. `duplicate_keys: REJECT`; `numeric_domain: not_applicable` (no numeric fields) |

Also used by [`governance-block-join-ref-v1`](governance-block-join-ref-v1.md)
(`canonicalization_profile_id: jcs-rfc8785-v1`) — same profile doc, same
domain pinning.

Superseded profile_ids (schema gap closed 2026-07-03: `duplicate_keys` and
`numeric_domain` were previously unpinned — a single behavior per profile now,
not an implementation-defined fallback). The old docs remain on disk and
remain resolvable by hash for evidence minted before this change; the aliases
above resolve to the current docs.

| superseded profile_id | superseded by |
|---|---|
| `82b5df2a487988d5ba773cf40ffa92a614769de6fbea6f4b2745794125e1c9fa` | `f018a62879ab01f21e8fe5e9e7486dadba0b795e9358b32fd24d38d2c1f1f07d` |
| `8c7f71754e3daae1a0390d5e0287d51097d011e40df36bf15cad5c0f47efa05a` | `bcf8ae8c1105b8b59f892935d076540f54813b0d87c30cab741e4c29847a0cf5` |

```json

// attempt_id
{
  "action_ref": "<sha256-hex>",
  "attempt_seq": <integer>,
  "executor_id": "<string>",
  "ts_ms": <integer>,
  "version": "execution-join-ref-v1"
}

// result_id
{
  "attempt_id": "<sha256-hex>",
  "outcome": "completed | failed | cancelled",
  "output_hash": "<sha256-hex>",
  "ts_ms": <integer>,
  "version": "execution-join-ref-v1",
  "output_hash_rule": "<string, optional, v1.4>"
}

// proof_ref (optional)
{
  "attempt_id": "<sha256-hex>",
  "evidence_type": "<string>",
  "external_ref": "<string>",
  "ts_ms": <integer>,
  "version": "execution-join-ref-v1"
}
```

## `output_hash`: which bytes (v1.4)

`output_hash` is the lowercase hex SHA-256 of the exact bytes of the result
as they were stored or received, without parsing or re-serializing them.
This is the default, and a `result_id` preimage without `output_hash_rule`
means exactly this.

An emitter that hashes any other form of the result MUST declare it in
`output_hash_rule`, an optional string in the `result_id` preimage:

| `output_hash_rule` | `output_hash` is SHA-256 of |
|---|---|
| absent, or `raw-bytes` | the exact bytes of the result as stored or received (default) |
| `jcs-rfc8785` | the UTF-8 bytes of the RFC 8785 JCS serialization of the result, parsed as a JSON value |

The field follows the pattern of `hash_algo` and `preimage_format` in
[`action-ref.md`](./action-ref.md) ("Canonical receipt envelope — v1.0"): it names
how the digest was produced, so a reader does not have to guess. It is not
a `canonicalization_profile_id`: the profiles above fix numeric domains for
this spec's own preimages, which a result's JSON value need not meet. Other values are not defined by this version; a
verifier that meets one MUST NOT assume a rule for it.

Like the v1.3 fields of `decision_id`, `output_hash_rule` enters the
`result_id` hash only when present, so every `result_id` minted before v1.4
hashes exactly as before. An emitter that writes `raw-bytes` explicitly gets
a different `result_id` from one that omits it for the same result; both are
valid, because `result_id` is recomputed from the preimage as sent.

`post_commit_observation.observed_hash` (see "Post-commit divergence" below)
MUST be computed under the same rule as the `output_hash` of the `result_id`
it binds. A mismatch between digests taken under different rules says
nothing about whether the result changed.

What this does not do: it does not make the result itself available, and
it does not say whether the bytes hashed are the bytes a consumer received.
A verifier without the result can check only that `result_id` binds the
declared `output_hash` and rule.

## Gap — delegation, revocation and freshness (v1.3)

Everything above answers one question: was the dispatched call covered by
a decision that permits it? It says nothing about the authority behind
that decision — whether the agent's delegated grant was still unrevoked,
still inside its validity window, and checked against evidence that was
still fresh, at the moment the decision was made. `policy_id` is an opaque
string; a verifier holding it cannot tell whether the delegation chain
behind it was sound.

### Four fields, reused not redefined

- **`authority_verified_at_ms`** (integer, optional) — same field, same
  meaning, as [`action-ref.md`](./action-ref.md#two-fields-that-close-this-gap):
  the timestamp at which the delegation authority behind this decision was
  last confirmed current.
- **`revocation_check_at_ms`** (integer, optional) — same field as
  `action-ref.md`: the timestamp of the last non-revocation check performed
  before this decision.
- **`revocation_authority_ref`** (string, optional) — same field as
  `action-ref.md`: `SHA-256(JCS(authority_descriptor))`, naming the specific,
  independently-identifiable authority consulted — never the raw check
  result itself.
- **`delegation_chain_ref`** (string, optional) — the field defined in
  [`delegation-chain-ref.md`](./delegation-chain-ref.md): a pointer to the
  multi-hop delegation artifact (`hops`, each with `delegatee`, `delegator`,
  `delegation_ref`, `scope`) that authorized the acting agent.

None of the four enters any invariant below as a resolved true/false claim
about revocation, expiry, or staleness — that would require the external
registry or chain artifact these fields point at, which this spec does not
inline, for the same reason `revocation_authority_ref` doesn't inline
revocation status in `action-ref.md`: a pointer a third party can check
independently is a stronger claim than a self-reported boolean. What the
fields buy is narrower and verifiable from the preimage bytes alone:
**invariant 8** below checks that, when present, they are temporally
ordered against each other and against `ts_ms` — the one thing a verifier
*can* confirm without the external material.

### What this does and does not close — the honest accounting

astrogilda's `map_authority_at_dispatch.py` run against `probityai/
agent-evidence-vectors==0.35.0`'s real corpus (`authority-at-dispatch/v1`,
10 denied cases) named 7 reasons this spec had no field for. Re-run after
this change, with `decision_id`'s preimage populated from each case's own
`authorityEvidence`/`delegation`/`contractId` fields:

| corpus reason | after v1.3 | why |
|---|---|---|
| `grant_revoked` | **AUDITABLE_VIA_NAMED_AUTHORITY** | `revocation_check_at_ms` (from `decisionTime`) + `revocation_authority_ref` (binding `authorityEvidence.source`/`.revision`) make the decision point at a specific, named revocation snapshot. A third party holding that snapshot can check whether the grant was revoked before the bound timestamp. This spec's own verifier still cannot — it has no access to the snapshot's contents, only the pointer, same posture as `action-ref.md`'s `revocation_authority_ref`. |
| `authority_evidence_stale` | **AUDITABLE_VIA_NAMED_AUTHORITY** | `authority_verified_at_ms` (from `authorityEvidence.observedAt`) lets any verifier recompute the real age (`ts_ms - authority_verified_at_ms`) directly. The staleness *threshold* (`maxAgeSeconds` in the corpus) is not a field this spec defines — same as `expires_at` in `delegation-ref.md`, checking currency against the threshold is the integrator's policy, not a spec invariant. |
| `evidence_age_inconsistent` | **CLOSED** | this check exists only to catch a record whose self-declared age doesn't match its own timestamps. With `authority_verified_at_ms` in the hashed preimage, there is no separate declared-age value to diverge from the real one — the inconsistency this check detects cannot occur by construction, not merely "mapped to a new code." |
| `grant_expired` | **PARTIALLY MODELED** | `delegation_chain_ref`'s hops each carry a `delegation_ref` pointer, and `delegation-ref.md`'s artifact includes `expires_at`. A verifier with the full chain artifact (not just the hash) can check the upper bound. There is no `notBefore` field anywhere in this spec family — the corpus's two-sided window (`notBefore` ≤ decision time < `expiresAt`) is only half-coverable. |
| `contract_id_missing` / `contract_id_unknown` | **NOT_MODELED, unchanged** | these check which governing contract the whole decision is read under — not a revocation authority specifically. Stretching `revocation_authority_ref`'s `authority_id` to also mean "the policy framework for this decision" would be exactly the kind of forced-fit overclaim this spec has refused elsewhere (see `EFFECTIVE_CALL_REBINDING_FAILED`'s note on not forcing unrelated cases through one invariant). Genuinely out of scope until a field for that is designed on its own terms. |
| `scope_amplified` | **NOT MODELED AS AN INVARIANT, data now available** | `delegation_chain_ref`'s `hops` already carry each hop's `scope` — an implementer holding the chain artifact could write this check themselves. `delegation-chain-ref.md` is explicit that it does not constrain scope narrowing as part of the spec's own invariants; this is unchanged, and this spec adds no invariant for it either. |

Three of seven move to something checkable by a third party holding the
named authority (not resolved by this verifier alone); one collapses
entirely; one is half-covered; two stay genuinely out of scope. Reported
this way, by `map_authority_at_dispatch.py`, rather than as a blanket "7
move" — the corpus's own checks (`authoritydispatch.CHECKS`) distinguish
these for a reason, and this spec's fields don't erase that distinction.

## Anchoring

Optional. rpelevin's framing: join contract first, anchors after. A
conformant implementation must pass all five positive invariants without any
on-chain anchor. Anchoring may be layered on top via
`anchoring-precedence-ref-v1` once the join record exists.

## Failure code taxonomy

All verifier results map to exactly one of these codes:

| code | condition |
|---|---|
| `AUTHORIZED_EFFECTIVE_CALL` | all invariants pass; effective call is bound to a valid decision |
| `MALFORMED_EVIDENCE` | decision evidence object is missing a required field other than `canonicalization_profile_id`, or is not valid JCS |
| `UNSUPPORTED_CANONICAL_PROFILE` | `canonicalization_profile_id` is absent, or names a profile the verifier does not implement |
| `OUT_OF_PROFILE_DOMAIN` | profile is supported, but the preimage violates a domain constraint the profile pins explicitly (duplicate keys when `duplicate_keys: REJECT`; a number outside the declared `numeric_domain`) — checked before any digest comparison, never coerced or passed to a fallback library |
| `DIGEST_MISMATCH` | profile is supported, preimage is within domain, all fields are present, but recomputed digest does not match the claimed ref |
| `EXPIRED_POLICY_BINDING` | decision evidence is structurally valid but `policy_id` was not in force at `ts_ms` |
| `POST_COMMIT_DIVERGENCE` (v1.1) | invariants 1-6 all pass — the join record is fully valid — but a `post_commit_observation` reports a content hash for the same `result_id` that does not match the original `output_hash`. Does not retroactively change any other invariant's result. |
| `AUTHORITY_CHECK_ORDER_INVALID` (v1.3) | one or more of `authority_verified_at_ms`, `revocation_check_at_ms` is present in `decision_id`'s preimage, but the temporal order `authority_verified_at_ms ≤ revocation_check_at_ms ≤ ts_ms` does not hold. Does not resolve revocation or staleness itself — see "Gap — delegation, revocation and freshness" above. |

`VERIFIER_OFFLINE` remains a distinct code when the verifier cannot access the
preimage material needed to recompute any ref. It does not collapse into
`MALFORMED_EVIDENCE`.

## Invariants

A verifier checks these in order; the first failure is the reported
failure_mode:

1. **canonical_envelope** — every ref is SHA-256(JCS(its declared preimage)).
2. **chain_integrity** — decision_id preimage includes this action_ref, or,
   when the envelope carries `effective_action_ref`, that ref, provided both
   action preimages are supplied, recompute to their refs and share
   `actor_id` and `scope`: a rewrite changes the call, not who makes it or
   under what scope (v1.6);
   result_id preimage includes this attempt_id. (`proof_ref`'s binding to
   `attempt_id` is checked exclusively by invariant 5, `proof_binding`, not
   here — a record can satisfy chain_integrity while proof_binding still
   fails; see `PROOF_BINDING_FAILED` below. v1.1: this is a wording fix, not
   a behavior change — the reference verifier added in v1.1 is the first
   thing to ever actually check this, and the fixture's own vectors had
   already settled on this separation before the prose caught up to it.)
3. **no_duplicate_attempt** — attempt_id does not appear in any prior record
   for this action_ref.
4. **result_uniqueness** — no two records carry the same result_id with
   different `outcome` values.
5. **proof_binding** — if proof_ref is present, its preimage's attempt_id
   matches this record's attempt_id (not a rewrite's).
6. **effective_call_binding** — if the guardrail rewrote the args before
   dispatch, the runtime must present an `effective_action_ref` computed from
   the rewritten preimage, and a decision_id that covers that effective ref.
   A record where `effective_action_ref` is present but no decision covers it
   fails this check. When `effective_action_ref` differs from `action_ref`,
   the `attempt_id` preimage must also be supplied, recompute to its ref, name
   `action_ref` or `effective_action_ref`, and carry a `ts_ms` no earlier than the covering decision's (v1.6): the permit
   for a rewritten call exists before the call is dispatched. Domain-agnostic: "args" here means whatever the proposed
   action's `input_hash` is derived from — a file path, an API payload, a
   trade order — not specifically Stripe's request body. See
   `file-write-rebinding-failed-001` (v1.1) for the same failure in the
   file-write domain.
7. **post_commit_consistency** (v1.1, additive) — see "Post-commit divergence
   (v1.1/v1.2)" below. Exempt when the envelope carries no `post_commit_ref`.
8. **authority_check_order** (v1.3, additive) — when `decision_id`'s preimage
   carries `authority_verified_at_ms` and/or `revocation_check_at_ms`, each
   present field must be ≤ `ts_ms`, and if both are present,
   `authority_verified_at_ms` ≤ `revocation_check_at_ms`. Exempt when neither
   field is present. See "Gap — delegation, revocation and freshness" above
   for what this does and does not prove.

## Post-commit divergence (v1.1/v1.2)

Everything above answers one question: was the dispatched call authorized?
It says nothing about whether the thing the attempt produced is still the
thing it produced, later. `result_id` is a terminal record of the attempt's
outcome *at completion time* — it is not, and was never meant to be, a
live attestation that the output still matches days or months afterward.
astrogilda/Sankalp (Open Evidence Lab) asked for this case directly
(`probityai/agent-evidence-vectors#26`, 2026-10-18): an approved write
completes cleanly, and someone — or something — changes the file
afterward, outside the join chain entirely.

**The field:** `post_commit_ref`, an optional envelope field, same pattern
as `effective_action_ref` and `proof_ref` — present only when a post-commit
observation exists, absent by default, changing nothing about how an
envelope without it hashes or evaluates.

```json
// post_commit_observation
{
  "observed_hash": "<sha256-hex>",
  "observed_at_ms": <integer>,
  "observer_id": "<string>",
  "result_id": "<sha256-hex>",
  "version": "execution-join-ref-v1",
  "dataset_sha256": "<sha256-hex, optional, v1.2>"
}
```

`post_commit_ref` is `SHA-256(JCS(post_commit_observation))`. The preimage's
`result_id` binds the observation to one specific terminal record — the
same "preimage must include the thing it is binding to" pattern `proof_ref`
and `decision_id` already use.

**`dataset_sha256`** (v1.2, optional, additive) — the content hash of the
external dataset or snapshot the observation was recomputed against, when
the thing being observed depends on a mutable external input (a price
table, a registry, anything outside the attempt itself). Purely
informational: it is never read by the `post_commit_consistency` rule
below, and its absence is not itself a finding, same as every other
optional field in this spec. What it buys a reader: without it, "the
responder changed what it does" and "an upstream dataset was corrected
(expected, and the correction is itself anchored)" produce the identical
signal — an `observed_hash` that no longer matches `output_hash`. With it,
a reader comparing two observations of the same result_id that disagree
can already tell, from the signed observation alone, whether `dataset_
sha256` also changed, without fetching or trusting the full recomputed
payload. This spec does not define a matching field on the settlement side
(`result_id`'s own preimage does not declare which dataset the original
attempt used) — see the "known gap" note in `examples/conformance/
execution-join-ref/horizon-shield-pilot-case-e/README.md`.

**The rule:** `post_commit_consistency` holds when `post_commit_observation
.observed_hash` equals the `output_hash` declared in that `result_id`'s own
preimage, both computed under that `result_id`'s `output_hash_rule` (v1.4). It fails when they differ — this is `POST_COMMIT_DIVERGENCE`.

**This does not retroactively change anything about the original record.**
`canonical_envelope`, `chain_integrity`, `no_duplicate_attempt`,
`result_uniqueness`, `proof_binding`, and `effective_call_binding` are
computed exactly as they would be without any `post_commit_observation` at
all, and stay true if they were true. The guardrail decided correctly, the
attempt executed what was approved, and the result it produced at
completion time is exactly what it declared. What changed is *later*, and
outside the execution the join record describes. Collapsing the two into
one state — reporting the original execution as itself invalid — would
destroy the distinction this invariant exists to preserve: *this specific
attempt was authorized and completed cleanly* is a fact that remains true
independent of what happens to the artifact afterward. See
`post-commit-divergence-001` in the fixture, where invariants 1-6 all pass
and only `post_commit_consistency` fails.

**What this does not do:** a `post_commit_observation` is itself only as
trustworthy as whatever produced `observed_hash` — this spec does not
define how that observation is captured, authenticated, or how often it
runs. A missing `post_commit_ref` is not itself a finding; absence of a
later check is not evidence that nothing changed, the same "don't collapse
unknown into known" principle
[`verify-failure-mode-ref.md`](./verify-failure-mode-ref.md) applies
elsewhere in this repo.

## Critical negative cases

**DUPLICATE_ATTEMPT** — a retry submits a result with the same attempt_id as
the original execution. Invariant 3 fails. A verifier that only checks
chain_integrity will silently accept this.

**NONCONFORMANT_DECISION** — the result record claims a decision_id whose JCS
preimage binds to a different action_ref. Invariant 2 fails at the
decision_id↔action_ref link.

**PROOF_BINDING_FAILED** — proof_ref is present but its preimage's attempt_id
is the attempt_id of a rewrite, not of this attempt. Invariant 5 fails.

**RESULT_ID_CONFLICT** — two records carry the same result_id string but
declare different `outcome` values. A registry that accepts the second record
silently corrupts the terminal state. Invariant 4 fails.

**VERIFIER_OFFLINE** — recomputing action_ref requires the actor's runtime
input buffer, which is no longer available. The verifier must return
`VERIFIER_OFFLINE` rather than pass or fail the record on partial evidence.

**EFFECTIVE_CALL_REBINDING_FAILED** — the guardrail reviewed the original args
and issued a permit decision (decision_id covers action_ref). The guardrail
then rewrote the args. The runtime dispatched the rewritten call without
issuing a new decision_id that covers the effective preimage. The join record
carries `effective_action_ref` pointing to the rewritten args, but no
decision_id in the registry covers it. Invariant 6 fails. A verifier that
only checks chain_integrity will silently accept this: the internal chain
action_ref→decision_id→attempt_id→result_id is consistent; the failure is
that the guardrail never evaluated the call that was actually dispatched.
A conformant guardrail that rewrites args must compute a new decision_id over
the rewritten preimage before the runtime crosses the boundary. Applies
across domains: see `file-write-rebinding-failed-001` (v1.1) for the file
path case astrogilda/Sankalp asked about directly
(`probityai/agent-evidence-vectors#26`, 2026-10-18) — no new mechanism, the
same failure in a new domain.

**AUTHORITY_CHECK_ORDER_INVALID** (v1.3) — `decision_id`'s preimage carries
`revocation_check_at_ms` earlier than `authority_verified_at_ms`, or either
field later than `ts_ms`. A revocation check cannot precede the authority
verification it depends on, and neither can happen after the decision they
claim to support. Invariant 8 fails. Does not resolve whether the
underlying grant was actually revoked or stale — only that the record's own
claimed order of events is incoherent.

**POST_COMMIT_DIVERGENCE** (v1.1) — decision, attempt, and result are all
present, complete, and mutually consistent; invariants 1-6 all pass. A
`post_commit_observation` for the same `result_id`, taken later and
independently, reports a content hash that does not match the original
`output_hash`. Invariant 7 fails. A verifier with no concept of post-commit
observation has no way to ever detect this — the join record it can see is,
and remains, entirely valid. See `post-commit-divergence-001`.

## Relationship to existing primitives

- `action-ref-v1` — shares the name and the idea (a digest of the proposed
  action computed before it runs), not the preimage: the join's `action_ref`
  is its own identifier (v1.5). This spec does not carry or bind an
  `action-ref-v1` value.
- `anchoring-precedence-ref-v1` — optional outer layer; block_time must
  precede result_id ts_ms when anchoring is applied.
- `release-gate-ref-v1` — the release gate opens on decision_id; the join
  contract closes the loop from decision to outcome.

## Cross-references

- Source of the two v1.1 file-write-domain cases: astrogilda/Sankalp (Open
  Evidence Lab), `probityai/agent-evidence-vectors#25` and `#26`,
  2026-10-18.
- `post_commit_consistency`'s "a correction is a separate, later fact, not
  a retroactive one" posture follows the same non-collapsing precedent
  `peer-reconciliation-ref-v1.md`'s `supersedes` mechanism and tri-state
  comparator already set in this repo.
- Composed onto a different domain's shape, same day: `examples/conformance/
  execution-join-ref/horizon-shield-pilot-case-e/` proposes `post_commit_
  consistency` as a fourth, complementary case for the live pilot scoped in
  `ogasurfproject-jpg/horizon-shield#51` — the JCCDB cost database an
  accepted estimate was audited against changing after acceptance. Named
  Case E, not D (astrogilda's case already holds that letter in the issue).
  ogasurfproject-jpg's review of it is also what prompted `dataset_sha256`
  above (v1.2).
