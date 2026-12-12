"""Reference verifier for envelope-algorithm-fields-v1.

Rule: docs/spec/action-ref.md, "Algorithm fields are not committed" (main from
6066005). The derivation comes from the action_ref string; hash_algo and
preimage_format, when present, can only stop a verdict of verified, never pick
a hash function or a serialization.

This verifier covers v1 strings only (bare 64 lowercase hex). A v2: string is
reported reject here because this set has no v2 vector, not because v2
is invalid.

Usage: python3 verify.py      exit 0 iff every vector gets its expected verdict
"""
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent.parent))
from jcs import jcs_bytes  # noqa: E402

V1_STRING = re.compile(r"[0-9a-f]{64}")
JCS_NAMES = ("jcs-rfc8785", "jcs-rfc8785-v1")


def verify_envelope(env):
    """Return (verdict, reason). verdict is "accept" or "reject"."""
    if "hash_algo" in env and env["hash_algo"] != "sha256":
        return "reject", "hash_algo present and not sha256"
    if "preimage_format" in env and env["preimage_format"] not in JCS_NAMES:
        return "reject", "preimage_format present and does not name RFC 8785 JCS"
    ref = env.get("action_ref")
    if not (isinstance(ref, str) and V1_STRING.fullmatch(ref)):
        return "reject", "action_ref is not a v1 string"
    digest = hashlib.sha256(jcs_bytes(env["preimage"])).hexdigest()
    if digest != ref:
        return "reject", "recomputed v1 digest differs"
    return "accept", "v1 digest recomputed from the preimage"


def load_vectors():
    with open(HERE / "vectors.json", encoding="utf-8") as f:
        return json.load(f)["vectors"]


def score(v):
    verdict, reason = verify_envelope(v["envelope"])
    return verdict == v["expected"], verdict, reason


def main():
    failures = 0
    vectors = load_vectors()
    for v in vectors:
        ok, verdict, reason = score(v)
        failures += not ok
        print("%s  %-46s %-12s %s" % ("PASS" if ok else "FAIL", v["id"], verdict, reason))
    print("\n%d/%d vectors give the expected verdict" % (len(vectors) - failures, len(vectors)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
