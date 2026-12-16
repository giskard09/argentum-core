"""Mutants for envelope-algorithm-fields-v1. Each one breaks one rule of verify.py
the way a real verifier could. Two checks per mutant:
  1. the corpus catches it (some vector gets the wrong verdict);
  2. the vector that names it in motivating_mutant is among those that catch it.

    python3 mutants.py    # exit 0 iff both checks hold for every mutant
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = (HERE / "verify.py").read_text()

HASH_CHECK = 'if "hash_algo" in env and env["hash_algo"] != "sha256":'
FORMAT_CHECK = 'if "preimage_format" in env and env["preimage_format"] not in JCS_NAMES:'
DIGEST = 'digest = hashlib.sha256(jcs_bytes(env["preimage"])).hexdigest()'

MUTANTS = {
    "hash-algo-not-checked": [(HASH_CHECK, "if False:")],
    "preimage-format-not-checked": [(FORMAT_CHECK, "if False:")],
    # Trusts hash_algo: no rejection, and recomputes with the declared function.
    "derivation-from-hash-algo": [
        (HASH_CHECK, "if False:"),
        (DIGEST, 'digest = hashlib.new(env.get("hash_algo") or "sha256", jcs_bytes(env["preimage"])).hexdigest()'),
    ],
    # Trusts preimage_format: no rejection, and serializes as declared.
    "serialization-from-preimage-format": [
        (FORMAT_CHECK, "if False:"),
        (DIGEST, 'digest = hashlib.sha256(json.dumps(env["preimage"], sort_keys=True).encode() '
                 'if env.get("preimage_format") == "json-python-default" else jcs_bytes(env["preimage"])).hexdigest()'),
    ],
    "hash-algo-case-folded": [
        (HASH_CHECK, 'if "hash_algo" in env and str(env["hash_algo"]).lower() != "sha256":'),
    ],
    "preimage-format-prefix-match": [
        (FORMAT_CHECK, 'if "preimage_format" in env and not str(env["preimage_format"]).startswith("jcs-rfc8785"):'),
    ],
    "jcs-rfc8785-name-rejected": [
        ('JCS_NAMES = ("jcs-rfc8785", "jcs-rfc8785-v1")', 'JCS_NAMES = ("jcs-rfc8785-v1",)'),
    ],
    "absent-fields-rejected": [
        (HASH_CHECK, 'if env.get("hash_algo") != "sha256":'),
    ],
    "null-treated-as-absent": [
        (HASH_CHECK, 'if env.get("hash_algo") is not None and env["hash_algo"] != "sha256":'),
    ],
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
                print("BAD  %-36s survives every vector" % name)
                bad += 1
            elif own is None or own not in hit:
                print("BAD  %-36s caught by %s, not by its motivating vector %s" % (name, hit, own))
                bad += 1
            else:
                print("OK   %-36s caught by %s" % (name, ", ".join(hit)))
    print("\n%s" % ("all mutants caught by their motivating vector" if not bad else "%d problem(s)" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
