"""Reference verifier for delegation-ref-key-v1.

For each vector it recomputes every hash from the artifacts and checks:
  - both grants carry the seven required fields of docs/spec/delegation-ref.md;
  - first_grant_ref, regrant_ref and revocation_ref equal the recomputed hashes;
  - (first_grant_ref == regrant_ref) equals `expected`;
  - the revocation targets first_grant by revoked_delegation_ref, and whether
    that target equals regrant_ref matches revocation_names_regrant.

    python3 verify.py    # exit 0 iff every vector scores as declared
"""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent.parent))
from jcs import jcs_bytes  # noqa: E402

REQUIRED = ("delegator", "delegatee", "capability", "scope", "expires_at", "policy_version", "version")


def delegation_ref(artifact):
    return hashlib.sha256(jcs_bytes(artifact)).hexdigest()


def revocation_ref(artifact):
    return hashlib.sha256(jcs_bytes(artifact)).hexdigest()


def load_vectors():
    return json.loads((HERE / "vectors.json").read_text())["vectors"]


def score(v):
    problems = []
    for side in ("first_grant", "regrant"):
        missing = [k for k in REQUIRED if k not in v[side]]
        if missing:
            problems.append("%s missing %s" % (side, missing))
    first_ref = delegation_ref(v["first_grant"])
    regrant_ref = delegation_ref(v["regrant"])
    if first_ref != v["first_grant_ref"]:
        problems.append("first_grant_ref does not recompute")
    if regrant_ref != v["regrant_ref"]:
        problems.append("regrant_ref does not recompute")
    if (first_ref == regrant_ref) is not v["expected"]:
        problems.append("same-ref is %s, expected %s" % (first_ref == regrant_ref, v["expected"]))
    rev = v["revocation_artifact"]
    if revocation_ref(rev) != v["revocation_ref"]:
        problems.append("revocation_ref does not recompute")
    if rev.get("revoked_delegation_ref") != first_ref:
        problems.append("revocation does not target first_grant")
    names = rev.get("revoked_delegation_ref") == regrant_ref
    if names is not v["revocation_names_regrant"]:
        problems.append("revocation names regrant: %s, declared %s" % (names, v["revocation_names_regrant"]))
    return (not problems), problems


def main():
    bad = 0
    for v in load_vectors():
        ok, problems = score(v)
        print("%s  %s%s" % ("OK  " if ok else "FAIL", v["id"], "" if ok else "  " + "; ".join(problems)))
        bad += not ok
    print("\n%d vector(s) failed" % bad if bad else "\nall vectors score as declared")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
