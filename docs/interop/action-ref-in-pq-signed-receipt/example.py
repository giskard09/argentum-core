"""action_ref inside a receipt signed with ML-DSA-65 and Ed25519.

    python3 example.py --build   # writes example.json (only if absent; --force to overwrite)
    python3 example.py           # verifies example.json and runs the negative checks

Requires the `cryptography` package with ML-DSA support (tested with 50.0.2).
The keys are TEST KEYS derived from fixed public strings (see TEST_SEED_LABELS):
anyone can rebuild the private keys, so they protect nothing and must never be
used outside this example.

ML-DSA signing in `cryptography` is randomized, so example.json pins the
signatures produced once by --build. Verification is deterministic.
"""
import copy
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519, mldsa

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
sys.path.insert(0, str(ROOT))
from jcs import jcs_bytes  # noqa: E402

# The repository's reference implementation of action_ref, loaded by path so that
# importing it does not pull in the rest of the plugin package.
_spec = importlib.util.spec_from_file_location(
    "action_ref_reference", ROOT / "plugins" / "agt_evidence_anchor" / "action_ref.py")
action_ref_reference = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(action_ref_reference)

OUT = HERE / "example.json"

TEST_SEED_LABELS = {
    "ml-dsa-65": "argentum-core docs/interop/action-ref-in-pq-signed-receipt TEST KEY ml-dsa-65 (public seed, never use)",
    "ed25519": "argentum-core docs/interop/action-ref-in-pq-signed-receipt TEST KEY ed25519 (public seed, never use)",
}
REQUIRED_ALGS = ("ml-dsa-65", "ed25519")  # every one must verify; no k-of-n

PREIMAGE = {
    "agent_id": "agent:example-pq-receipt",
    "action_type": "payment.settle",
    "scope": "example:pq-signed-receipt",
    "timestamp": "2026-12-12T16:00:00.000Z",
}

V1_STRING = re.compile(r"[0-9a-f]{64}")
JCS_NAMES = ("jcs-rfc8785", "jcs-rfc8785-v1")
PREIMAGE_KEYS = ("agent_id", "action_type", "scope", "timestamp")
PACKET_VERSION = "1.0"  # this example's policy: the spec lets a v1 verifier reject unknown versions


def test_keys():
    seeds = {alg: hashlib.sha256(label.encode()).digest() for alg, label in TEST_SEED_LABELS.items()}
    return {
        "ml-dsa-65": mldsa.MLDSA65PrivateKey.from_seed_bytes(seeds["ml-dsa-65"]),
        "ed25519": ed25519.Ed25519PrivateKey.from_private_bytes(seeds["ed25519"]),
    }


def action_ref_v1(preimage):
    return hashlib.sha256(jcs_bytes(preimage)).hexdigest()


def build_payload():
    return {
        "packet_version": "1.0",
        "action_ref": action_ref_v1(PREIMAGE),
        "hash_algo": "sha256",
        "preimage_format": "jcs-rfc8785-v1",
        "preimage": dict(PREIMAGE),
    }


def build():
    keys = test_keys()
    payload = build_payload()
    signed = jcs_bytes(payload)
    return {
        "note": "Example only. Keys are test keys from public seeds (example.py, TEST_SEED_LABELS).",
        "signed_bytes": "JCS (RFC 8785) of payload, UTF-8",
        "payload": payload,
        "signatures": [
            {"alg": alg, "public_key": keys[alg].public_key().public_bytes_raw().hex(),
             "signature": keys[alg].sign(signed).hex()}
            for alg in REQUIRED_ALGS
        ],
    }


def check_action_ref(payload):
    """The action_ref check, with the domain rules of the reference implementation.

    Refuses: a packet_version other than "1.0" (this example's policy); hash_algo or
    preimage_format that do not name SHA-256 / RFC 8785 JCS; an action_ref that is not a
    v1 string; a preimage without exactly the four fields; any value outside the profile's
    Domain (compute_action_ref raises OUT_OF_PROFILE_DOMAIN: non-ASCII values, empty
    scope, timestamp grammar or a timestamp that is not a real instant); a digest that
    does not recompute.
    """
    if payload.get("packet_version") != PACKET_VERSION:
        return False, "packet_version is not 1.0"
    if "hash_algo" in payload and payload["hash_algo"] != "sha256":
        return False, "hash_algo present and not sha256"
    if "preimage_format" in payload and payload["preimage_format"] not in JCS_NAMES:
        return False, "preimage_format present and does not name RFC 8785 JCS"
    ref = payload.get("action_ref")
    if not (isinstance(ref, str) and V1_STRING.fullmatch(ref)):
        return False, "action_ref is not a v1 string"
    pre = payload.get("preimage")
    if not (isinstance(pre, dict) and sorted(pre) == sorted(PREIMAGE_KEYS)):
        return False, "preimage does not have exactly the four fields"
    try:
        digest = action_ref_reference.compute_action_ref(*(pre.get(k) for k in PREIMAGE_KEYS))
    except action_ref_reference.OutOfProfileDomainError as e:
        return False, str(e)
    except (TypeError, AttributeError):
        return False, "OUT_OF_PROFILE_DOMAIN: a preimage value is not a string"
    if digest != ref:
        return False, "action_ref does not recompute from the four preimage fields"
    return True, "action_ref recomputed"


def check_signature(alg, public_key_hex, signature_hex, data):
    raw = bytes.fromhex(public_key_hex)
    if alg == "ml-dsa-65":
        key = mldsa.MLDSA65PublicKey.from_public_bytes(raw)
    elif alg == "ed25519":
        key = ed25519.Ed25519PublicKey.from_public_bytes(raw)
    else:
        return False
    try:
        key.verify(bytes.fromhex(signature_hex), data)
        return True
    except InvalidSignature:
        return False


def verify(receipt, trusted):
    """trusted: {alg: public_key_hex}, supplied by the verifier, not read from the receipt.
    Accept only if the action_ref recomputes and EVERY algorithm in REQUIRED_ALGS has a valid
    signature by its trusted key over JCS(payload)."""
    ok, reason = check_action_ref(receipt["payload"])
    if not ok:
        return False, reason
    data = jcs_bytes(receipt["payload"])
    by_alg = {}
    for s in receipt.get("signatures", []):
        by_alg.setdefault(s["alg"], []).append(s)
    for alg in REQUIRED_ALGS:
        sigs = [s for s in by_alg.get(alg, []) if s["public_key"] == trusted[alg]]
        if not sigs:
            return False, "no %s signature by the trusted key" % alg
        if not any(check_signature(alg, trusted[alg], s["signature"], data) for s in sigs):
            return False, "%s signature does not verify" % alg
    return True, "action_ref recomputed; ml-dsa-65 and ed25519 both verify"


def negatives(receipt):
    """Each case must be refused. Built in memory from the published receipt."""
    cases = {}

    r = copy.deepcopy(receipt)
    r["signatures"] = [s for s in r["signatures"] if s["alg"] != "ml-dsa-65"]
    cases["ed25519-only"] = r

    r = copy.deepcopy(receipt)
    r["signatures"] = [s for s in r["signatures"] if s["alg"] != "ed25519"]
    cases["ml-dsa-65-only"] = r

    r = copy.deepcopy(receipt)
    sig = [s for s in r["signatures"] if s["alg"] == "ml-dsa-65"][0]
    b = bytearray.fromhex(sig["signature"])
    b[10] ^= 0x01
    sig["signature"] = b.hex()
    cases["ml-dsa-65-signature-bit-flipped"] = r

    r = copy.deepcopy(receipt)
    sig = [s for s in r["signatures"] if s["alg"] == "ed25519"][0]
    b = bytearray.fromhex(sig["signature"])
    b[10] ^= 0x01
    sig["signature"] = b.hex()
    cases["ed25519-signature-bit-flipped"] = r

    # Changing a preimage field and its action_ref together: action_ref recomputes,
    # but both signatures were over the original payload.
    r = copy.deepcopy(receipt)
    r["payload"]["preimage"]["scope"] = "example:pq-signed-receipt-other"
    r["payload"]["action_ref"] = action_ref_v1(r["payload"]["preimage"])
    cases["preimage-and-action-ref-rewritten"] = r

    # Changing a preimage field only: action_ref no longer recomputes.
    r = copy.deepcopy(receipt)
    r["payload"]["preimage"]["scope"] = "example:pq-signed-receipt-other"
    cases["preimage-changed-action-ref-kept"] = r

    # Signatures are over the payload, so they cover hash_algo; the action_ref check refuses before the signatures are read.
    r = copy.deepcopy(receipt)
    r["payload"]["hash_algo"] = "sha3-256"
    cases["hash-algo-changed"] = r

    # The other accepted name for the same serialization passes the action_ref check, so only
    # the signatures can refuse it: they cover the envelope fields, not just action_ref.
    r = copy.deepcopy(receipt)
    r["payload"]["preimage_format"] = "jcs-rfc8785"
    cases["preimage-format-name-swapped-after-signing"] = r

    # The trusted keys sign payloads that fail the action_ref check. Both signatures verify:
    # valid signatures do not make a receipt pass the action_ref check. Unless the case is
    # about the digest itself, action_ref is SHA-256(JCS(...)) of what the case sends, so
    # the only reason left to refuse is the rule the case names.
    keys = test_keys()
    four = lambda p: {k: p[k] for k in ("agent_id", "action_type", "scope", "timestamp")}

    def signed(name, edit, ref_from="preimage"):
        r = copy.deepcopy(receipt)
        edit(r["payload"])
        pre = r["payload"]["preimage"]
        if ref_from == "preimage":
            r["payload"]["action_ref"] = action_ref_v1(pre)
        elif ref_from == "four":
            r["payload"]["action_ref"] = action_ref_v1(four(pre))
        data = jcs_bytes(r["payload"])
        for s in r["signatures"]:
            s["signature"] = keys[s["alg"]].sign(data).hex()
        cases[name] = r

    def setp(field, value):
        return lambda p: p["preimage"].__setitem__(field, value)

    signed("signed-action-ref-not-recomputable", lambda p: p.__setitem__("action_ref", "0" * 64), ref_from=None)
    signed("signed-hash-algo-sha3", lambda p: p.__setitem__("hash_algo", "sha3-256"))
    signed("signed-packet-version-9.9", lambda p: p.__setitem__("packet_version", "9.9"))
    signed("signed-preimage-three-fields", lambda p: p["preimage"].pop("scope"))
    signed("signed-preimage-fifth-field", setp("extra", "x"), ref_from="four")
    signed("signed-scope-empty", setp("scope", ""))
    signed("signed-agent-id-non-ascii", setp("agent_id", "agent:ejemplo-\u00f1"))
    signed("signed-timestamp-second-precision", setp("timestamp", "2026-12-12T16:00:00Z"))
    signed("signed-timestamp-arabic-indic-digits", setp("timestamp", "\u0662\u0660\u0662\u0666-12-12T16:00:00.000Z"))
    signed("signed-timestamp-not-a-real-instant", setp("timestamp", "2026-02-30T16:00:00.000Z"))
    signed("signed-timestamp-integer", setp("timestamp", 1797091200000))

    # A valid ML-DSA-65 signature by a key the verifier does not trust.
    r = copy.deepcopy(receipt)
    other = mldsa.MLDSA65PrivateKey.from_seed_bytes(hashlib.sha256(b"untrusted test key").digest())
    for s in r["signatures"]:
        if s["alg"] == "ml-dsa-65":
            s["public_key"] = other.public_key().public_bytes_raw().hex()
            s["signature"] = other.sign(jcs_bytes(r["payload"])).hex()
    cases["ml-dsa-65-untrusted-key"] = r
    return cases


def main():
    if "--build" in sys.argv[1:]:
        if OUT.exists() and "--force" not in sys.argv[1:]:
            print("example.json exists; pass --force to overwrite (signatures will change)")
            return 1
        OUT.write_text(json.dumps(build(), indent=2) + "\n", encoding="utf-8")
        print("wrote example.json")
        return 0

    receipt = json.loads(OUT.read_text(encoding="utf-8"))
    keys = test_keys()
    trusted = {alg: keys[alg].public_key().public_bytes_raw().hex() for alg in REQUIRED_ALGS}
    failures = 0

    pinned = {s["alg"]: s["public_key"] for s in receipt["signatures"]}
    if pinned != trusted:
        failures += 1
        print("FAIL  public keys in example.json are not the ones derived from TEST_SEED_LABELS")

    ok, reason = verify(receipt, trusted)
    failures += not ok
    print("%s  %-36s %s" % ("PASS" if ok else "FAIL", "published-receipt", reason))
    print("      action_ref %s" % receipt["payload"]["action_ref"])

    for name, case in negatives(receipt).items():
        ok, reason = verify(case, trusted)
        failures += ok
        print("%s  %-36s refused: %s" % ("FAIL" if ok else "PASS", name, reason) if not ok
              else "FAIL  %-36s accepted, must be refused" % name)

    print("\n%s" % ("all checks pass" if not failures else "%d check(s) failed" % failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
