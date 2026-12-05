"""Clean-room checker for x402 acceptance record v0 (examples/x402-acceptance-record-cleanroom)."""
import hashlib
import importlib
import json
import sys
from pathlib import Path

import pytest

D = Path(__file__).resolve().parent.parent / "examples" / "x402-acceptance-record-cleanroom"
VECTORS = D / "vectors" / "vectors.json"
VECTORS_SHA256 = "8c20c905ae9af000f9664ee78bf73a6ac2c47f501c221789b835121a0af16ec5"

sys.path.insert(0, str(D / "checker"))
x402ar = importlib.import_module("x402ar")
run = importlib.import_module("run")


def _score(mutation=None):
    x402ar.MUTATION = mutation
    try:
        data = json.loads(VECTORS.read_bytes())
        return sum(not run.compare(v["expect"], x402ar.verify(run.decode_inputs(v["inputs"])))
                   for v in data["vectors"]), len(data["vectors"])
    finally:
        x402ar.MUTATION = None


def test_vectors_pinned():
    assert hashlib.sha256(VECTORS.read_bytes()).hexdigest() == VECTORS_SHA256


def test_frozen_score():
    assert _score() == (127, 127)


def test_checker_is_frozen_or_r1():
    # the checker is either the frozen source or the r1 documented in R1.md
    h = hashlib.sha256((D / "checker" / "x402ar.py").read_bytes()).hexdigest()
    assert h + "  x402ar.py" in (D / "FREEZE.txt").read_text() or h in (D / "R1.md").read_text()


@pytest.mark.parametrize("mutation,expected", [
    ("eip712_no_domain", 85), ("ed25519_no_equation", 125), ("no_precedes", 125),
    ("ed25519_no_order", 124), ("no_offer_match", 125), ("no_authority", 119),
])
def test_mutation_lowers_score(mutation, expected):
    ok, n = _score(mutation)
    assert ok < n and ok == expected
