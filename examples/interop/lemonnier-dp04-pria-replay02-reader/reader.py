#!/usr/bin/env python3
"""Independent reader for replay 02 "PRIA release" (draft-lemonnier-scitt-decision-provenance-04, Section 11).
Written from the text of -04, RFC 9052 (COSE_Sign1, Sig_structure), RFC 9162 (Merkle tree, inclusion proof)
and draft-ietf-cose-merkle-tree-proofs (receipt: detached payload = root; 395 vds=1, 396 {-1: [inclusion proofs]}).
Does not use or read replay.py / verify_receipt.py. Dependencies: stdlib + cryptography (Ed25519 only). CBOR: cbor_min.py.
Usage: python3 -I reader.py INPUTS_DIR [references.json]
"""
import base64, hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cbor_min import loads, dumps, Tag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.exceptions import InvalidSignature

H = lambda b: hashlib.sha256(b).digest()
ED25519_ALGS = (-8, -19)  # EdDSA (RFC 9053), Ed25519 (RFC 9864)


def require(cond, msg):
    # explicit checks: not assert, which python -O removes
    if not cond:
        raise ValueError(msg)

def cose_sign1(raw):
    t = loads(raw)
    require(isinstance(t, Tag) and t.tag == 18 and isinstance(t.val, list) and len(t.val) == 4, "not a tagged (18) COSE_Sign1")
    prot_b, unprot, payload, sig = t.val
    prot = loads(prot_b) if prot_b else {}
    return prot_b, prot, unprot, payload, sig

def sig_structure(prot_b, payload, external_aad=b""):
    # RFC 9052 4.4: ["Signature1", body_protected, external_aad, payload]
    return dumps(["Signature1", prot_b, external_aad, payload])

def ed25519_ok(pub, sig, msg):
    try:
        pub.verify(sig, msg); return True
    except InvalidSignature:
        return False

def rfc9162_root(leaf_index, tree_size, leaf_hash, path):
    # RFC 9162 2.1.3.2
    if leaf_index >= tree_size: return None
    fn, sn, r = leaf_index, tree_size - 1, leaf_hash
    for p in path:
        if sn == 0: return None
        if fn & 1 or fn == sn:
            r = H(b"\x01" + p + r)
            if not fn & 1:
                while not fn & 1 and fn != 0:
                    fn >>= 1; sn >>= 1
        else:
            r = H(b"\x01" + r + p)
        fn >>= 1; sn >>= 1
    return r if sn == 0 else None

def receipt_verifies(receipt_raw, leaf_input, pub):
    prot_b, prot, unprot, payload, sig = cose_sign1(receipt_raw)
    require(prot.get(395) == 1, "vds != 1 (RFC9162_SHA256)")
    require(payload is None, "receipt payload must be detached")
    require(prot.get(1) in ED25519_ALGS, f"receipt alg {prot.get(1)} is not EdDSA/Ed25519")
    vdp = unprot.get(396) if isinstance(unprot, dict) else None
    proofs = vdp.get(-1) if isinstance(vdp, dict) else None
    if not isinstance(proofs, list) or not proofs:
        return False, {"alg": prot.get(1), "proofs": 0}  # fail closed: no inclusion proof, no verification
    det = {"alg": prot.get(1), "proofs": len(proofs)}
    ok_all = True
    for pb in proofs:
        tree_size, idx, path = loads(pb)
        det.update(tree_size=tree_size, index=idx, path_len=len(path))
        # agreement with the private headers, if present
        if -65537 in prot and prot[-65537] != tree_size: det["hdr_tree_size_mismatch"] = prot[-65537]
        if -65538 in prot and prot[-65538] != idx: det["hdr_index_mismatch"] = prot[-65538]
        root = rfc9162_root(idx, tree_size, H(b"\x00" + leaf_input), path)
        if root is None: ok_all = False; continue
        det["root"] = root.hex()
        ok_all &= ed25519_ok(pub, sig, sig_structure(prot_b, root))
    return ok_all, det

def main(d, refs_path=None):
    d = Path(d)
    issuer = load_pem_public_key((d / "issuer-ed25519.pub.pem").read_bytes())
    jwk = json.loads((d / "isoluce-jwks.json").read_text())["keys"][0]
    require(jwk["kty"] == "OKP" and jwk["crv"] == "Ed25519", "iSoluce JWK is not Ed25519")
    isoluce = Ed25519PublicKey.from_public_bytes(base64.urlsafe_b64decode(jwk["x"] + "=" * (-len(jwk["x"]) % 4)))
    aac = Ed25519PublicKey.from_public_bytes(bytes.fromhex(json.loads((d / "authority.json").read_text())["pubkey_hex"]))
    rec = {n: (d / f).read_bytes() for n, f in (("isoluce_167", "isoluce-public-receipt.cose"),
                                                ("isoluce_160", "isoluce-size-160.cose"),
                                                ("aac", "pria-v2-witness-aac-receipt.cose"))}
    # iSoluce receipt kid against the JWKS (key chosen by identifier, not by trial)
    for n in ("isoluce_167", "isoluce_160"):
        require(cose_sign1(rec[n])[1].get(4) == jwk["kid"].encode(), f"kid of {n} != JWKS")
    require(4 not in cose_sign1(rec["aac"])[1], "AAC receipt carries a kid (expected none)")
    orig = (d / "statement.cose").read_bytes()
    pb, _, _, pl, _ = cose_sign1(orig)
    if refs_path:
        refs = json.loads(Path(refs_path).read_text())
        ref_env, ref_tbs = bytes.fromhex(refs["exact_envelope"]), bytes.fromhex(refs["to_be_signed"])
        src = f"references from {refs_path}"
    else:
        ref_env, ref_tbs = H(orig), H(sig_structure(pb, pl))
        src = "references derived from the original statement (held fixed)"
    out = {"_references": {"source": src, "exact_envelope": ref_env.hex(), "to_be_signed": ref_tbs.hex()}}
    for case, f in (("original", "statement.cose"), ("signature_byte_changed", "signature_byte_changed.cose"),
                    ("payload_byte_changed", "payload_byte_changed.cose")):
        raw = (d / f).read_bytes()
        prot_b, prot, unprot, payload, sig = cose_sign1(raw)
        require(prot.get(1) in ED25519_ALGS, f"statement alg {prot.get(1)} is not EdDSA/Ed25519")
        tbs = sig_structure(prot_b, payload)
        r = {"statement_sha256": H(raw).hex(), "sig_structure_sha256": H(tbs).hex(),
             "changed_zero_based_offsets": [i for i in range(min(len(raw), len(orig))) if raw[i] != orig[i]],
             "unprotected_empty": unprot == {}, "alg": prot.get(1),
             "issuer_signature_valid": ed25519_ok(issuer, sig, tbs),
             "exact_envelope_reference_matches": H(raw) == ref_env,
             "to_be_signed_reference_matches": H(tbs) == ref_tbs}
        r["isoluce_receipt_verifies"], r["_isoluce_167"] = receipt_verifies(rec["isoluce_167"], raw, isoluce)
        r["isoluce_size_160_receipt_verifies"], r["_isoluce_160"] = receipt_verifies(rec["isoluce_160"], raw, isoluce)
        r["aac_receipt_verifies"], r["_aac"] = receipt_verifies(rec["aac"], H(tbs), aac)
        out[case] = r
    print(json.dumps(out, indent=2))

if __name__ == "__main__":
    main(*sys.argv[1:])
