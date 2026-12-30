"""Runs any command against envelope-algorithm-fields-v1 and compares its verdicts.

The command reads one receipt envelope (a JSON object) on stdin and answers with
its exit status: 0 = accept (it would report the receipt as verified), anything
else = reject. stdout and stderr are recorded, not interpreted. A command that
does not finish in 30 seconds counts as reject.

This script only transports inputs and compares outputs. The verdict comes from
the command, so a runner who brings their own command runs their own
implementation.

    python3 run_command.py --command "<your command>" [--report PATH]
    python3 run_command.py --command "python3 reference_command.py"   # the reference verifier

Exit 0 iff every vector gets its expected verdict. Report: JSON, one row per vector.
Standard library only. No network.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VECTORS = HERE / "vectors.json"
TIMEOUT = 30


def run(command, envelope):
    data = json.dumps(envelope, separators=(",", ":"), ensure_ascii=False)
    try:
        proc = subprocess.run(command, shell=True, input=data, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def verdict_of(code):
    return "accept" if code == 0 else "reject"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--command", required=True)
    ap.add_argument("--report", default="envelope-algorithm-fields-v1-report.json")
    args = ap.parse_args(argv)

    raw = VECTORS.read_bytes()
    vectors = json.loads(raw)["vectors"]
    rows = []
    for v in vectors:
        code, out, err = run(args.command, v["envelope"])
        got = verdict_of(code)
        rows.append({"id": v["id"], "expected": v["expected"], "got": got, "exit": code,
                     "passed": got == v["expected"], "stdout": out[:200], "stderr": err[:200]})
        print("%s  %-46s expected %-6s got %-6s (exit %d)"
              % ("PASS" if rows[-1]["passed"] else "FAIL", v["id"], v["expected"], got, code))

    passed = sum(r["passed"] for r in rows)
    report = {"set": "envelope-algorithm-fields-v1", "vectors_sha256": hashlib.sha256(raw).hexdigest(),
              "command": args.command, "passed": passed == len(rows), "results": rows}
    Path(args.report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("\n%d/%d vectors give the expected verdict (report: %s)" % (passed, len(rows), args.report))
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
