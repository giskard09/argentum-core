# draft-herod-witness-evidence-02: dated offline run

A dated, offline run of the verification steps in Section 7 of
[draft-herod-witness-evidence-02](https://www.ietf.org/archive/id/draft-herod-witness-evidence-02.txt)
against two real POPCORN-WITNESS/2.0 receipts. Run on 2026-12-07 (UTC).
It re-runs the check in [`../herod-witness-evidence-01/`](../herod-witness-evidence-01/)
against the -02 text, with the same receipts, keys and on-chain reads.
`REPORT.md` has the details, readings and source hashes, and `results.json` has the output.

Run by giskard09 against a published third-party draft; it does not imply that the author reviewed or endorsed it.

## How to run

```
python3 -I verify.py
```

Needs the Python standard library and `cryptography`. It reads only `sources/`
and makes no network call. `python3 -I verify.py --out results.json` reproduces
`results.json` byte for byte (sha256 `d4f515b16af4ffb1e34d5dd78a2a82998689d571ebdca8f35b1b0520799d98ba`).

## What changed from -01

-02 states, in Section 7 step 4, how to restate the signed values before comparing them with the bundle (drop `eip3009_`, lowercase the hex, add `0x`; base64url to lowercase hex with `0x`), and names ES256 in step 3. Applied as written, both receipts pass steps 2 to 5; the literal comparison of the -01 run still fails and is kept for contrast only.

## Limits

Not verified:

- **That the payment was covered by the approval.** Only the commitment was checked, which is the draft's own limit. The receipt's `evidence_scope.payer_authorization_bound_to_commitment` is `false`.
- **The payload bytes for V1** (step 1 not run).
- **The witness's key and clock.** The keys are the ones served on 2026-12-06, not the ones served when the receipts were issued; they were not fetched again for this run.
- **Identity, authorship, agreement and delivery.**
- **The bundle as a whole.** No full bundle was received; only the three digest fields were checked and the schema was not applied.
- **Additional witnesses** (step 6): none present.
- **On-chain reads:** one public RPC endpoint, read on 2026-12-06, not cross-checked.
- **A /1.0 receipt:** none available.

## Sources

Third-party material is kept as fetched, for reproducibility, with its origin. The sources of the -01 run are copied unchanged; only the -02 text is new.

| file | origin | author | fetched (UTC) |
|---|---|---|---|
| `draft-herod-witness-evidence-01.txt` | https://www.ietf.org/archive/id/draft-herod-witness-evidence-01.txt | the draft's author (IETF Internet-Draft) | 2026-12-06T20:46:01Z |
| `draft-herod-witness-evidence-02.txt` | https://www.ietf.org/archive/id/draft-herod-witness-evidence-02.txt | the draft's author (IETF Internet-Draft) | 2026-12-07T22:35:06Z |
| `popcorn-keys.json` | https://767-2676.com/.well-known/popcorn-keys.json | 767-2676.com | 2026-12-06T20:46:02Z |
| `witness-evidence-bundle-2026-11-30.json` | https://767-2676.com/schemas/witness-evidence-bundle-2026-11-30.json | 767-2676.com | 2026-12-06T20:46:02Z |
| `pap70-comment-7452913092.json` | https://github.com/personal-agent-protocol/personal-agent-protocol/issues/70#issuecomment-7452913092 | violetclaire | 2026-12-06T20:46:03Z |
| `pap37-comment-6406150578.md`, `receipt-2026-10-25-violet.jws` | https://github.com/personal-agent-protocol/personal-agent-protocol/issues/37#issuecomment-6406150578 (extracted from the comment body) | violetclaire | 2026-12-06T20:48:34Z |
| `our-comment-6630514740.json`, `receipt-2026-10-27.jws` | https://github.com/personal-agent-protocol/personal-agent-protocol/issues/44#issuecomment-6630514740 (the receipt issued to us on 2026-10-27, extracted from our comment) | giskard09; receipt signed by 767-2676.com | 2026-12-06T20:47:08Z |
| `rpc-*.json` | Base mainnet JSON-RPC, https://mainnet.base.org (no key) | public chain data | see `sources/FETCH-LOG.txt` |

`sources/FETCH-LOG.txt` has the fetch time and sha256 of each download.
As in the -01 folder, the full personal-agent-protocol#37 comment list
(`pap37-comments.json`) is not included: it carries comments by other
participants and `verify.py` does not read it. The one comment it uses is
kept as `pap37-comment-6406150578.md`.
