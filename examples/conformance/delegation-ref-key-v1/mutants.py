"""Mutants for delegation-ref-key-v1. Each one changes how verify.py derives
delegation_ref the way a real implementation could. Two checks per mutant:
  1. the corpus catches it (some vector scores wrong);
  2. the vector that names it in motivating_mutant is among those that catch it.

    python3 mutants.py    # exit 0 iff both checks hold for every mutant
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = (HERE / "verify.py").read_text()

DERIVE = '''def delegation_ref(artifact):
    return hashlib.sha256(jcs_bytes(artifact)).hexdigest()'''


def derive(expr):
    return [(DERIVE, "def delegation_ref(artifact):\n    return hashlib.sha256(jcs_bytes(%s)).hexdigest()" % expr)]


MUTANTS = {
    # Hashes only what it recognizes: delegation_key never enters the hash, so the
    # re-grant collides with the grant whatever key it carries.
    "delegation-key-not-hashed": derive('{k: x for k, x in artifact.items() if k != "delegation_key"}'),
    # Hashes whether a key is present, not its value: two distinct keys collide.
    "key-value-ignored": derive('{k: (True if k == "delegation_key" else x) for k, x in artifact.items()}'),
    # Fills in a default key when the artifact has none: no longer additive, the
    # spec example's delegation_ref changes.
    "missing-key-synthesized": derive('artifact if "delegation_key" in artifact else dict(artifact, delegation_key="")'),
}


def caught_by(src):
    ns = {"__file__": str(HERE / "verify.py"), "__name__": "mutant"}
    exec(compile(src, "verify_mutant.py", "exec"), ns)
    return [v["id"] for v in ns["load_vectors"]() if not ns["score"](v)[0]]


def main():
    bad = 0
    base = caught_by(SRC)
    print("unmutated verifier fails %d vector(s)" % len(base))
    bad += bool(base)
    ns = {"__file__": str(HERE / "verify.py"), "__name__": "mutant"}
    exec(compile(SRC, "verify.py", "exec"), ns)
    motive = {v["motivating_mutant"]: v["id"] for v in ns["load_vectors"]() if v["motivating_mutant"]}
    unknown = set(motive) - set(MUTANTS)
    if unknown:
        print("BAD  vectors name mutants not defined here: %s" % sorted(unknown))
        bad += 1
    for name, edits in MUTANTS.items():
        src = SRC
        for old, new in edits:
            if src.count(old) != 1:
                print("BAD  %s: mutation site not found exactly once" % name)
                bad += 1
                break
            src = src.replace(old, new, 1)
        else:
            hit = caught_by(src)
            own = motive.get(name)
            if not hit:
                print("BAD  %-28s survives every vector" % name)
                bad += 1
            elif own is None or own not in hit:
                print("BAD  %-28s caught by %s, not by its motivating vector %s" % (name, hit, own))
                bad += 1
            else:
                print("OK   %-28s caught by %s" % (name, ", ".join(hit)))
    print("\n%s" % ("all mutants caught by their motivating vector" if not bad else "%d problem(s)" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
