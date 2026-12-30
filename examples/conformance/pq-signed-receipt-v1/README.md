# pq-signed-receipt-v1

A valid receipt carries an `action_ref` and signatures by two trusted keys, ML-DSA-65
(FIPS 204) and Ed25519 (RFC 8032). Each vector is a receipt and an expected verdict: `accept` (the verifier
reports the receipt as verified) or `reject`.

`action_ref` comes from [`docs/spec/action-ref.md`](../../../docs/spec/action-ref.md). That
spec defines no signature. **The signature rules below are this set's own policy**: those of
the example in
[`docs/interop/action-ref-in-pq-signed-receipt`](../../../docs/interop/action-ref-in-pq-signed-receipt/),
plus lowercase-only signature hex.

## Input

One receipt, a JSON object, sent as UTF-8:

```json
{
  "payload": {
    "packet_version": "1.0",
    "action_ref": "<64 lowercase hex>",
    "hash_algo": "sha256",
    "preimage_format": "jcs-rfc8785-v1",
    "preimage": {"agent_id": "...", "action_type": "...", "scope": "...", "timestamp": "..."}
  },
  "signatures": [
    {"alg": "ml-dsa-65", "public_key": "<hex>", "signature": "<hex>"},
    {"alg": "ed25519",   "public_key": "<hex>", "signature": "<hex>"}
  ]
}
```

- **Signed bytes.** The RFC 8785 (JCS) serialization of `payload`, UTF-8. Nothing else is
  signed. ML-DSA-65 is the pure variant with an empty context string.
- **Encodings.** Lowercase hex of the raw bytes, nothing else; a signature written any
  other way is not a valid signature. ML-DSA-65: public key 1,952 bytes,
  signature 3,309 bytes. Ed25519: public key 32 bytes, signature 64 bytes. The `alg`
  strings are local labels, not registered identifiers.
- **Trusted keys.** Configure your verifier with `trusted_keys` from `vectors.json`. A
  verifier never takes the key it trusts from the receipt. They are test keys from public
  seeds (`build.py`) and protect nothing.

## Accept rule

Accept only if all of these hold:

1. `packet_version` is `"1.0"`.
2. `hash_algo`, if present, is `"sha256"`; `preimage_format`, if present, is
   `"jcs-rfc8785"` or `"jcs-rfc8785-v1"`. A `null` value counts as present.
3. `preimage` has exactly the four fields, with ASCII string values, a non-empty `scope`
   (only `scope` must be non-empty) and a `timestamp` in `YYYY-MM-DDTHH:MM:SS.mmmZ` (digits `0-9`) that names a real instant.
4. `action_ref` is a 64-character lowercase hex string equal to SHA-256 over JCS of the preimage.
5. **Both** algorithms have a valid signature by their trusted key. One of two is a reject.
   One valid entry per algorithm is enough: entries with another `alg` or another key,
   and invalid entries under the trusted key, are ignored. An ignored entry neither
   replaces nor vetoes a valid one; if it could veto, anyone could spoil a good receipt by
   appending junk to it.

Other members of `payload` are allowed, and they are signed with the rest.

Rules 1, 3 (exactly four fields, real instant) and 5 go beyond what the spec requires.

## Vectors

10 `accept` and 28 `reject`. Each signature failure is tested for both algorithms: missing,
bit flipped, untrusted key, another signer behind the trusted `public_key`, and uppercase
hex. So is a
valid and an invalid entry under the trusted key, in both orders. In fourteen `reject`
vectors both signatures verify, and only rules 1 to 4 can refuse.

## Run your own implementation

```
python3 run_command.py --command "<your command>"
```

The command reads one receipt on stdin; exit 0 means accept, anything else reject; 30
seconds at most. You need `run_command.py`, `vectors.json` and your command: the adapter uses
the standard library only, no `cryptography`, no network, and writes a JSON report. A
command that crashes counts as reject, so read the `accept` rows: a command that always
fails still matches 28 of 38.

## Reference verifier and checks

These need `cryptography` with ML-DSA support (tested with 50.0.2).

```
python3 verify.py             # 38/38, exit 0
python3 build.py --check      # vectors.json is what build.py describes
python3 mutants.py            # 21 mutants of the verifier, each changes a verdict
python3 run_command.py --command "python3 reference_command.py"
python3 adapter_mutants.py    # 5 mutants of the adapter, each caught
```

ML-DSA signing in that library is randomized, so `vectors.json` pins the signatures.

A run with `reference_command.py` uses the vectors' author's implementation, not an
independent one.

## Limits

- v1 `action_ref` strings only.
- Of the encoding rules, only uppercase signature hex is tested; key encodings, lengths,
  non-canonical Ed25519 `S` values and composite-signature formats are not.
- Not a JCS conformance test: one vector has a non-ASCII member, and that is all.
- Duplicate JSON member names cannot be sent through `run_command.py` and are not tested.
- The preimage domain rules are tested only by the vectors listed here; other sets in this
  directory cover them.
- This set does not make `action_ref` post-quantum; it tests one signature layer around it.
