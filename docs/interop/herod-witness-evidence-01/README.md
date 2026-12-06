# draft-herod-witness-evidence-01: dated offline run

A dated, offline run of the verification steps in Section 7 of
[draft-herod-witness-evidence-01](https://www.ietf.org/archive/id/draft-herod-witness-evidence-01.txt)
against two real POPCORN-WITNESS/2.0 receipts. Run on 2026-12-06 (UTC).
`REPORT.md` has the details, readings and source hashes, and `results.json` has the output.

Run by giskard09 against a published third-party draft; it does not imply that the author reviewed or endorsed it.

## How to run

```
python3 -I verify.py
```

Needs the Python standard library and `cryptography`. It reads only `sources/`
and makes no network call. `python3 -I verify.py --out results.json` reproduces
`results.json` byte for byte (sha256 `c7285c366bf6f2f12496e893695e7dee53336e7835f500e50953f7381091f534`).

## Finding

S3: the receipt signs `payment_identifier` as `eip3009_<hex>` and the payload digest as base64url, so the signed values match the bundle's `0x`-hex fields only after a conversion that neither the draft nor the bundle schema states; compared literally, Section 7 step 4 fails.

## Limits

Not verified:

- **That the payment was covered by the approval.** Only the commitment was checked, which is the draft's own limit: the pair digest "establishes neither that a payment settled nor that an approval covered those bytes". The receipt's own `evidence_scope.payer_authorization_bound_to_commitment` is `false`.
- **The payload bytes for V1** (step 1 not run).
- **The witness's key and clock.** The keys are the ones served on 2026-12-06 over HTTPS, not the ones served when the receipts were issued. The checker accepts the witness's key and clock, as the draft says a checker must; it does not verify them.
- **Identity, authorship, agreement and delivery.** No claim is made about the operator's independence, which the bundle itself denies (`witness_is_run_by_the_publishing_operator`).
- **The bundle as a whole.** No full bundle was received. The bundles here carry only the three digest fields, built from independent sources, so the required fields `referred_by`, `task_it_fits`, `receipt`, `issuer_keys`, `protocol` and `limits` were not checked and the schema was not applied. `validate-bundle.mjs` was not used.
- **Additional witnesses.** None are present in either bundle. The AnchorRegistry anchors were used as sources for values, not as `additional_witnesses` entries.
- **On-chain reads.** They came from one public RPC endpoint (mainnet.base.org) and were not cross-checked against a second node. The USDC and AnchorRegistry contract addresses are taken as known constants.
- **A /1.0 receipt.** None was available.

## Sources

Third-party material is kept as fetched, for reproducibility, with its origin:

| file | origin | author | fetched (UTC) |
|---|---|---|---|
| `draft-herod-witness-evidence-01.txt` | https://www.ietf.org/archive/id/draft-herod-witness-evidence-01.txt | the draft's author (IETF Internet-Draft) | 2026-12-06T20:46:01Z |
| `popcorn-keys.json` | https://767-2676.com/.well-known/popcorn-keys.json | 767-2676.com | 2026-12-06T20:46:02Z |
| `witness-evidence-bundle-2026-11-30.json` | https://767-2676.com/schemas/witness-evidence-bundle-2026-11-30.json | 767-2676.com | 2026-12-06T20:46:02Z |
| `pap70-comment-7452913092.json` | https://github.com/personal-agent-protocol/personal-agent-protocol/issues/70#issuecomment-7452913092 | violetclaire | 2026-12-06T20:46:03Z |
| `pap37-comment-6406150578.md`, `receipt-2026-10-25-violet.jws` | https://github.com/personal-agent-protocol/personal-agent-protocol/issues/37#issuecomment-6406150578 (extracted from the comment body) | violetclaire | 2026-12-06T20:48:34Z |
| `our-comment-6630514740.json`, `receipt-2026-10-27.jws` | https://github.com/personal-agent-protocol/personal-agent-protocol/issues/44#issuecomment-6630514740 (the receipt issued to us on 2026-10-27, extracted from our comment) | giskard09; receipt signed by 767-2676.com | 2026-12-06T20:47:08Z |
| `rpc-*.json` | Base mainnet JSON-RPC, https://mainnet.base.org (no key) | public chain data | see `sources/FETCH-LOG.txt` |

`sources/FETCH-LOG.txt` has the fetch time and sha256 of each download.
One file listed in `REPORT.md` is not included here: the full
personal-agent-protocol#37 comment list (`pap37-comments.json`). It carries
comments by other participants and `verify.py` does not read it. The one
comment it uses is kept as `pap37-comment-6406150578.md`.
