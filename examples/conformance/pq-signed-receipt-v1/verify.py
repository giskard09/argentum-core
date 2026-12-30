"""Reference verifier for pq-signed-receipt-v1.

A receipt is {"payload": {...}, "signatures": [{"alg", "public_key", "signature"}, ...]}.
The trusted keys come from the verifier (vectors.json "trusted_keys"), never from the receipt.

    python3 verify.py    # every vector, exit 0 iff all verdicts match

Needs the `cryptography` package with ML-DSA support (tested with 50.0.2). To run your own
verifier without it, use run_command.py.
"""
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

_spec = importlib.util.spec_from_file_location(
    "action_ref_reference", ROOT / "plugins" / "agt_evidence_anchor" / "action_ref.py")
action_ref_reference = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(action_ref_reference)

VECTORS = HERE / "vectors.json"
REQUIRED_ALGS = ("ml-dsa-65", "ed25519")
PREIMAGE_KEYS = ("agent_id", "action_type", "scope", "timestamp")
JCS_NAMES = ("jcs-rfc8785", "jcs-rfc8785-v1")
V1_STRING = re.compile(r"[0-9a-f]{64}")
LOWER_HEX = re.compile(r"(?:[0-9a-f]{2})+")
TRUSTED = json.loads(VECTORS.read_text(encoding="utf-8"))["trusted_keys"] if VECTORS.exists() else {}


def check_action_ref(payload):
    if not isinstance(payload, dict):
        return False, "no payload object"
    if payload.get("packet_version") != "1.0":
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
    cls = mldsa.MLDSA65PublicKey if alg == "ml-dsa-65" else ed25519.Ed25519PublicKey
    if not (isinstance(signature_hex, str) and LOWER_HEX.fullmatch(signature_hex)):
        return False
    try:
        cls.from_public_bytes(bytes.fromhex(public_key_hex)).verify(bytes.fromhex(signature_hex), data)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def verify_envelope(receipt, trusted):
    """("accept"|"reject", reason)."""
    ok, reason = check_action_ref(receipt.get("payload"))
    if not ok:
        return "reject", reason
    data = jcs_bytes(receipt["payload"])
    sigs = [s for s in receipt.get("signatures") or [] if isinstance(s, dict)]
    for alg in REQUIRED_ALGS:
        mine = [s for s in sigs if s.get("alg") == alg and s.get("public_key") == trusted[alg]]
        if not mine:
            return "reject", "no %s signature by the trusted key" % alg
        if not any(check_signature(alg, trusted[alg], s.get("signature"), data) for s in mine):
            return "reject", "%s signature does not verify" % alg
    return "accept", "action_ref recomputed; ml-dsa-65 and ed25519 both verify"


def main():
    doc = json.loads(VECTORS.read_text(encoding="utf-8"))
    bad = 0
    for v in doc["vectors"]:
        got, reason = verify_envelope(v["envelope"], doc["trusted_keys"])
        bad += got != v["expected"]
        print("%s  %-46s %-6s %s" % ("PASS" if got == v["expected"] else "FAIL", v["id"], got, reason))
    print("\n%d/%d vectors give the expected verdict" % (len(doc["vectors"]) - bad, len(doc["vectors"])))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
