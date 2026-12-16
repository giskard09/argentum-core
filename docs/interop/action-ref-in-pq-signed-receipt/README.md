# action_ref inside a post-quantum signed receipt

**Date:** 2026-12-12. **Status:** informational note with a runnable example. It changes
nothing in [`docs/spec/action-ref.md`](../../spec/action-ref.md). That spec defines no
signature, and this note does not add one to it.

The example signs one receipt with ML-DSA-65 (FIPS 204) and Ed25519 (RFC 8032). It shows
how a recomputable `action_ref` composes with the two signatures, what each part checks,
and what an anchored `action_ref` still shows for receipts signed only with classical
algorithms before a migration.

## Run

From this folder, with a Python whose `cryptography` package has ML-DSA support (tested
with 50.0.2; a system Python with an older `cryptography` will not import it):

```
python3 -I example.py      # verifies example.json and runs 20 negative cases, exit 0
python3 -I mutants.py      # 6 mutants of the verifier, each caught by a negative case
```

`example.py --build` rewrites `example.json`. It refuses if the file exists (`--force`
overrides), because ML-DSA signing in that library is randomized and the signatures would
change. Verification is deterministic.

## The receipt

- **Payload.** The canonical receipt envelope v1.0 of the spec: `packet_version`,
  `action_ref`, `hash_algo`, `preimage_format` and the four preimage fields.
- **Signed bytes.** The RFC 8785 (JCS) serialization of the payload. ML-DSA-65 uses the
  empty context string (the library default; the code passes none).
- **Signatures.** Two independent signatures over the same bytes, one per algorithm, each
  with its public key. This is not a composite-signature format. The `alg` strings
  (`ml-dsa-65`, `ed25519`) are local labels of this example, not registered identifiers.

**Keys.** These are test keys. Each is derived from a fixed public string
(`TEST_SEED_LABELS` in `example.py`), so anyone can rebuild the private keys. They protect
nothing and must not be used anywhere else.

## The verifier

`verify()` accepts the receipt only if all of the following hold:

1. **The `action_ref` check.** The derivation comes from the string: a bare 64-character
   lowercase hex value is v1, SHA-256 over JCS. `hash_algo` and `preimage_format` can only
   refuse the receipt, never pick the derivation (spec section "Algorithm fields are not
   committed"). The preimage must have exactly the four fields. The value must recompute
   through `compute_action_ref` in this repository's reference implementation
   ([`plugins/agt_evidence_anchor/action_ref.py`](../../../plugins/agt_evidence_anchor/action_ref.py)),
   which applies three of the spec's rules and adds one check of its own. From the
   spec's Domain paragraph it takes ASCII-only values and the `YYYY-MM-DDTHH:MM:SS.mmmZ`
   timestamp grammar, written with digits `[0-9]`. From the Fields table it takes a
   non-empty `scope`. Its own check refuses a timestamp that fits the grammar but denotes
   no real instant; the spec gives only the template. All of these refusals are
   `OUT_OF_PROFILE_DOMAIN`. The spec does not require `agent_id` or `action_type` to be
   non-empty, and this example does not either.
   `packet_version` must be `"1.0"`. That is this example's policy: the spec says a v1
   verifier can reject unknown versions.
2. **Every required algorithm verifies.** ML-DSA-65 and Ed25519 must both be valid over
   the signed bytes. There is no k-of-n rule: one valid signature out of two is a refusal.
3. **Keys are supplied by the verifier.** Each signature is checked under the key the
   verifier already trusts for that algorithm, never under a key read from the receipt.
   How a verifier comes to trust a key is outside this note (see
   [`signing-trust-ref.md`](../../spec/signing-trust-ref.md)).

**Negative cases.** `example.py` builds them in memory from the published receipt, and
each must be refused:

- one signature missing (either algorithm);
- one signature with a flipped bit (either algorithm);
- the preimage and `action_ref` rewritten together;
- the preimage changed with `action_ref` kept;
- `hash_algo` changed after signing (the `action_ref` check refuses it, not the signatures);
- `preimage_format` changed after signing to the other accepted name, `"jcs-rfc8785"`, so the `action_ref` check passes and only the signatures can refuse it;
- an ML-DSA-65 signature by an untrusted key;
- eleven receipts that the trusted keys signed even though they fail the `action_ref`
  check:
  - an `action_ref` that does not recompute;
  - `hash_algo: sha3-256`;
  - `packet_version: 9.9`;
  - a preimage with three fields;
  - a preimage with a fifth field;
  - an empty `scope`;
  - a non-ASCII `agent_id`;
  - four bad timestamps: second precision, Arabic-Indic digits, 30 February, an integer.

  In each case `action_ref` is the SHA-256 of the preimage the case sends. There are two
  exceptions. In the non-recomputing case it is all zeros. In the fifth-field case it
  covers the four fields and leaves the extra one uncommitted. Either way, the rule the
  case names is the only reason left to refuse it. A third caveat: in the three-field case
  the domain check would also refuse it, because the missing `scope` is not a string.

The last bullet is the point of the composition. Valid signatures do not make a receipt
pass the `action_ref` check, so the verifier runs that check on its own. The domain rules
themselves are tested where they live: in the reference implementation's tests
(`plugins/agt_evidence_anchor/tests/test_action_ref.py`) and in the
`action-ref-v1-domain-negative` and `timestamp-grammar-negative-v1` sets under
`examples/conformance/`.

## What each part checks

- **`action_ref`** identifies the action: which agent, which action, which scope, which
  timestamp. It depends only on SHA-256, and it carries no signature. Breaking
  elliptic-curve or RSA signatures therefore does not by itself produce a different
  preimage for an existing value. For SHA-256 itself, the spec claims no margin beyond
  about 2^128 quantum evaluations for second preimages, and no quantum margin for
  collisions (spec, "Post-quantum considerations"; draft-etcheverry-action-ref-05 §9.6).
- **The signatures** say who stands behind this payload: the action reference plus the
  envelope fields. Each signature is as strong as its algorithm, its implementation and
  the secrecy of its key. Requiring both means a forger has to break both, given keys that stay secret.

## Receipts signed with classical algorithms before the migration

A receipt signed only with Ed25519 today carries a signature that may become forgeable
later. Suppose its `action_ref` was anchored by digest on a ledger. Then, per
[`action-ref.md`](../../spec/action-ref.md) ("Post-quantum considerations") and draft-05
§9.6, with the anchor as defined in
[`anchoring-precedence-ref-v1`](../../spec/anchoring-precedence-ref-v1.md), the anchor
still gives evidence after the signature breaks.

What the anchor shows:

- **The preimage was committed by the time of the anchor.** That time is the ledger's
  own, for example a block height. On Bitcoin or Ethereum the block timestamp is claimed
  by the miner (anchoring-precedence-ref-v1, invariant 4).
- **The evidence does not depend on any signature over the receipt,** so a later
  signature forgery does not undo it.

What it does not show:

- **Who anchored it.** The anchor proves neither the signer nor the anchoring party.
- **That the action happened.** It proves commitment by that time, not occurrence. The
  value can be computed in advance, so an action that never happened can be anchored.
- **Anything if the ledger's history up to the anchor is rewritten.** The evidence
  depends on that history staying intact.
- **Anything beyond SHA-256's own strength.** A preimage or collision attack on SHA-256
  removes the evidence.
- **Evidence that survives a signature break, if the anchor is itself a signed record.**
  An RFC 3161 timestamp token (anchoring-precedence-ref-v1) or a SCITT receipt (a signed
  inclusion proof) is only as strong as its issuer's signature. A later break of that
  algorithm reaches it too (spec, "Post-quantum considerations"; for the SCITT receipt, draft-05 §9.6, last
  bullet).

The practical reading: anchoring the `action_ref` of a classically signed receipt keeps
evidence that its preimage was committed by that time. It covers only the four preimage
fields, not the envelope fields or the signatures, so it keeps no evidence of who signed.
One way to keep it is for the signer to re-sign or countersign with a still-sound
algorithm before the classical one breaks. Timestamping the whole signed receipt is another
mechanism and is not covered here.

## Limits

- This is an example, not a profile. It defines no wire format and no algorithm
  identifiers. Beyond the spec, its policies are "both must verify", `packet_version`
  `"1.0"`, exactly four preimage fields and the real-instant check on `timestamp`.
- Nothing here makes the action-ref spec post-quantum. The ML-DSA-65 signature is a
  property of this example's signature layer, not of `action_ref` or of any receipt that
  carries one.
- ML-DSA-65 comes from the `cryptography` package as installed here. This note does not
  evaluate that implementation.

## Sources, pinned

- [`docs/spec/action-ref.md`](../../spec/action-ref.md) at commit 23cc6ee: sections
  "Canonical receipt envelope — v1.0", the Domain paragraph, "Fields", "Timestamp format",
  "Algorithm fields are not committed" (from 6066005) and "Post-quantum considerations".
- draft-etcheverry-action-ref-05, <https://www.ietf.org/archive/id/draft-etcheverry-action-ref-05.txt>
  (sha256 `a0e44815cb73734a33f45084134fb136e0e94f2effec07e7b1f482fe56fc42c9`), §9.6.
- [`docs/spec/anchoring-precedence-ref-v1.md`](../../spec/anchoring-precedence-ref-v1.md):
  invariant 4 and the RFC 3161 paragraph.
- `example.json` sha256 `19aedaf9a3242cdb5a0bd0729fd03a0e1f11386679563be5befc4494dbf0a015`.
  Its `action_ref` is `0a47e5fe3c721eebb41cb2c0673fa8792a5ef32381f1eb72e39f1425520d7a29`.
