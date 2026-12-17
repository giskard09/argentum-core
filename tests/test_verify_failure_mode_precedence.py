"""verify-failure-mode-ref: freshness is decided before the signature and the digest.

vectors-precedence.json pins that order and the digest_match=false case. Two mutants of verify.py
(signature and digest looked at first; digest_match ignored) pass vectors.json and fail these.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent / "examples" / "conformance" / "verify-failure-mode-ref-v1"
SRC = (HERE / "verify.py").read_text()
CHECK = '    if not (sig_valid and digest_match):\n        return "verify_invalid"\n'
EXPIRES = '    if expires_at_ms is not None'


def _classify(src):
    body = src[src.index("def classify_verify_attempt"):src.index("def policy_action")]
    ns = {}
    exec(body, ns)
    return ns["classify_verify_attempt"]


def _wrong(classify, name):
    vectors = json.loads((HERE / name).read_text())["vectors"]
    keys = ("fetch_ok", "sig_valid", "digest_match", "issued_at_ms", "expires_at_ms", "ttl_seconds", "now_ms")
    return [v["id"] for v in vectors if classify(*(v["input"][k] for k in keys)) != v["expected_reason"]]


def test_verifier_runs_both_files():
    r = subprocess.run([sys.executable, "-B", "-I", str(HERE / "verify.py")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    for v in json.loads((HERE / "vectors-precedence.json").read_text())["vectors"]:
        assert f"PASS [{v['id']}]" in r.stdout


def _signature_first():
    assert SRC.count(CHECK) == 1 and SRC.count(EXPIRES) == 1
    return SRC.replace(CHECK, "").replace(EXPIRES, CHECK + EXPIRES)


def _digest_ignored():
    assert SRC.count(CHECK) == 1
    return SRC.replace(CHECK, CHECK.replace("(sig_valid and digest_match)", "sig_valid"))


@pytest.mark.parametrize("mutant, caught", [
    (_signature_first, ["expired-by-expires-at-bad-signature-stale", "expired-by-ttl-bad-signature-stale",
                        "expired-by-ttl-bad-digest-stale"]),
    (_digest_ignored, ["fresh-bad-digest-invalid"]),
])
def test_mutants_survive_the_original_vectors_and_fail_the_new_ones(mutant, caught):
    classify = _classify(mutant())
    assert _wrong(classify, "vectors.json") == []
    assert _wrong(classify, "vectors-precedence.json") == caught
