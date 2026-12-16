"""Builds vectors.json for envelope-algorithm-fields-v1.

The rule under test is "Algorithm fields are not committed" in
docs/spec/action-ref.md (added 2026-12-08 in 6066005, version 1.3): a verifier
selects the derivation from the action_ref string, never from hash_algo or
preimage_format, and does not report a receipt as verified when hash_algo is
present and is not "sha256", or preimage_format is present and does not name
RFC 8785 JCS ("jcs-rfc8785" and "jcs-rfc8785-v1" both do).

The tagged texts action-ref-v1.0 and action-ref-v2.0 keep the older sentence
(hash_algo would carry a hash change), so this set is judged against main
from 6066005 on, not against either tag.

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

PREIMAGE = {
    "agent_id": "agent:example-envelope",
    "action_type": "payment.settle",
    "scope": "example:envelope-algorithm-fields",
    "timestamp": "2026-12-12T15:00:00.000Z",
}

V1 = hashlib.sha256(jcs_bytes(PREIMAGE)).hexdigest()
# What a verifier that followed the declared fields would compute instead.
SHA3_OF_JCS = hashlib.sha3_256(jcs_bytes(PREIMAGE)).hexdigest()
PY_DEFAULT_SERIALIZATION = json.dumps(PREIMAGE, sort_keys=True).encode("utf-8")
SHA256_OF_PY_DEFAULT = hashlib.sha256(PY_DEFAULT_SERIALIZATION).hexdigest()


def envelope(action_ref, **fields):
    env = {"packet_version": "1.0", "action_ref": action_ref}
    env.update(fields)
    env["preimage"] = dict(PREIMAGE)
    return env


VECTORS = [
    ("pos-01-canonical-fields", "accept", None,
     "hash_algo sha256 and preimage_format jcs-rfc8785-v1, as in the spec's envelope example.",
     envelope(V1, hash_algo="sha256", preimage_format="jcs-rfc8785-v1")),
    ("pos-02-jcs-rfc8785-name", "accept", "jcs-rfc8785-name-rejected",
     "preimage_format jcs-rfc8785, the other name the spec accepts.",
     envelope(V1, hash_algo="sha256", preimage_format="jcs-rfc8785")),
    ("pos-03-fields-absent", "accept", "absent-fields-rejected",
     "Both fields absent: the rule applies only to fields that are present.",
     envelope(V1)),
    ("neg-01-hash-algo-other-digest-sha256", "reject", "hash-algo-not-checked",
     "hash_algo names another function while action_ref is the correct v1 SHA-256 value. "
     "The digest recomputes, but a present hash_algo that is not sha256 means not verified.",
     envelope(V1, hash_algo="sha3-256", preimage_format="jcs-rfc8785-v1")),
    ("neg-02-preimage-format-other-digest-jcs", "reject", "preimage-format-not-checked",
     "preimage_format names a serialization that is not RFC 8785 JCS while action_ref is the "
     "correct v1 value.",
     envelope(V1, hash_algo="sha256", preimage_format="json-sort-keys")),
    ("neg-03-hash-algo-selects-derivation", "reject", "derivation-from-hash-algo",
     "action_ref is a bare 64-hex string, which selects v1 (SHA-256 over JCS), but it holds "
     "SHA3-256 over JCS, matching the declared hash_algo. A verifier that recomputes with the "
     "declared function reports it verified; the spec forbids recomputing with declared values.",
     envelope(SHA3_OF_JCS, hash_algo="sha3-256", preimage_format="jcs-rfc8785-v1")),
    ("neg-04-preimage-format-selects-serialization", "reject", "serialization-from-preimage-format",
     "action_ref is SHA-256 over Python's default json.dumps(sort_keys=True), which has spaces "
     "after separators, matching the declared preimage_format. A verifier that serializes as "
     "declared reports it verified.",
     envelope(SHA256_OF_PY_DEFAULT, hash_algo="sha256", preimage_format="json-python-default")),
    ("neg-05-hash-algo-case", "reject", "hash-algo-case-folded",
     "hash_algo SHA256 in upper case. The spec names the string sha256; a verifier that "
     "case-folds accepts a value the spec does not name.",
     envelope(V1, hash_algo="SHA256", preimage_format="jcs-rfc8785-v1")),
    ("neg-06-preimage-format-prefix", "reject", "preimage-format-prefix-match",
     "preimage_format jcs-rfc8785-v2 starts with an accepted name but is not one of them.",
     envelope(V1, hash_algo="sha256", preimage_format="jcs-rfc8785-v2")),
    ("neg-07-hash-algo-null", "reject", "null-treated-as-absent",
     "hash_algo present with the value null: present and not sha256.",
     envelope(V1, hash_algo=None, preimage_format="jcs-rfc8785-v1")),
]


def build():
    return {
        "set": "envelope-algorithm-fields-v1",
        "spec": "docs/spec/action-ref.md",
        "spec_revision": "main from 6066005 (version 1.3, 2026-12-08), section 'Algorithm fields are not committed'",
        "not_in": ["action-ref-v1.0", "action-ref-v2.0"],
        "verdicts": ["accept", "reject"],
        "note": "accept = the verifier reports the receipt as verified; reject = it does not. action_ref v1 = SHA-256(JCS(preimage)), selected because the string is bare 64 lowercase hex. "
                "motivating_mutant names the verifier defect each negative is built to catch (see mutants.py).",
        "vectors": [
            {"id": vid, "expected": exp, "motivating_mutant": mut, "description": desc, "envelope": env}
            for vid, exp, mut, desc, env in VECTORS
        ],
    }


def render():
    return json.dumps(build(), indent=2, ensure_ascii=False) + "\n"


def main():
    text = render()
    if "--check" in sys.argv[1:]:
        on_disk = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if on_disk != text:
            print("vectors.json differs from build.py output")
            return 1
        print("vectors.json matches build.py output")
        return 0
    OUT.write_text(text, encoding="utf-8")
    print("wrote %s (%d vectors)" % (OUT.name, len(VECTORS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
