"""The billing-commitment worked example must keep its stated outcomes."""

import pathlib
import subprocess
import sys

SCRIPT = (
    pathlib.Path(__file__).resolve().parents[1]
    / "examples"
    / "billing-commitment-worked-example"
    / "cases.py"
)


def test_cases_keep_expected_outcomes():
    run = subprocess.run([sys.executable, "-I", str(SCRIPT)], capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "FAIL" not in run.stdout
    assert "control and case 2 are indistinguishable to the verifier" in run.stdout
