# action_ref inside a post-quantum signed receipt

**Date:** 2026-12-12. **Status:** informational note with a runnable example. It changes
nothing in [`docs/spec/action-ref.md`](../../spec/action-ref.md). That spec defines no
signature, and this note does not add one to it.

The example signs one receipt with two algorithms, ML-DSA-65 (FIPS 204) and Ed25519
(RFC 8032). The receipt carries an `action_ref` that anyone can recompute. The note shows
three things:

1. how the identifier and the signatures compose;
2. what each one checks;
3. what an anchored digest still shows, for receipts that were signed only with classical
   algorithms before a migration.

## Run

```
python3 example.py      # verifies example.json and runs 10 negative cases, exit 0
python3 mutants.py      # 3 mutants of the verifier, each caught by a negative case
```

You need the `cryptography` package with ML-DSA support; the example was tested with
50.0.2. `example.py --build` rewrites `example.json`. It refuses if the file exists
(`--force` overrides), because ML-DSA signing in that library is randomized and the
signatures would change. Verification is deterministic.

## The receipt

- **Payload.** The canonical receipt envelope v1.0 of the spec: `packet_version`,
  `action_ref`, `hash_algo`, `preimage_format` and the four preimage fields.
- **Signed bytes.** The RFC 8785 (JCS) serialization of the payload. ML-DSA-65 uses the
  empty context string.
- **Signatures.** Two independent signatures over the same bytes, one per algorithm, each
  with its public key. This is not a composite-signature format. A receipt with one
  signature removed is refused only because this verifier requires both.

**Keys.** These are test keys. Each is derived from a fixed public string
(`TEST_SEED_LABELS` in `example.py`), so anyone can rebuild the private keys. They protect
nothing and must not be used anywhere else.

## The verifier

`verify()` accepts the receipt only if all three checks pass:

1. **`action_ref`, as the spec defines it.** The derivation comes from the string; a bare
   64-character lowercase hex value is v1, SHA-256 over JCS. The value must recompute from
   the four preimage fields. `hash_algo` and `preimage_format` can only refuse the receipt,
   never pick the derivation (spec section "Algorithm fields are not committed").
2. **Every required algorithm verifies.** ML-DSA-65 and Ed25519 must both be valid over
   the signed bytes. There is no k-of-n rule: one valid signature out of two is a refusal.
3. **Keys are supplied by the verifier.** A signature counts only under a key the verifier
   already trusts, never under a key read from the receipt. How a verifier comes to trust a
   key is outside this note (see [`signing-trust-ref.md`](../../spec/signing-trust-ref.md)).

**Negative cases.** `example.py` builds them in memory from the published receipt, and
each must be refused:

- one signature missing (either algorithm);
- one signature with a flipped bit (either algorithm);
- the preimage and `action_ref` rewritten together;
- the preimage changed with `action_ref` kept;
- `hash_algo` changed after signing;
- an ML-DSA-65 signature by an untrusted key;
- two receipts that the trusted keys signed even though their `action_ref` is wrong.

The last bullet is the point of the composition: valid signatures do not make an
`action_ref` right, so the verifier checks it on its own.

## What each part checks

- **`action_ref`** identifies the action: which agent, which action, which scope, which
  timestamp. It depends only on SHA-256, and it carries no signature. Breaking
  elliptic-curve signatures therefore does not by itself produce a different preimage for
  an existing value. For SHA-256 itself, the spec claims no margin beyond about 2^128
  quantum evaluations for second preimages, and no quantum margin for collisions
  (spec, "Post-quantum considerations"; draft-etcheverry-action-ref-05 §9.6).
- **The signatures** say who stands behind this payload: the action reference plus the
  envelope fields. Each signature is as strong as its algorithm. Requiring both means a
  forger has to break both, as long as the verifier keeps requiring both.

## Receipts signed with classical algorithms before the migration

A receipt signed only with Ed25519 today carries a signature that may become forgeable
later. Suppose its `action_ref`, or a digest that commits to it, was anchored by digest on
a ledger. In the terms of [`anchoring-precedence-ref-v1`](../../spec/anchoring-precedence-ref-v1.md)
and draft-etcheverry-action-ref-05 §9.6, that anchor still gives evidence after the
signature breaks.

What the anchor shows:

- that the preimage behind the value had been committed by the time of the anchor;
- that this evidence does not depend on any signature over the receipt, so a later
  signature forgery does not undo it.

What it does not show:

- **Who anchored it.** The anchor proves neither the signer nor the anchoring party.
- **That the action happened.** It proves commitment by that time, not occurrence. Like
  any anchor of a value that can be computed in advance, someone could have anchored an
  action that never took place.
- **Anything if the ledger's history up to the anchor is rewritten.** The evidence
  depends on that history staying intact.
- **Anything beyond SHA-256's own strength.** A preimage or collision attack on SHA-256
  removes the evidence.
- **Anything for a SCITT receipt used as the anchor.** That is a signed inclusion proof,
  and its evidence depends on the Transparency Service's signature (draft-05 §9.6, last
  bullet).

The practical reading: anchoring digests of classically signed receipts before a
migration keeps evidence of when the content was committed. It does not keep evidence of
who signed it. For that, the receipt has to be signed again, or countersigned, with an
algorithm that is still sound.

## Limits

- This is an example, not a profile. It defines no wire format, no algorithm identifiers
  and no policy beyond "both must verify".
- Nothing here makes the action-ref spec, or a receipt that carries an `action_ref`,
  post-quantum. The spec says so in "Post-quantum considerations".
- ML-DSA-65 comes from the `cryptography` package as installed here. This note does not
  evaluate that implementation.

## Sources, pinned

- [`docs/spec/action-ref.md`](../../spec/action-ref.md) at commit 23cc6ee: sections
  "Canonical receipt envelope — v1.0", "Algorithm fields are not committed" (from 6066005)
  and "Post-quantum considerations".
- draft-etcheverry-action-ref-05, <https://www.ietf.org/archive/id/draft-etcheverry-action-ref-05.txt>
  (sha256 `a0e44815cb73734a33f45084134fb136e0e94f2effec07e7b1f482fe56fc42c9`), §9.6.
- [`docs/spec/anchoring-precedence-ref-v1.md`](../../spec/anchoring-precedence-ref-v1.md).
- `example.json` sha256 `19aedaf9a3242cdb5a0bd0729fd03a0e1f11386679563be5befc4494dbf0a015`.
  Its `action_ref` is `0a47e5fe3c721eebb41cb2c0673fa8792a5ef32381f1eb72e39f1425520d7a29`.
