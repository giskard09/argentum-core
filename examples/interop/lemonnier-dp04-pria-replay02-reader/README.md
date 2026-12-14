# Reader for replay 02 "PRIA release" of draft-lemonnier-scitt-decision-provenance-04

## What this is

A separate reader for the PRIA release replay described in Section 11 of
[draft-lemonnier-scitt-decision-provenance-04](https://www.ietf.org/archive/id/draft-lemonnier-scitt-decision-provenance-04.txt).
It was written from:

- the text of -04, Section 11 (iSoluce inclusion takes the exact COSE envelope as its leaf input;
  AAC inclusion takes the SHA-256 of the COSE Sig_structure with empty external AAD);
- RFC 9052 Section 4.4 (Sig_structure);
- RFC 9162 Sections 2.1.1 and 2.1.3.2 (leaf and node hashing, inclusion proof verification);
- the receipt format of draft-ietf-cose-merkle-tree-proofs (header 395 = 1, header 396 `{-1: [[tree_size, leaf_index, path]]}`,
  detached payload = the computed root).

`replay.py` and `verify_receipt.py` from the bundle were neither executed nor read.
The bundle's `requirements.txt` was not installed.

Files:

- `reader.py`: the reader. It needs the Python standard library and `cryptography`, which it uses only for Ed25519.
- `cbor_min.py`: a minimal CBOR decoder and encoder (standard library only).
- `out_mine.json`: the reader's output on the bundle below.

This directory does not contain the bundle. The bundle is the author's data: download it and check its digest.

## Inputs

| Input | Location | SHA-256 |
| --- | --- | --- |
| Replay bundle | https://isoluce.net/scitt-replays-aafc96ca7511/pria-12dec.zip | `af84582ae0fb9ae92481c7405b77de30afdfb4c02b4e2cf4a60a290b8f99af21` |
| Published reference | [Laurent-Lemonnier/agent-evidence-matrix@45fe4b1](https://github.com/Laurent-Lemonnier/agent-evidence-matrix/blob/45fe4b1e2deb03d65770d3b085358c468acb7d4c/records/pria-reference/vectors.json) `records/pria-reference/vectors.json` | `5e75ee6de059b168d7466321385a28ea9336597f26757fb9473709344987f72c` |
| Draft -04 (text) | https://www.ietf.org/archive/id/draft-lemonnier-scitt-decision-provenance-04.txt | `154a2063d6d41b67bad5335f641c53e1933011d49d729831edfdc2e79f0055d6` |

The reader takes its keys from the bundle as follows:

- issuer: `issuer-ed25519.pub.pem`;
- iSoluce: `isoluce-jwks.json`. The reader checks that the receipt kid equals the JWKS kid;
- AAC: `authority.json`. The AAC receipt carries no kid, and the reader checks that it does not.

## Command

Run from this directory:

```sh
mkdir -p /tmp/pria && cd /tmp/pria
curl -fLO https://isoluce.net/scitt-replays-aafc96ca7511/pria-12dec.zip
echo "af84582ae0fb9ae92481c7405b77de30afdfb4c02b4e2cf4a60a290b8f99af21  pria-12dec.zip" | sha256sum -c -
unzip -q pria-12dec.zip -d bundle
cd -
python3 -I reader.py /tmp/pria/bundle/inputs > /tmp/pria/out.json
cmp /tmp/pria/out.json out_mine.json
```

With no second argument, the reference digests are taken from the original statement and held fixed for the three cases.
To take them from the published reference instead:

```sh
curl -fL -o /tmp/pria/vectors.json https://raw.githubusercontent.com/Laurent-Lemonnier/agent-evidence-matrix/45fe4b1e2deb03d65770d3b085358c468acb7d4c/records/pria-reference/vectors.json
echo "5e75ee6de059b168d7466321385a28ea9336597f26757fb9473709344987f72c  /tmp/pria/vectors.json" | sha256sum -c -
python3 -I -c "import json; v=json.load(open('/tmp/pria/vectors.json')); json.dump({'exact_envelope': v['statement_sha256'], 'to_be_signed': v['reference_digest']}, open('/tmp/pria/refs.json', 'w'))"
python3 -I reader.py /tmp/pria/bundle/inputs /tmp/pria/refs.json
```

The verdicts are the same in both modes. Only the `_references.source` line differs.

## Results against the bundle's results.json

Each cell gives this reader's value and then the value in `results.json`.

| Check | Original | Last bit of issuer signature flipped | One payload byte changed |
| --- | --- | --- | --- |
| statement_sha256 | `82d79b10…` / same | `3ce140f0…` / same | `766f4a5f…` / same |
| sig_structure_sha256 | `5840fe6c…` / same | `5840fe6c…` / same | `5400ab52…` / same |
| changed_zero_based_offsets | `[]` / same | `[1235]` / same | `[1140]` / same |
| issuer_signature_valid | true / true | false / false | false / false |
| exact_envelope_reference_matches | true / true | false / false | false / false |
| to_be_signed_reference_matches | true / true | true / true | false / false |
| isoluce_receipt_verifies (size 167) | true / true | false / false | false / false |
| isoluce_size_160_receipt_verifies | true / true | false / false | false / false |
| aac_receipt_verifies | true / true | true / true | false / false |

27 of 27 values agree, and there is no divergence. Both mutations change one bit:

- offset 1235 changes `0x0c` to `0x0d`, the last octet of the issuer signature;
- offset 1140 changes `0x36` to `0x37`.

Recomputed roots, signed by the receipts:

- iSoluce, size 167: `c64c2a33b32be24913c0c00cf4215d976a9257d684c04abb9653a52ffcc68bf9`, path length 7;
- iSoluce, size 160: `716b47ca9e2069706454adbfbe2874ae618a8620a662ea31358571b6d33306c1`, path length 6;
- AAC, tree size 44525, index 44524: `b54da0b6b2092eb902d8d4c18121d6ac53e5f00ed24dc9f4d9524a86665657ba`, path length 10.

The iSoluce private headers -65537 and -65538 equal the tree size and index in the proof.

## Negative controls

These were run on the original statement. Each one fails, as expected:

- iSoluce receipt with the AAC leaf rule (leaf input = ToBeSigned digest);
- AAC receipt with the iSoluce leaf rule (leaf input = exact envelope);
- iSoluce receipt checked with the AAC key, and AAC receipt checked with the iSoluce key;
- issuer signature checked with the iSoluce key;
- issuer signature over a Sig_structure with non-empty external AAD;
- AAC inclusion with the leaf index reduced by one.
- an AAC receipt whose inclusion proof list is empty, and one where it is missing: both are reported as not verified.

The reader also refuses statements and receipts whose `alg` is not EdDSA (-8) or Ed25519 (-19), and its structural checks raise `ValueError` rather than using `assert`.

## What this reader does not check

- Historical authority of any key. All three keys come from the bundle, and the issuer key was not pinned to a separate source.
  - The AAC `key_id` in `authority.json` equals the first 8 bytes of SHA-256 over the public key.
  - The iSoluce kid is not the RFC 7638 thumbprint of the JWK. It was compared for equality only.
- Consistency between the size 160 and size 167 tree heads. The bundle has no consistency proof.
  The six nodes of the size 160 path also appear in the size 167 path, but that is not a consistency proof.
- That the bundled statement equals the statement in the iSoluce log. A request to the `statement_url` in `vectors.json` returned HTTP 429 and was not repeated.
- Receipt timestamps, the CWT claims of the statement, the payload content, and any relation between the AAC and iSoluce logs.

## Starting from the reference alone (Section 10, open question 1)

Verified on these inputs:

- **The digest rule cannot be identified from the reference.** The value `5840fe6c…` does not say which rule produced it.
  - With the target in hand, trying the two known rules identifies it: `5840fe6c…` matches only under the ToBeSigned rule, and `82d79b10…` matches only under the exact-envelope rule.
  - For the signature-flipped statement, the same reference gives a match under one rule and a mismatch under the other. This is the `missing-rule` → `indeterminate` case in `vectors.json`.
- **The iSoluce entry is located from the envelope bytes, not from either reference.** The iSoluce entry id in `vectors.json`
  (`ab776ad42a389176a3ba879e5381e73f861a04f9dedd7f63747e7e29866713b8`) equals the RFC 9162 leaf hash `SHA-256(0x00 || exact envelope)`.
  It is not SHA-256 of the envelope and not the ToBeSigned digest.

Not verified:

- The AAC leaf hash is `SHA-256(0x00 || ToBeSigned digest)` = `9aa3564a4bd725fa…`. This value can be computed from the ToBeSigned reference alone.
- If AAC indexes entries by leaf hash, that reference would locate the AAC entry, though not the statement, since AAC holds only the digest.
- AAC was not queried, and its lookup interface was not examined.
