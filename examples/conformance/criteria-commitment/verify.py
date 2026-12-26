#!/usr/bin/env python3
"""criteria-commitment: were the executable acceptance checks fixed before the delivery record?

Offline. Run: python3 verify.py [vectors.json]

The bundle comes from whoever presents the job. `pinned_ref` and `anchors` come from the verifier's
own sources and are never read from the bundle.
"""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from jcs import jcs_bytes  # noqa: E402

COMMIT_TAG = b"mycelium.criteria-commitment:v1:commitment:"
DELIVERY_TAG = b"mycelium.criteria-commitment:v1:delivery:"
OPS = {"contains", "not_contains", "max_bytes"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def commitment_ref(commitment):
    return sha(COMMIT_TAG + jcs_bytes(commitment))


def delivery_ref(record):
    return sha(DELIVERY_TAG + jcs_bytes(record))


def checks_digest(checks):
    return sha(jcs_bytes(checks))


def _checks_are_valid(checks):
    if not isinstance(checks, list) or not checks:
        return False
    for c in checks:
        if not isinstance(c, dict) or set(c) != {"op", "value"} or c["op"] not in tuple(OPS):
            return False
        v = c["value"]
        if c["op"] == "max_bytes":
            if type(v) is not int or not 0 <= v <= 2**53 - 1:
                return False
        elif not isinstance(v, str) or v == "":
            return False
    return True


def run_checks(checks, output):
    for c in checks:
        op, v = c["op"], c["value"]
        if op == "max_bytes" and len(output) > v:
            return "FAIL"
        if op == "contains" and v.encode() not in output:
            return "FAIL"
        if op == "not_contains" and v.encode() in output:
            return "FAIL"
    return "PASS"


def _result(error=None, checks="NOT_BOUND", verdict=None, pinned=False, order="NOT_ESTABLISHED"):
    return {"error": error, "checks": checks, "verdict": verdict, "pinned": pinned, "order": order}


def _order(anchors, c_ref, d_ref):
    """ESTABLISHED only when one outside source dates the commitment strictly before the delivery."""
    if not isinstance(anchors, dict):
        return "NOT_ESTABLISHED"
    t_c, t_d = anchors.get(c_ref), anchors.get(d_ref)
    if type(t_c) is not int or type(t_d) is not int or not t_c < t_d:
        return "NOT_ESTABLISHED"
    return "ESTABLISHED"


def evaluate(bundle, pinned_ref=None, anchors=None):
    try:
        if set(bundle) != {"spec_text", "checks", "commitment", "delivery", "output"}:
            return _result("MALFORMED")
        text = bundle["spec_text"].encode()
        output = bundle["output"].encode()
        checks = bundle["checks"]
        commitment = bundle["commitment"]
        record = bundle["delivery"]
        if not isinstance(commitment, dict) or not isinstance(record, dict):
            return _result("MALFORMED")
        if set(commitment) - {"job_id", "text_sha256", "checks_sha256"}:
            return _result("MALFORMED")
        if not {"job_id", "text_sha256"} <= set(commitment):
            return _result("MALFORMED")
        if set(record) != {"commitment_ref", "output_sha256"}:
            return _result("MALFORMED")
        if not isinstance(commitment["job_id"], str) or commitment["job_id"] == "":
            return _result("MALFORMED")
        c_ref, d_ref = commitment_ref(commitment), delivery_ref(record)
        if not _checks_are_valid(checks):
            return _result("CHECKS_INVALID")
        actual_checks = checks_digest(checks)
    except (KeyError, TypeError, AttributeError, ValueError, RecursionError):
        return _result("MALFORMED")

    if pinned_ref is not None and pinned_ref != c_ref:
        return _result("COMMITMENT_NOT_PINNED")
    if commitment["text_sha256"] != sha(text):
        return _result("TEXT_MISMATCH")
    if record["commitment_ref"] != c_ref:
        return _result("DELIVERY_CITES_OTHER_COMMITMENT")
    if record["output_sha256"] != sha(output):
        return _result("OUTPUT_MISMATCH")

    pinned = pinned_ref is not None
    if "checks_sha256" not in commitment:
        # The verdict is what the presented checks say. Nothing ties them to the job.
        return _result(verdict=run_checks(checks, output), pinned=pinned)
    if commitment["checks_sha256"] != actual_checks:
        return _result("CHECKS_MISMATCH", checks="MISMATCH", pinned=pinned)
    return _result(checks="BOUND", verdict=run_checks(checks, output), pinned=pinned,
                   order=_order(anchors, c_ref, d_ref))


def main(path):
    data = json.loads(Path(path).read_text())
    failures = 0
    for v in data["vectors"]:
        got = evaluate(v["bundle"], v.get("pinned_ref"), v.get("anchors"))
        ok = got == v["expected"]
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'} {v['id']}: " + " ".join(f"{k}={got[k]}" for k in got))
    if not data["vectors"]:
        print("ZERO_CASES")
        return 1
    print(f"{len(data['vectors']) - failures}/{len(data['vectors'])}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).with_name("vectors.json")))
