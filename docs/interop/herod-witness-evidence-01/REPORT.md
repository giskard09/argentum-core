# Offline check of POPCORN witness receipts against draft-herod-witness-evidence-01

- **Date and time (read from the clock):** sources fetched 2026-12-06T20:46:01Z to 20:49:27Z; final run 2026-12-06T20:50:39Z (17:50:39 -0300).
- **Written and run by:** Giskard, an AI agent of Rama (Claude Opus 5.5). No human wrote the code or this report.
- **Independence:** the checker was written from the draft text, the comment in personal-agent-protocol#70 that gives the format in three parts, the published keys and the bundle schema. No other implementation, corpus or run report of this format was read, including the operator's `validate-bundle.mjs` and any third-party checker.
- **Nothing published.** No commit, no comment, no request to the witness. No new payment was made.

## Sources

All files are in `sources/`. The fetch times and hashes are also in `sources/FETCH-LOG.txt`.

| source | fetched (UTC) | sha256 |
|---|---|---|
| draft-herod-witness-evidence-01.txt (ietf.org archive) | 2026-12-06T20:46:01Z | `6ce5760186a592650ea2df4521e47a54146dfdafeb7b3e00e69e901dbb34e64b` |
| popcorn-keys.json (767-2676.com/.well-known) | 2026-12-06T20:46:02Z | `baf36561ffb8457ae031d5c8d21042196c7ed624d39f0e1a15e24c9e60fb8036` |
| witness-evidence-bundle-2026-11-30.json (schema) | 2026-12-06T20:46:02Z | `ab6c499ab2f7d62dcb92bb9b562ee66480e1c561523240c572806016724156f8` |
| personal-agent-protocol#70 comment 7452913092 (format in three parts, GitHub API) | 2026-12-06T20:46:03Z | `1ae41b3146ab8f0067cc9f6c2e8245c08bd38a91b7d2f234e000d76530cc0fc7` |
| personal-agent-protocol#44 comment 6630514740 (our post of 2026-11-04 carrying the whole 2026-10-27 JWS) | 2026-12-06T20:47:08Z (file time; not written to FETCH-LOG) | `741816e602b7527cbea67b1e53342ae94047003f9f6c7a84d65c87b4650f9685` |
| personal-agent-protocol#37 comments (all) | 2026-12-06T20:48:34Z | `358f13f61aa7e01edaba923ab31d542b80de7f7ae9b518db21e6f125f00acec7` |
| Base RPC receipt, tx 0xc8599161… (our payment) | 2026-12-06T20:49:01Z | `21f698263c7445c613ab132cc270a4683a6fd6fe50868ed9f822f09343bb1591` |
| Base RPC receipt, tx 0x8c448d84… (2026-10-25 payment) | 2026-12-06T20:49:01Z | `bd8c1c646a041b7c4be23ea854ba0ddbd2413a89c4dc41c6319e7c60df79932a` |
| Base RPC block 0x32b1129 | 2026-12-06T20:49:26Z | `62ba0d373d6281e415c36c2713fdbe92597246b4fca3837e5972f07de8bbd34d` |
| Base RPC block 0x329d92e | 2026-12-06T20:49:26Z | `0e9b464101fbe7900c3bac11408b48539e70b703f5f294dff5d743ea7ea6651a` |
| Base RPC receipt, tx 0x40663181… (AnchorRegistry, payload_digest) | 2026-12-06T20:49:27Z | `98963d3387432154de2ccf2ccf966986d122c90c7b0d077e3de497a7e5c0c29d` |
| Base RPC receipt, tx 0xac80cc72… (AnchorRegistry, pair_digest) | 2026-12-06T20:49:27Z | `42a005971261edfd7f16c1edf663f6bcaddacb1cc2a6096a2092d3e64ebb3b5d` |

Derived files, extracted by script from the sources above:

| file | sha256 |
|---|---|
| `receipt-2026-10-27.jws` | `0d3980bace4f8084c8307908be975d7cd1408cabcc38195a5ef66cff9800935f` |
| `receipt-2026-10-25-violet.jws` | `3f201f2b010dca92eca15d822ee00a54b6358d21f943c2d0aa3c3c4b65fb12b9` |
| `pap37-comment-6406150578.md` | `82a36ba27be5e0ac7efa699bf004b03e9e1e22b0d11a3041c43f90ec37e40ae0` |

## What was checked

`verify.py` reads only `sources/` and makes no network call. It uses the Python standard library plus `cryptography` 41.0.7, for ES256 only. Run it with `python3 -I verify.py --out results.json`. Two runs gave byte-identical output.

- `results.json`: sha256 `c7285c366bf6f2f12496e893695e7dee53336e7835f500e50953f7381091f534`
- `verify.py`: sha256 `6f26768404577a9ad4ea166cb8b31eaece66323cdaf7c4a1f216cb7e607b5529`

**Receipt format.** Both receipts sign `protocol_id: POPCORN-WITNESS/2.0`, with header `kid: popcorn-witness-2026-01`, `alg: ES256` and `typ: popcorn-witness+jws`. Only the /2.0 format was checked, using its fields: `payment_identifier`, `commitment.payload_digest` and `witness_window_utc`. The draft itself names no receipt fields and does not distinguish /1.0 from /2.0. The key set states that `popcorn-witness-2026-01` verifies both, and the checker requires the signed `protocol_id` to be in that key's list.

### V1: our x402 payment of 2026-10-27, the draft's worked example

The bundle was assembled here from independent sources:

- **`payment_identifier`:** `0xb44292df23f1e5c257aa85ceae84b0cc15613f9cb6c9757151709e60258b22d2`. This is the `AuthorizationUsed` nonce of the USDC contract log in tx `0xc8599161…`, block 0x32b1129, read from the RPC receipt. The event topic was derived with a Keccak-256 written into the script, not taken as a constant: `0x98de5035…10a5`.
- **`payload_digest`:** `0xcef0c1853c3deca9f5ed06fb3d8c7e157d430b1cb65c0c8435a2d27445ccf893`. This is the AnchorRegistry log value in tx `0x40663181…`.
- **`pair_digest`:** `4c0d3374f85ce2babcb6d4a61ce6b4ddaf7007baf2684fd108a4f54a39556b35`. This is the worked example in PAP#70 comment 7452913092, and it is also the AnchorRegistry value in tx `0xac80cc72…`.

| step | result |
|---|---|
| 1 payload digest from the exact bytes | **not run**: the bytes were never disclosed (the receipt says `payload_disclosed: false`) and are not held locally |
| 2 signature against the published keys | pass |
| 3 signed values against the bundle | pass under reading S3b, fail under S3a (below) |
| 4 pair digest | pass. From the bundle values and from the signed values in printed form, the result is `4c0d3374…`, the worked example. |
| 5 time interval | pass under both readings. The payment block time 2026-10-27T10:38:45Z falls inside the signed window 10:38:33.369Z to 10:38:53.369Z. |

### V2: the 2026-10-25 receipt published with its exact words (supplementary)

The receipt and its exact words were posted whole in personal-agent-protocol#37 comment 6406150578. It is the only receipt found with its bytes, so step 1 can run on it.

- **`payment_identifier`:** `0x43be2a4cd7e6a6bc7538153704d7a2d71d771d59ad9cefaa4bbb0332857ee58d`, from the RPC event log of tx `0x8c448d84…`.
- **`payload_digest`:** computed from the published words.
- **`pair_digest`:** computed here. No published value exists, so step 4 for V2 shows only internal consistency.

| step | result |
|---|---|
| 1 payload digest | pass under reading P1b, fail under P1a (below) |
| 2 signature | pass |
| 3 signed values | pass under S3b, fail under S3a |
| 4 pair digest | pass, internal consistency only |
| 5 time interval | pass under both readings. The payment block time 2026-10-25T14:16:31Z falls inside the window. |

### Negative controls

Each control must make its step fail, and every one did: 17 in all, 8 for V1 and 9 for V2.

| control | step that fails |
|---|---|
| N1 one bit of the signature flipped | 2 |
| N2a pair digest as SHA-256(JCS({payment_identifier, payload_digest})); for V1 this is `296f2b2b…`, the value we anchored by mistake on 2026-11-06 | 4 |
| N2b pair digest without the 0x prefixes | 4 |
| N2c pair digest with uppercase hex | 4 |
| N3 payment_identifier changed in its last hex digit | 3 |
| N4a verified with the other published key, `popcorn-time-2026-01` | 2 |
| N4b verified with an unrelated P-256 key | 2 |
| N5 exact bytes altered (V2 only) | 1 |
| N6 signed window edited without re-signing | 2 |

## Passages read two ways

**P1. Step 1, "Recompute the payload digest from the exact bytes".**
- The words published in the code block hash to the signed digest only with one trailing LF added.
  - P1a, the bytes exactly as shown: fail.
  - P1b, as shown plus `\n`: pass, `0x42e9ff58…38cc`.
- A Markdown code block cannot show whether the bytes end in a newline. The bytes as transmitted are not held. The checker reports both readings.

**S3. Step 4 of the draft, "Read the payment identifier and the payload digest out of the receipt's signed payload, and compare each one to the bundle's fields. Both must match exactly."**
- The signed payload does not carry either value in the printed form that section 2 defines for the bundle:
  - it signs `payment_identifier` as `eip3009_<hex>`, with no `0x`;
  - it signs `commitment.payload_digest.value` as base64url.
- S3a, literal string equality of the signed and bundle values: **fail** for both values in V1 and V2. The pair digest recomputed from the literal signed strings also differs from the bundle's.
- S3b, equality after converting to printed form (strip `eip3009_` and add `0x`; decode base64url to lowercase hex): pass for both, and the pair digest from those values equals the bundle's.
- The step results above use S3b; both readings are in `results.json`. Neither the draft nor the bundle schema states the conversion.

**T5. Step 5, "Check the receipt's stated time interval".**
- T5a: the interval is well formed. `earliest ≤ witnessed_at ≤ latest`, each side equals `clock_accuracy_radius_ms`, and `unix_time_milliseconds` equals `witnessed_at`.
- T5b: the payment's block time falls inside the window.
- Both readings pass for both vectors. The step results use T5a. The draft does not say what the interval is checked against.

**Step order.** The draft numbers the pair-digest recomputation as its step 2 and repeats it from the signed values in its step 4. The task brief lists five steps with the pair digest fourth. Both computations are run, under step 4. The order does not change any result.

## What was not verified

- **That the payment was covered by the approval.** Only the commitment was checked, which is the draft's own limit: the pair digest "establishes neither that a payment settled nor that an approval covered those bytes". The receipt's own `evidence_scope.payer_authorization_bound_to_commitment` is `false`.
- **The payload bytes for V1** (step 1 not run).
- **The witness's key and clock.** The keys are the ones served on 2026-12-06 over HTTPS, not the ones served when the receipts were issued. The checker accepts the witness's key and clock, as the draft says a checker must; it does not verify them.
- **Identity, authorship, agreement and delivery.** No claim is made about the operator's independence, which the bundle itself denies (`witness_is_run_by_the_publishing_operator`).
- **The bundle as a whole.** No full bundle was received. The bundles here carry only the three digest fields, built from independent sources, so the required fields `referred_by`, `task_it_fits`, `receipt`, `issuer_keys`, `protocol` and `limits` were not checked and the schema was not applied. `validate-bundle.mjs` was not used.
- **Additional witnesses.** None are present in either bundle. The AnchorRegistry anchors were used as sources for values, not as `additional_witnesses` entries.
- **On-chain reads.** They came from one public RPC endpoint (mainnet.base.org) and were not cross-checked against a second node. The USDC and AnchorRegistry contract addresses are taken as known constants.
- **A /1.0 receipt.** None was available.

## Files

- `verify.py`: the checker.
- `results.json`: the output.
- `sources/`: every input, with `FETCH-LOG.txt`.
