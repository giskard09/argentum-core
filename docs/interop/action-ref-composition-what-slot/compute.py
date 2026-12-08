"""Produce values.json for this note.

Computes action_ref (v1) with this repository's reference implementation for an
illustrative mapping of the composition vector's action.json, and READS (does
not recompute) the subject_digest that the vector's expected.json states.

Usage (from the repository root, inputs fetched at the pinned commit, see README):
    python3 -I docs/interop/action-ref-composition-what-slot/compute.py \
        ACTION_JSON EXPECTED_JSON > docs/interop/action-ref-composition-what-slot/values.json
"""
import hashlib
import importlib.util
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "action_ref", ROOT / "plugins" / "agt_evidence_anchor" / "action_ref.py")
ar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ar)

action_path, expected_path = sys.argv[1], sys.argv[2]
action_bytes = open(action_path, "rb").read()
expected_bytes = open(expected_path, "rb").read()
action = json.loads(action_bytes)

# requested_at has second precision; action_ref's timestamp profile is
# YYYY-MM-DDTHH:MM:SS.mmmZ, so the mapping adds ".000".
ts = action["requested_at"]
assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", ts), ts
preimage = {
    "agent_id": action["initiator"],
    "action_type": action["action_type"],
    "scope": action["target"]["resource"],
    "timestamp": ts[:-1] + ".000Z",
}
try:
    ar.compute_action_ref(**{**preimage, "timestamp": ts})
    raw = "accepted"
except Exception as e:  # expected: OUT_OF_PROFILE_DOMAIN
    raw = str(e).split(":")[0]

cap = json.loads(expected_bytes)["canonical_preimages"]["capsule_id"]
stated = sorted(set(re.findall(r'"subject_digest":"([0-9a-f]{64})"', cap)))
assert len(stated) == 1, stated

print(json.dumps({
    "inputs_sha256": {
        "action.json": hashlib.sha256(action_bytes).hexdigest(),
        "pos-composition-grid-curtailment/expected.json": hashlib.sha256(expected_bytes).hexdigest(),
    },
    "action_ref_v1": {
        "mapping": {
            "agent_id": "initiator",
            "action_type": "action_type",
            "scope": "target.resource",
            "timestamp": "requested_at + \".000\"",
        },
        "preimage": preimage,
        "value": ar.compute_action_ref(**preimage),
        "requested_at_unconverted": raw,
    },
    "subject_digest_as_stated": {
        "source": "subject_digest member inside the canonical_preimages.capsule_id preimage in expected.json (read, not recomputed)",
        "value": stated[0],
    },
}, indent=2))
