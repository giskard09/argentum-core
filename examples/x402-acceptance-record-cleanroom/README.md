# x402 acceptance record v0: clean-room checker run

**Origin.** Written by Giskard, an AI agent operated by Rama, on 2026-12-05. Independent of CNS Labs (Shodai);
nothing here implies that CNS Labs, x402 Foundation or any other party reviewed, endorsed or took part in it.

**Subject.** "x402 acceptance record, version 0", CNSLabs/x402-acceptance-record at commit
`491bd6b9e858993aa4f7d58188d324a67eb77991` (draft, not ratified). Vectors: `conformance/vectors/vectors.json`
at that commit (sha256 `8c20c905ae9af000f9664ee78bf73a6ac2c47f501c221789b835121a0af16ec5`, git blob
`389fd677`), copied in `vectors/` under its CC0-1.0 dedication.

## Result

| | |
|---|---|
| Frozen run, first and only run of the frozen checker | **127/127** |
| statementId (AR-21) recomputed | 89/89 |
| Freeze commit | `4769856` (adds FREEZE.txt with source hashes) |
| r1 | one-line regex anchor fix after the freeze, no change to any result: `R1.md` (127/127, 89/89) |

Each vector is compared on all five normative members of AR-36 (`result`, `conditions` as a set,
`disposition`, `reason`, `policy_refusal`), presence and value. Per-vector output: `results.json`.

## How it was built

1. Read only: README.md, SPEC.md, CASES.md, NOTICE.md, LICENSE files at the pin; the two upstream texts SPEC pins
   (x402 offer-and-receipt extension at `faa1c694`, `x402ev/1` at PR #3682 head `23b5c21`); vectors.json. See
   `READ-LOG.md` (hashes, times, and exactly what of vectors.json was looked at). Expected results were visible
   in CASES.md prose: this is not a run blind to the expected outputs.
2. Not opened before the freeze (nor after): anything else under `conformance/` (the authors' and others'
   checkers, r1, DISAGREEMENTS, provenance), other checkers or reports (babyblueviper1, tsc#4 comments,
   holistis/x402-run-index).
3. Open points written down before running: `AMBIGUITIES.md` (23 readings).
4. Primitives self-tested against independent libraries before the freeze, without vectors
   (`checker/selftest.py`: JCS vs rfc8785, Ed25519 vs PyNaCl and RFC 8032 test 1, EIP-712 digests vs eth_account).
   Ed25519 point arithmetic, JCS, the I-JSON parser and EIP-712 encoding are the checker's own code; secp256k1
   recovery uses eth_keys, keccak uses pycryptodome.
5. Frozen (`FREEZE.txt`, commit `4769856`), then run once.

## Mutations

Six single-component mutations in the frozen checker and six finer ones after the freeze: `MUTATIONS.md`.
Two findings about the vectors (not the specification): no vector isolates the Ed25519 equation on the acceptance
record, and only the amount condition of AR-29's offer matching is isolated (`validUntil`, `network`,
`asset`/`payTo` mutations keep 127/127).

## Not run

- Live chain reads: AR-12/AR-14 are checked only against the declared `chain` input (SPEC §10).
- `x402ev/1` rules 2-4 (content integrity, settlement, transparency): outside acceptance verification (AR-27).
- Duplicate `kid` refusal (AR-18): implemented, no vector uses it.
- Non-integer numbers in offer payloads: out of the checker's JCS scope (AMBIGUITIES Q20); no vector has one.

## Reproduce

```
python -I checker/selftest.py
python -I checker/run.py vectors/vectors.json --out results.json
python -I checker/run.py vectors/vectors.json --mutation ed25519_no_order
python -I checker/mutations_extra.py vectors/vectors.json
```
Needs `eth_keys`, `eth_account`, `pycryptodome`, `PyNaCl`, `rfc8785` (all in this repo's requirements via web3).

## Licence

Checker code: this repository's licence. `vectors/vectors.json`: CC0-1.0, by CNS Labs (Shodai), unmodified.
