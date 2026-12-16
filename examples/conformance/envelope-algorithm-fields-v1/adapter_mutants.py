"""Mutants for run_command.py. The adapter only transports and compares, so each
mutant breaks one of those two jobs. Every mutant must change the adapter's
outcome for at least one of these commands:

  reference      python3 reference_command.py      adapter must exit 0
  always-accept  exits 0 on any input              adapter must exit 1
  always-reject  exits 1 on any input              adapter must exit 1

    python3 adapter_mutants.py    # exit 0 iff the unmutated adapter gives those
                                  # outcomes and every mutant is caught
"""
import contextlib
import io
import os
import shlex
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = (HERE / "run_command.py").read_text()
PY = shlex.quote(sys.executable) + " -I -B"

COMMANDS = {
    "reference": (PY + " " + shlex.quote(str(HERE / "reference_command.py")), 0),
    "always-accept": (PY + " -c 'import sys; sys.stdin.read(); sys.exit(0)'", 1),
    "always-reject": (PY + " -c 'import sys; sys.stdin.read(); sys.exit(1)'", 1),
}

MUTANTS = {
    "exit-status-ignored": ('return "accept" if code == 0 else "reject"', 'return "accept"'),
    "exit-status-inverted": ('return "accept" if code == 0 else "reject"', 'return "accept" if code != 0 else "reject"'),
    "expected-not-compared": ('"passed": got == v["expected"]', '"passed": True'),
    "stdin-not-sent": ("input=data,", 'input="",'),
    "only-positives-compared": ('"passed": got == v["expected"]', '"passed": got == v["expected"] or v["expected"] == "reject"'),
}


def outcomes(src):
    ns = {"__file__": str(HERE / "run_command.py"), "__name__": "mutant"}
    exec(compile(src, "run_command_mutant.py", "exec"), ns)
    got = {}
    with tempfile.TemporaryDirectory() as tmp:
        for name, (cmd, _) in COMMANDS.items():
            with contextlib.redirect_stdout(io.StringIO()):
                got[name] = ns["main"](["--command", cmd, "--report", os.path.join(tmp, name + ".json")])
    return got


def main():
    bad = 0
    want = {name: exp for name, (_, exp) in COMMANDS.items()}
    base = outcomes(SRC)
    print("unmutated adapter: %s (want %s)" % (base, want))
    bad += base != want
    for name, (old, new) in MUTANTS.items():
        if SRC.count(old) != 1:
            print("BAD  %s: mutation site not found exactly once" % name)
            bad += 1
            continue
        got = outcomes(SRC.replace(old, new, 1))
        diff = [c for c in want if got[c] != want[c]]
        if diff:
            print("OK   %-26s caught by command(s) %s" % (name, ", ".join(diff)))
        else:
            print("BAD  %-26s survives all three commands" % name)
            bad += 1
    print("\n%s" % ("adapter mutants all caught" if not bad else "%d problem(s)" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
