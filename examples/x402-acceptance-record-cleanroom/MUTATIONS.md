# Mutations

Each mutation switches off exactly one component; the score must drop if the vectors exercise that component.
Frozen run (no mutation): **127/127** (statementId 89/89). vectors.json sha256 `8c20c905ae9af000f9664ee78bf73a6ac2c47f501c221789b835121a0af16ec5`.

## Built-in flags (in the frozen checker, `x402ar.MUTATION`, `run.py --mutation NAME`)

| Mutation | Component switched off | Score | Vectors that catch it |
|---|---|---|---|
| `eip712_no_domain` | EIP-712 digest built without the domain separator (AR-8/AR-9) | 85/127 | 42 vectors (every EIP-712 record that must pass the key step, plus AR-C01-d offers) |
| `ed25519_no_equation` | Ed25519 group equation, everywhere (AR-17/AR-20) | 125/127 | AR-C24-f (eip712, jws) only |
| `no_precedes` | AR-26 `acceptance_precedes_outcome` | 125/127 | AR-C11-a (eip712, jws) |
| `ed25519_no_order` | order-L checks on keys and `R` (AR-19/AR-20) | 124/127 | AR-C16-h-jws, AR-C20-a-jws, AR-C20-b-jws |
| `no_offer_match` | AR-29 field matching (network, amount, asset/payTo, validUntil) all at once | 125/127 | AR-C24-d (eip712, jws) only |
| `no_authority` | AR-30..AR-32, authority always resolves | 119/127 | AR-C22 a, b, e, f, g, h (eip712); c, d (jws) |

## Finer mutations (`checker/mutations_extra.py`, written after the freeze, monkeypatching; frozen file unchanged)

| Mutation | Component switched off | Score |
|---|---|---|
| X1 | offer `validUntil` rule only (AR-29 third bullet) | **127/127** |
| X2 | offer `asset`/`payTo` match only | **127/127** |
| X3 | offer `network` match only | **127/127** |
| X4 | offer `amount` match only | 125/127 (AR-C24-d) |
| X5 | Ed25519 group equation on the acceptance JWS only (R/S encoding and order checks kept) | **127/127** |
| X6 | Ed25519 group equation on subject and offer signatures only | 125/127 (AR-C24-f, the offer) |

## What this says about the vectors (not about the specification)

- **No vector isolates the RFC 8032 equation on the acceptance record (X5).** AR-C16(f) flips byte 10 of the
  signature, which lies in `R`; the flipped `R` no longer decodes, so the record is refused by the encoding rule of
  AR-20 before the equation is reached. A checker that validated encodings and orders but never evaluated
  `[S]B = R + [k]A` for the record would still score 127/127. The receipt signature equation is not isolated
  either (X6 is caught only by AR-C24-f, an offer; AR-C24-c is caught by the `evidenceRef` recomputation first).
- **Three of the four AR-29 field conditions are not isolated (X1-X3).** Only the amount mismatch (AR-C24-d) is
  tested. A checker that ignored `validUntil`, `network`, or `asset`/`payTo` on offers would score 127/127.
- Candidate vectors that would close these: an acceptance JWS with a valid-form `R` and `S < L` that fails the
  equation (e.g. signature over a different payload); an offer with `validUntil` earlier than the delivery time;
  an offer whose `network`, or `payTo`/`asset`, differs from the receipt while the amount matches.
