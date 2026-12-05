# Ambiguities and the readings chosen

Written before the checker's first run against vectors.json. Each item: what the text leaves open, the reading
taken, and why. References are to SPEC.md at 491bd6b9, the x402 offer-and-receipt extension at `faa1c694`
("OR") and `x402ev/1` (`execution_evidence.md`) at PR #3682 head `23b5c21` ("EV").

## Record (acceptance)

- **Q1. What the EIP-712 preflight checks.** AR-35 step 2 says "parse the body and build the typed message (AR-6,
  AR-10, AR-11)". Reading: the whole envelope text is parsed under AR-6; every member the typed message uses must
  pass AR-5 (and `signer` AR-11) or the result is `acceptance_member_invalid` at preflight. AR-1 (disposition
  value) and AR-4 (closed member set, extra members) are left to the malformed pass, since they do not stop the
  message from being built.
- **Q2. What the JWS preflight checks on the payload.** Reading: the payload is decoded (canonical base64url) and
  parsed under AR-6 (I-JSON, number forms); it must be a JSON object whose `signer` is a non-empty string. Other
  member checks (AR-1, AR-4, AR-5) and AR-16 (payload equals JCS of the body) run in the malformed pass.
- **Q3. AR-6 number rule over the envelope.** The envelope JSON text (which for EIP-712 contains the body) is parsed
  with a parser that refuses fractions, exponents, a leading minus sign, NaN/Infinity, duplicate member names,
  lone surrogate escapes and invalid UTF-8. Leading zeros are already invalid JSON. JSON booleans are not integers.
- **Q4. `issuedAt` and `uint64`.** AR-5 caps `issuedAt` at 2^53 − 1, so the `uint64` field always fits.
- **Q5. Duplicate `kid` in `trust.keys` (AR-18).** The input is refused before `verify`; the checker returns
  `{"refused": "duplicate_kid"}` with no result. No vector exercises it.
- **Q6. `policy_refusal`.** True iff the record is JWS, the key step stopped at AR-18 or AR-19 (`key_missing`,
  `signer_mismatch` or `key_refused`), and `trust.complete` is the JSON value `true`. Always false for EIP-712.
- **Q7. Order inside the EIP-712 key step.** (1) no `chain` entry for `(signerChainId, signerAccount)` →
  `chain_state_unavailable`; (2) code and `contractAccounts` false → `contract_accounts_unsupported`; (3) code:
  signature must be `0x` + even count of lowercase hex, else `signature_invalid` with no call; then the listed call
  for `(digest, signature)` is looked up; none listed → `chain_state_unavailable`; `revert` → `signature_invalid`;
  return data checked per AR-14. (4) no code: AR-13. Chain entries are matched on integer `chainId` and the
  account compared case-insensitively; the block is not constrained (one block per fixture).
- **Q8. AR-33 "the key or account that verified the record ... signed the subject record".** JWS: the 32-byte key
  from `trust.keys` equals an Ed25519 key that `trust.issuers` lists for `deliveryIssuer`, or equals the supplied
  subject record's `signer.publicKey` when that record parses and the key is well formed (authenticated or not).
  EIP-712: `signerAccount` equals (case-insensitive) an address listed for `deliveryIssuer`. Plus the two string
  equalities with `deliveryIssuer`.
- **Q9. Dependent checks in the malformed pass.** A member that fails its form skips every comparison that reads it:
  bad `contextId` or `subject` → AR-24 skipped; bad `outcomeDigest` → AR-25 skipped; bad `issuedAt` → AR-26
  skipped; bad `termsDigest` → AR-29 skipped. AR-24–AR-26 run only when the profile is `x402ev/1` and the subject
  authenticated; AR-29 only when, in addition, at least one offer qualifies (Q14). AR-33 and AR-34 run whenever
  the members they read are well formed.
- **Q10. `outcome` input.** When supplied (base64url bytes in the vectors), SHA-256 of the bytes is compared with
  `outcomeDigest` in the same AR-25 check; any failure gives the single condition.

## Subject (`x402ev/1`, AR-23, AR-27)

- **Q11. Which EV fields are required.** The subject record must be a JSON object with `evidenceRef` (string),
  `payment` with string `network`, `payer`, `payee`, `amount`, `asset`; `request`, `delivery` and `signer` objects
  (the EV response schema's required set). `scheme` and `canonicalization` are required by the EV schema; a
  missing one makes the subject unavailable. Their values are not constrained beyond being strings, because the
  text does not say a verifier rejects other values. Duplicate member names make the subject unavailable
  (conservative; the text is silent).
- **Q12. Authentication.** EV rule 1: body = info minus `evidenceRef`, `signer.signature`, `transparency`;
  `evidenceRef` must equal `x402ev/1:sha256:` + hex SHA-256(JCS(body)); `signer.signature` is `base64url:` +
  unpadded canonical base64url of 64 bytes, checked as Ed25519 under AR-19/AR-20; `signer.keyType` is `Ed25519`;
  `signer.publicKey` (unpadded canonical base64url, 32 bytes) must equal a key `trust.issuers` lists for
  `deliveryIssuer`; `payer` and `payee` distinct (addresses compared case-insensitively) and non-empty. EV rules
  2–4 are out of scope (AR-27).
- **Q13. Field forms.** `delivery.contentDigest` must be `sha256:` + 64 lowercase hex and `delivery.timestamp` an
  integer (not a boolean), else the subject is unavailable. Payer: only when `payment.network` is `eip155:` +
  decimal digits and `payment.payer` is `0x` + 40 hex; otherwise "no payer" (subject still available).

## Terms (AR-29)

- **Q14. "Evidence available".** Terms evidence is available iff at least one supplied offer qualifies (verifies
  under OR with a key/address listed for `deliveryIssuer`, matches network/amount/asset/payTo, passes the
  `validUntil` rule). With none, the result is `unknown`/`evidence_unavailable` (never a mismatch). With one or
  more, `termsDigest` must equal the digest of any of them, else `acceptance_terms_digest_mismatch`.
- **Q15. Offer envelope.** `{format, payload, signature}` for `eip712`, `{format, signature}` for `jws`, with an
  optional unsigned `acceptIndex` (OR §3.1, §4.1.1). Anything else: disregarded.
- **Q16. JWS offers.** Header must be a JSON object with `alg` `EdDSA` and a string `kid`; other header members are
  tolerated (OR §3.3 requires only `alg` and `kid`). Segments must be canonical unpadded base64url. The key is any
  Ed25519 key listed for `deliveryIssuer` whose listed `kid` (if the entry has one) equals the header `kid`;
  AR-19/AR-20 apply. The payload must parse to an object with integer `version` 1 and string fields.
- **Q17. EIP-712 offers.** Domain `{name:"x402 offer", version:"1", chainId:1}`, types as OR §4.3. The payload
  must have exactly the eight fields with `version`/`validUntil` integers and the rest strings (a missing
  `validUntil` makes the message unbuildable: disregarded). Signature 65 bytes `r‖s‖v`, `v` 27/28 (0/1 also
  accepted), standard recovery; the recovered address must equal (case-insensitive) an `address` listed for
  `deliveryIssuer`. AR-13's stricter rules govern the acceptance record only and are not applied to offers.
- **Q18. Field matching.** `network` and `amount` byte-equal to the subject's; `asset`↔`payment.asset` and
  `payTo`↔`payment.payee` case-insensitive when both are `0x` + 40 hex, byte-exact otherwise.
- **Q19. `validUntil`.** Absent or 0 → no check (both forms). Non-zero → must be ≥ the subject's
  `delivery.timestamp`. A non-integer `validUntil` disqualifies the offer.
- **Q20. Offer digest.** `0x` + hex SHA-256 of JCS of the payload object (decoded JWS payload, or the EIP-712
  `payload`). The JCS here supports integers only; an offer payload with a non-integer number is disregarded.

## Canonicalization

- **Q21. JCS.** Own implementation of RFC 8785 for the value space used here: objects sorted by UTF-16 code units,
  strings escaped as ECMAScript `JSON.stringify` does (`\b \t \n \f \r`, `\"`, `\\`, other C0 as `\u00xx`
  lowercase, everything else literal UTF-8), integers in plain decimal, `true`/`false`/`null`. Non-integer numbers
  are out of scope (Q20).

## Ed25519 (AR-19, AR-20)

- **Q22.** Own pure-Python implementation. Keys and `R`: canonical (y < p), decompressible, and of order exactly L
  (not identity, not small order, L·P = identity). `S < L`. The equation checked is the cofactorless
  `[S]B = R + [k]A`; with `R` and `A` both of order L the cofactored and cofactorless forms agree.

## What is not run

- **Q23.** Live chain reads: none. AR-12/AR-14 are evaluated only against the declared `chain` input, as SPEC §10
  says contract accounts are tested with declared chain state only. EV rules 2–4 (content integrity, settlement,
  transparency) are not part of acceptance verification (AR-27) and are not run.
