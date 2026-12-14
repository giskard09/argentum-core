"""CI gate for examples/conformance/order-substitution-v1: the builder reproduces
vectors.json, the reference verifier scores every vector as declared, and each
mutant of the derivation is caught by the vector that names it."""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SET = os.path.join(ROOT, "examples", "conformance", "order-substitution-v1")


@pytest.mark.parametrize("args", [["build.py", "--check"], ["verify.py"], ["mutants.py"]])
def test_script_exits_zero(args):
    r = subprocess.run([sys.executable, "-I", "-B"] + args, cwd=SET, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
