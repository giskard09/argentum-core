"""Two records, two names for an action. What can a reader conclude? Python 3.11+, standard library only."""
import hashlib
import json
from pathlib import Path

PREIMAGE = ("action_type", "agent_id", "scope", "timestamp")
IDENTITY = ("class", "target", "changes")


def action_ref(record):
    """draft-etcheverry-action-ref-05, Section 3, for the ASCII band where json.dumps gives the RFC 8785 bytes."""
    if any(not record[k] or not record[k].isascii() for k in PREIMAGE):
        raise ValueError("outside the band this reader covers")
    body = json.dumps({k: record[k] for k in PREIMAGE}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


def evaluate(case):
    a, b = case["records"]
    ours, theirs = (case["descriptions"].get(r["system"], {}).get(r["action_type"]) for r in (a, b))
    same_ref = action_ref(a) == action_ref(b)
    same_rest = all(a[k] == b[k] for k in PREIMAGE if k != "action_type")
    if ours is None or theirs is None:
        action = "not established"
    elif any(ours[k] != theirs[k] for k in IDENTITY):
        action = "described differently"
    elif not same_rest:
        action = "same kind, occurrence not established"
    else:
        action = "same as described"
    notes = []
    if ours and theirs:
        notes = [k for k in ("inverse", "oversight") if ours[k] != theirs[k]]
    return {"same_action_ref": same_ref, "action": action, "also_differs": notes}


if __name__ == "__main__":
    example = {"agent_id": "nexus-agent-xa12.onrender.com", "action_type": "oracle.signal", "scope": "BTC",
               "timestamp": "2025-05-18T11:40:31.000Z"}
    if action_ref(example) != "fdd7f810499f06be24355ca8e2bfb8c4b965cc80c838f41fa074683443d89f5a":
        raise SystemExit("the Section 3.5 example does not recompute")
    cases = json.loads(Path(__file__).with_name("cases.json").read_text())
    for case in cases:
        if evaluate(case) != case["expected"]:
            raise SystemExit(f"{case['id']}: {evaluate(case)}")
    print(f"{len(cases)}/{len(cases)}")
