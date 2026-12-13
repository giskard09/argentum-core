"""Builds vectors.json for delegation-ref-key-v1.

The rule under test is "`delegation_key` (additive, optional)" in
docs/spec/delegation-ref.md (added on main 2026-12-12; not in the tag
delegation-ref-v1.0). delegation_ref is SHA-256(JCS(delegation_artifact)).
The required fields say what is granted, not which grant event it is, so two
grants with the same fields and no delegation_key share one delegation_ref,
and a revocation that names the first by revoked_delegation_ref
(docs/spec/revocation-ref.md) also names the second. A client-generated
delegation_key enters the hash and separates them.

Each vector holds two grants (first_grant, regrant) and one revocation of
first_grant by revoked_delegation_ref. `expected` is true when the two grants
must share a delegation_ref. revocation_names_regrant is then true as well:
the revocation's target equals the regrant's delegation_ref.

Deterministic: stdlib plus this repository's jcs.py, no clock, no randomness.

    python3 build.py          # rewrites vectors.json
    python3 build.py --check  # exit 1 if vectors.json on disk differs
"""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent.parent))
from jcs import jcs_bytes  # noqa: E402

OUT = HERE / "vectors.json"

# The example artifact of docs/spec/delegation-ref.md (Derivation section).
GRANT = {
    "capability": "payment.send",
    "delegatee": "pioneer-agent-001",
    "delegator": "giskard-self",
    "expires_at": "2026-05-27T00:00:00.000Z",
    "policy_version": "2026-05-01",
    "scope": "mycelium:payment",
    "version": "delegation-ref-v1",
}
SPEC_EXAMPLE_REF = "69e672d1ba7484e3620d4d4ed9b366c4d4c8b203c4176f60f000e2b793761ffb"

KEY_FIRST = "dlg_7c1e9a40b2d35f68"
KEY_REGRANT = "dlg_e48b0f13a9c6d257"


def ref(obj):
    return hashlib.sha256(jcs_bytes(obj)).hexdigest()


def grant(**extra):
    g = dict(GRANT)
    g.update(extra)
    return dict(sorted(g.items()))


def revocation_of(first_ref):
    return dict(sorted({
        "reason": "grant_withdrawn",
        "revocation_key": "rev_dlg_key_v1_001",
        "revoked_at": "2026-05-25T09:00:00.000Z",
        "revoked_delegation_ref": first_ref,
        "revoker": "giskard-self",
        "scope": GRANT["scope"],
        "version": "revocation-ref-v1",
    }.items()))


CASES = [
    ("col-01-identical-no-key", True, "missing-key-synthesized",
     "Grant revoked, then issued again with the same seven fields and no delegation_key. "
     "Both grants hash to the spec example's delegation_ref, so the revocation of the first "
     "also names the second. This is the collision the field exists for; the vector documents "
     "it and checks that an artifact without delegation_key keeps its pre-existing hash.",
     grant(), grant()),
    ("key-02-distinct-keys", False, "key-value-ignored",
     "Same seven fields, a different delegation_key on each grant: two delegation_refs, and the "
     "revocation of the first does not name the second.",
     grant(delegation_key=KEY_FIRST), grant(delegation_key=KEY_REGRANT)),
    ("key-03-key-on-regrant-only", False, "delegation-key-not-hashed",
     "First grant issued before the field existed (no delegation_key); the regrant carries one. "
     "Two delegation_refs: the first keeps the spec example's hash, the regrant's differs.",
     grant(), grant(delegation_key=KEY_REGRANT)),
    ("key-04-key-reused", True, None,
     "Same seven fields and the same delegation_key on both grants: one delegation_ref, as without "
     "the field. The key separates grants only when the issuer does not reuse it.",
     grant(delegation_key=KEY_FIRST), grant(delegation_key=KEY_FIRST)),
]


def build():
    vectors = []
    for vid, same, mutant, desc, first, regrant in CASES:
        first_ref, regrant_ref = ref(first), ref(regrant)
        assert (first_ref == regrant_ref) is same, vid
        if "delegation_key" not in first:
            assert first_ref == SPEC_EXAMPLE_REF, vid
        rev = revocation_of(first_ref)
        vectors.append({
            "id": vid,
            "description": desc,
            "expected": same,
            "motivating_mutant": mutant,
            "first_grant": first,
            "first_grant_ref": first_ref,
            "regrant": regrant,
            "regrant_ref": regrant_ref,
            "revocation_artifact": rev,
            "revocation_ref": ref(rev),
            "revocation_names_regrant": rev["revoked_delegation_ref"] == regrant_ref,
        })
    return {
        "set": "delegation-ref-key-v1",
        "spec": "docs/spec/delegation-ref.md, section `delegation_key` (additive, optional), on main "
                "from 2026-12-12; not in tag delegation-ref-v1.0",
        "derivation": "delegation_ref = lowercase hex SHA-256 of the RFC 8785 JCS bytes of the "
                      "delegation artifact, every member included",
        "expected": "true iff first_grant_ref == regrant_ref",
        "vectors": vectors,
    }


def render():
    return json.dumps(build(), indent=2, ensure_ascii=False) + "\n"


def main():
    text = render()
    if "--check" in sys.argv[1:]:
        if OUT.read_text() != text:
            print("vectors.json differs from build.py output")
            return 1
        print("vectors.json matches build.py")
        return 0
    OUT.write_text(text)
    print("wrote %s (%d vectors)" % (OUT.name, len(build()["vectors"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
