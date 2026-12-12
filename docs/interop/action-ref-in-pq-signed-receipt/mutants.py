"""Mutants for example.py: each removes one rule of verify() and must make the run fail,
with at least one negative case accepted.

    python3 mutants.py    # exit 0 iff every mutant is caught
"""
import sys, io, contextlib
from pathlib import Path
HERE = Path(__file__).resolve().parent; SRC = (HERE / "example.py").read_text()
LOOP = '''    for alg in REQUIRED_ALGS:
        sigs = [s for s in by_alg.get(alg, []) if s["public_key"] == trusted[alg]]
        if not sigs:
            return False, "no %s signature by the trusted key" % alg
        if not any(check_signature(alg, s["public_key"], s["signature"], data) for s in sigs):
            return False, "%s signature does not verify" % alg
'''
M = {
 "one-of-n-suffices": (LOOP, '''    if not any(check_signature(alg, s["public_key"], s["signature"], data)
               for alg in REQUIRED_ALGS for s in by_alg.get(alg, []) if s["public_key"] == trusted[alg]):
        return False, "no signature verifies"
'''),
 "action-ref-not-checked": ('    ok, reason = check_action_ref(receipt["payload"])\n', '    ok, reason = True, ""\n'),
 "key-taken-from-receipt": ('if s["public_key"] == trusted[alg]]', ']'),
}
bad = 0
for name, (old, new) in M.items():
    assert SRC.count(old) == 1, name
    ns = {"__file__": str(HERE / "example.py"), "__name__": "mut"}
    exec(compile(SRC.replace(old, new, 1), "m.py", "exec"), ns)
    with contextlib.redirect_stdout(io.StringIO()) as out:
        sys.argv = ["example.py"]; rc = ns["main"]()
    accepted = [l.split()[1] for l in out.getvalue().splitlines() if "accepted, must be refused" in l]
    print("OK " if rc == 1 and accepted else "BAD", name, "->", accepted); bad += not (rc == 1 and accepted)
sys.exit(1 if bad else 0)
