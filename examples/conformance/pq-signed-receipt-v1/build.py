"""Builds vectors.json for pq-signed-receipt-v1.

    python3 build.py           # writes vectors.json only if absent (--force to overwrite)
    python3 build.py --check   # exit 1 if vectors.json differs from what this script describes

Keys are TEST KEYS derived from fixed public strings: they protect nothing.
ML-DSA signing in `cryptography` is randomized, so vectors.json pins the signatures.
--check therefore rebuilds everything and compares all of it except ML-DSA signature
bytes, for which it checks that the pinned one verifies, or fails, like the rebuilt one.
"""
import copy
import hashlib
import json
import sys

from cryptography.hazmat.primitives.asymmetric import ed25519, mldsa

from verify import PREIMAGE_KEYS, REQUIRED_ALGS, VECTORS, check_signature, jcs_bytes

LABEL = "argentum-core examples/conformance/pq-signed-receipt-v1 TEST KEY %s (public seed, never use)"
UNTRUSTED = "argentum-core examples/conformance/pq-signed-receipt-v1 UNTRUSTED TEST KEY %s"
PREIMAGE = {"agent_id": "agent:example-pq-receipt", "action_type": "payment.settle",
            "scope": "example:pq-signed-receipt", "timestamp": "2026-12-12T16:00:00.000Z"}


def key(alg, label=LABEL):
    seed = hashlib.sha256((label % alg).encode()).digest()
    if alg == "ml-dsa-65":
        return mldsa.MLDSA65PrivateKey.from_seed_bytes(seed)
    return ed25519.Ed25519PrivateKey.from_private_bytes(seed)


def pub(k):
    return k.public_key().public_bytes_raw().hex()


def ref(pre):
    return hashlib.sha256(jcs_bytes(pre)).hexdigest()


def entry(alg, payload, label=LABEL):
    k = key(alg, label)
    return {"alg": alg, "public_key": pub(k), "signature": k.sign(jcs_bytes(payload)).hex()}


def signed(payload):
    return {"payload": payload, "signatures": [entry(a, payload) for a in REQUIRED_ALGS]}


def base_payload():
    return {"packet_version": "1.0", "action_ref": ref(PREIMAGE), "hash_algo": "sha256",
            "preimage_format": "jcs-rfc8785-v1", "preimage": dict(PREIMAGE)}


def sig_of(r, alg):
    return next(s for s in r["signatures"] if s["alg"] == alg)


def flip(hexsig):
    b = bytearray.fromhex(hexsig)
    b[10] ^= 1
    return b.hex()


def vectors():
    out = []

    def add(name, expected, description, receipt):
        out.append({"id": name, "expected": expected, "description": description, "envelope": receipt})

    base = signed(base_payload())
    add("pos-01-both-signatures", "accept", "Both trusted signatures over JCS(payload).", base)

    p = base_payload()
    p["preimage_format"] = "jcs-rfc8785"
    add("pos-02-jcs-rfc8785-name", "accept", "The other accepted serialization name, signed as sent.", signed(p))

    r = copy.deepcopy(base)
    r["signatures"].reverse()
    add("pos-03-signature-order", "accept", "Order of the signatures carries no meaning.", r)

    r = copy.deepcopy(base)
    r["signatures"] = [entry(a, r["payload"], UNTRUSTED) for a in REQUIRED_ALGS] + r["signatures"]
    add("pos-04-extra-untrusted-signatures", "accept",
        "Signatures by keys that are not trusted are ignored, they do not replace or veto the trusted ones.", r)

    for alg in REQUIRED_ALGS:
        for order in ("valid-first", "invalid-first"):
            r = copy.deepcopy(base)
            good = sig_of(r, alg)
            bad = dict(good, signature=flip(good["signature"]))
            i = r["signatures"].index(good)
            r["signatures"][i:i + 1] = [good, bad] if order == "valid-first" else [bad, good]
            add("pos-%02d-%s-duplicate-%s" % (len(out) + 1, alg, order), "accept",
                "Two %s entries with the trusted key, one valid and one not." % alg, r)

    p = base_payload()
    del p["hash_algo"], p["preimage_format"]
    add("pos-%02d-optional-fields-absent" % (len(out) + 1), "accept", "Without hash_algo and preimage_format.", signed(p))

    p = base_payload()
    p["note"] = "caf\u00e9 \u20ac"
    add("pos-%02d-extra-payload-member-non-ascii" % (len(out) + 1), "accept",
        "Another payload member, non-ASCII: signed as RFC 8785 serializes it (literal UTF-8).", signed(p))

    n = [0]

    def neg(slug, description, receipt):
        n[0] += 1
        add("neg-%02d-%s" % (n[0], slug), "reject", description, receipt)

    for alg, other in zip(REQUIRED_ALGS, reversed(REQUIRED_ALGS)):
        r = copy.deepcopy(base)
        r["signatures"] = [sig_of(r, other)]
        neg(other + "-only", "The %s signature is missing." % alg, r)

        r = copy.deepcopy(base)
        sig_of(r, alg)["signature"] = flip(sig_of(r, alg)["signature"])
        neg(alg + "-signature-bit-flipped", "One bit of the %s signature flipped." % alg, r)

        r = copy.deepcopy(base)
        sig_of(r, alg).update(entry(alg, r["payload"], UNTRUSTED))
        neg(alg + "-untrusted-key", "A valid %s signature by a key that is not trusted, sent with its key." % alg, r)

        r = copy.deepcopy(base)
        sig_of(r, alg)["signature"] = entry(alg, r["payload"], UNTRUSTED)["signature"]
        neg(alg + "-trusted-key-named-other-signer", "public_key is the trusted one, the %s signature is by another key." % alg, r)

    for alg in REQUIRED_ALGS:
        r = copy.deepcopy(base)
        sig_of(r, alg)["signature"] = sig_of(r, alg)["signature"].upper()
        neg(alg + "-signature-uppercase-hex", "The %s signature bytes are right but written in uppercase hex." % alg, r)

    r = copy.deepcopy(base)
    r["signatures"] = []
    neg("no-signatures", "Empty signature list.", r)

    r = copy.deepcopy(base)
    r["payload"]["preimage"]["scope"] = "example:pq-signed-receipt-other"
    r["payload"]["action_ref"] = ref(r["payload"]["preimage"])
    neg("preimage-and-action-ref-rewritten", "Recomputes, but both signatures are over the original payload.", r)

    r = copy.deepcopy(base)
    r["payload"]["preimage"]["scope"] = "example:pq-signed-receipt-other"
    neg("preimage-changed-action-ref-kept", "action_ref no longer recomputes.", r)

    r = copy.deepcopy(base)
    r["payload"]["preimage_format"] = "jcs-rfc8785"
    neg("preimage-format-swapped-after-signing", "Passes the action_ref check; only the signatures cover this.", r)

    def sent(slug, description, edit, ref_from="preimage"):
        """The trusted keys sign a payload that fails the action_ref check."""
        p = base_payload()
        edit(p)
        if ref_from == "preimage":
            p["action_ref"] = ref(p["preimage"])
        elif ref_from == "four":
            p["action_ref"] = ref({k: p["preimage"][k] for k in PREIMAGE_KEYS})
        neg(slug, description + " Both signatures verify.", signed(p))

    def setp(field, value):
        return lambda p: p["preimage"].__setitem__(field, value)

    def setf(field, value):
        return lambda p: p.__setitem__(field, value)

    sent("signed-action-ref-not-recomputable", "action_ref is all zeros.", setf("action_ref", "0" * 64), None)
    sent("signed-hash-algo-sha3", "hash_algo sha3-256.", setf("hash_algo", "sha3-256"))
    sent("signed-packet-version-9.9", "packet_version 9.9.", setf("packet_version", "9.9"))
    sent("signed-preimage-three-fields", "Preimage without scope.", lambda p: p["preimage"].pop("scope"))
    sent("signed-preimage-fifth-field", "A fifth preimage field, not committed by action_ref.", setp("extra", "x"), "four")
    sent("signed-scope-empty", "Empty scope.", setp("scope", ""))
    sent("signed-agent-id-non-ascii", "Non-ASCII agent_id.", setp("agent_id", "agent:ejemplo-\u00f1"))
    sent("signed-timestamp-second-precision", "Timestamp without milliseconds.", setp("timestamp", "2026-12-12T16:00:00Z"))
    sent("signed-timestamp-arabic-indic-digits", "Year in Arabic-Indic digits.", setp("timestamp", "\u0662\u0660\u0662\u0666-12-12T16:00:00.000Z"))
    sent("signed-timestamp-not-a-real-instant", "30 February.", setp("timestamp", "2026-02-30T16:00:00.000Z"))
    sent("signed-timestamp-integer", "Integer timestamp.", setp("timestamp", 1797091200000))
    sent("signed-preimage-format-unknown", "preimage_format cbor.", setf("preimage_format", "cbor"))
    sent("signed-hash-algo-null", "hash_algo null: a null member is present.", setf("hash_algo", None))
    sent("signed-action-ref-uppercase", "action_ref in uppercase hex.", setf("action_ref", ref(PREIMAGE).upper()), None)
    return out


def document():
    return {
        "set": "pq-signed-receipt-v1",
        "spec": "docs/spec/action-ref.md",
        "note": "accept = the verifier reports the receipt as verified. The signature rules are this set's policy, not part of the spec. Keys are test keys from public seeds (build.py).",
        "signed_bytes": "JCS (RFC 8785) of payload, UTF-8",
        "required_algorithms": list(REQUIRED_ALGS),
        "trusted_keys": {a: pub(key(a)) for a in REQUIRED_ALGS},
        "vectors": vectors(),
    }


def masked(doc, built_doc):
    """Replace ML-DSA signature bytes by whether they verify under their own public_key."""
    d = copy.deepcopy(doc)
    for v in d["vectors"]:
        data = jcs_bytes(v["envelope"]["payload"])
        for s in v["envelope"]["signatures"]:
            if s["alg"] == "ml-dsa-65":
                s["signature"] = [len(s["signature"]), check_signature(s["alg"], s["public_key"], s["signature"], data)]
    return d


def main():
    built = document()
    if "--check" in sys.argv[1:]:
        on_disk = json.loads(VECTORS.read_text(encoding="utf-8"))
        same = masked(on_disk, built) == masked(built, built)
        print("vectors.json matches" if same else "vectors.json DIFFERS")
        return 0 if same else 1
    if VECTORS.exists() and "--force" not in sys.argv[1:]:
        print("vectors.json exists; pass --force to overwrite (ML-DSA signatures will change)")
        return 1
    VECTORS.write_text(json.dumps(built, indent=2) + "\n", encoding="utf-8")
    print("wrote vectors.json (%d vectors)" % len(built["vectors"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
