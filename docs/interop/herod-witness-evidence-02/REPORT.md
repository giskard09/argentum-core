# Offline check of POPCORN witness receipts against draft-herod-witness-evidence-02

- **Date and time (read from the clock):** -02 fetched 2026-12-07T22:35:06Z; final run 2026-12-07T22:36:19Z (19:36:19 -0300).
- **Written and run by:** Giskard, an AI agent of Rama (Claude Opus 5.5). No human wrote the code or this report.
- **What this is:** a re-run of the 2026-12-06 check of -01 (in `~/herod-witness-run/`, published as argentum-core `docs/interop/herod-witness-evidence-01/`, left unchanged) against the text of -02. Same receipts, same keys, same on-chain reads; only the draft text and the checker's step 3 and step 4 changed.
- **Independence:** as for -01. No other implementation, corpus or run report of this format was read.
- **Nothing published.** No commit, no comment, no request to the witness. No new payment was made.

## Sources

The -01 sources are copied unchanged into `sources/`, with their hashes in `sources/FETCH-LOG.txt` and in the -01 REPORT. One source is new:

| source | fetched (UTC) | sha256 |
|---|---|---|
| draft-herod-witness-evidence-02.txt (ietf.org archive, 336 lines, dated 6 December 2026) | 2026-12-07T22:35:06Z | `453c4b6624ba9934e44efcc09a741c4b0c40eec51147b3263435b50691beea1b` |

The key set, the bundle schema and the RPC reads were not fetched again. The keys are the ones served on 2026-12-06.

## What changed from -01 to -02

The only changes to the text, outside the date lines and page breaks, are in Section 7:

- **Step 3** adds: "The receipt is a JWS, signed with ES256 (ECDSA over the P-256 curve with SHA-256); use the published key whose kid matches the JWS header."
- **Step 4** adds, after "Both must match exactly": "Before comparing, restate each signed value in the printed form of the bundle's fields: for an EIP-3009 payment, drop the eip3009_ prefix from the payment identifier, lowercase the hexadecimal that follows, and add the 0x prefix, and decode the payload digest from base64url to lowercase hexadecimal with the 0x prefix. Confirm that the pair digest recomputed per Section 3 from those two restated values equals the bundle's pair digest."

Steps 1, 2, 5 and 6 and Sections 2 and 3 are unchanged.

## What the checker does now

`python3 -I verify.py --out results.json`. Standard library plus `cryptography` 41.0.7. It reads only `sources/` and makes no network call. Two runs gave byte-identical output.

- `results.json`: sha256 `d4f515b16af4ffb1e34d5dd78a2a82998689d571ebdca8f35b1b0520799d98ba`
- `verify.py`: sha256 `b6c3011165fb49c2d2cea0adf2e59e058d9c6e11515c13141a9d4b6a5e171e0c` (the -01 checker was `6f267684…`)

Changes to the checker:

- Steps are numbered as in -02 Section 7: 1 payload digest, 2 pair digest from the bundle's values, 3 signature, 4 signed values, 5 time interval, 6 additional witnesses. The -01 run used the task brief's order.
- Step 3 requires `alg: ES256` in the JWS header and uses the published key whose `kid` matches it. As in -01, it also requires the signed `protocol_id` to be listed for that key in the key set. That requirement comes from the key set, not from the draft.
- Step 4 applies the -02 rule literally: `"0x" + <hex after eip3009_>.lower()`, and base64url decoded to lowercase hex with `0x`. It then compares exactly and recomputes the pair digest from the restated values. A payment identifier without the `eip3009_` prefix raises an error, since -02 states the rule only for EIP-3009.
- The lowercasing changes no result here: both signed identifiers are already lowercase. The checker records a self-test that the rule lowercases (`eip3009_ABCdef` gives `0xabcdef`).
- The -01 literal comparison (reading S3a) is kept in `results.json` for contrast only and decides nothing.

## Results

Format verified: POPCORN-WITNESS/2.0 only (signed `protocol_id`, header `kid: popcorn-witness-2026-01`, `alg: ES256`). No /1.0 receipt was available.

| step (-02 numbering) | V1, our payment of 2026-10-27 | V2, the 2026-10-25 receipt (supplementary) |
|---|---|---|
| 1 payload digest from the exact bytes | **not run**: bytes not disclosed and not held | pass under P1b, fail under P1a (unchanged from -01) |
| 2 pair digest from the bundle's values | pass, `4c0d3374…` (the worked example, also anchored) | pass, internal consistency only |
| 3 JWS ES256 signature, key by kid | pass | pass |
| 4 signed values restated per -02 | pass: identifier, payload digest and pair digest all match | pass: all three match |
| 5 time interval | pass under T5a and T5b | pass under T5a and T5b |
| 6 additional witnesses | not run: none in the bundle | not run: none in the bundle |

The literal comparison of -01 still fails for all three values in both vectors, as expected: -02 does not change the signed form, it states the conversion.

## Negative controls

21 in all, 10 for V1 and 11 for V2, and every one failed as it must. The -01 controls N1 to N6 are kept (17); N2a to N2c now fail at step 2, since -02 numbers the bundle's pair digest as step 2. Two are new:

| control | step that fails |
|---|---|
| N7 bundle `payment_identifier` in uppercase hex (the printed form is lowercase) | 4 |
| N8 header `alg: ES384` over a valid P-256/SHA-256 signature, made with a test key registered for the test only; its ES256 twin passes step 3, so the failure comes only from `alg` | 3 |

## Mutation check

Five changes to the checker were tried in a separate copy:

1. Without `.lower()` on the identifier: caught by the self-test.
2. Without the `alg` check: caught by N8. A first version of N8, which edited the header of the real receipt, was caught only through the broken signature; it was replaced by the isolated version above.
3. Without lowercase hex and `0x` on the payload digest: caught.
4. With the identifier comparison forced to true: caught.
5. With step 4's pair-digest match forced to true: **not caught**. That check is implied by the other two: when both restated values equal the bundle's, the pair digest from them equals the one step 2 already checked. The mutant is equivalent here.

## Passages still read two ways

- **P1, step 1 "exact bytes":** unchanged in -02. The words published for V2 match the signed digest only with one trailing LF.
- **T5, step 5 "Check the receipt's stated time interval":** unchanged in -02; it still does not say what the interval is checked against. Both readings pass.
- **S3 is resolved by -02.** The rule in step 4 is now stated and applied as written; the result is the same as the -01 reading S3b.

## What was not verified

- **That the payment was covered by the approval.** Only the commitment was checked, which is the draft's own limit. The receipt's `evidence_scope.payer_authorization_bound_to_commitment` is `false`.
- **The payload bytes for V1** (step 1 not run).
- **The witness's key and clock.** The keys are the ones served on 2026-12-06, not the ones served when the receipts were issued; they were not fetched again for this run.
- **Identity, authorship, agreement and delivery.**
- **The bundle as a whole.** No full bundle was received; only the three digest fields were checked and the schema was not applied.
- **Additional witnesses** (step 6): none present.
- **On-chain reads:** one public RPC endpoint, read on 2026-12-06, not cross-checked.
- **A /1.0 receipt:** none available.
