#!/usr/bin/env python3
"""Buzz audit chain (encoding v2) checked against a head recorded outside the database.

Reimplements, from reading the source, `compute_hash` and `verify_from_genesis`
of block/buzz at 9c2c95a2 (crates/buzz-audit). No Buzz code is run or imported.
All entries are synthetic. Standard library only:  python3 -I example.py
"""
import copy
import hashlib
import json
import struct
import sys
import uuid

DOMAIN = b"buzz:audit:v2\0"


def tlv(tag, value):
    return bytes([tag]) + struct.pack(">Q", len(value)) + value


def canonical_json(value):
    # Matches serde_json for the values used here (no floats).
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_hash(e):
    out = DOMAIN
    out += tlv(1, uuid.UUID(e["community_id"]).bytes)
    out += tlv(2, struct.pack(">q", e["seq"]))
    out += tlv(3, e["created_at"].encode())  # RFC 3339 as chrono prints it
    out += tlv(4, e["action"].encode())
    if e["actor_pubkey"] is not None:
        out += tlv(5, bytes.fromhex(e["actor_pubkey"]))
    if e["object_id"] is not None:
        out += tlv(6, e["object_id"].encode())
    out += tlv(7, canonical_json(e["detail"]).encode())
    if e["prev_hash"] is not None:
        out += tlv(8, bytes.fromhex(e["prev_hash"]))
    return hashlib.sha256(out).hexdigest()


def verify_from_genesis(chain):
    """Port of the upstream walk: prev_hash linkage and per-row hash. Returns the head."""
    head = None
    for e in chain:
        if e["prev_hash"] != (head["hash"] if head else None):
            raise ValueError(f"chain violation at seq {e['seq']}")
        if compute_hash(e) != e["hash"]:
            raise ValueError(f"hash mismatch at seq {e['seq']}")
        head = {"seq": e["seq"], "hash": e["hash"]}
    return head


def check_recorded_head(chain, recorded):
    """The added step: the row at the recorded seq must still carry the recorded hash.

    Call only after verify_from_genesis passes.
    """
    for e in chain:
        if e["seq"] == recorded["seq"]:
            return e["hash"] == recorded["hash"]
    return False


def append(chain, action, object_id, detail):
    seq = len(chain) + 1
    e = {
        "community_id": "00000000-0000-0000-0000-000000000001",
        "seq": seq,
        "created_at": f"2026-01-01T00:00:{seq:02d}+00:00",
        "action": action,
        "actor_pubkey": "ab" * 32,
        "object_id": object_id,
        "detail": detail,
        "prev_hash": chain[-1]["hash"] if chain else None,
    }
    e["hash"] = compute_hash(e)
    chain.append(e)


def rehash_from(chain, index):
    """What a writer with database access can do: no key is involved."""
    for i in range(index, len(chain)):
        chain[i]["prev_hash"] = chain[i - 1]["hash"] if i else None
        chain[i]["hash"] = compute_hash(chain[i])


def internal_ok(chain):
    try:
        return verify_from_genesis(chain) is not None
    except ValueError:
        return False


def check_upstream_vector():
    """Digest pinned by the upstream test `encoding_versions_have_stable_digests`."""
    entry = {
        "community_id": str(uuid.UUID(int=1)), "seq": 1,
        "created_at": "2026-01-01T00:00:00+00:00", "action": "event_created",
        "actor_pubkey": "ab" * 32, "object_id": "abc123", "detail": None,
        "prev_hash": None,
    }
    want = "e12c899d941af9794679602ae83ef2ab1c8f029fe380349263a046a93374d580"
    return compute_hash(entry) == want


def build():
    chain = []
    append(chain, "channel_created", "channel-1", {"name": "ops"})
    append(chain, "member_added", "channel-1", {"role": "member"})
    append(chain, "event_created", "event-1", {"kind": 9})
    append(chain, "member_removed", "channel-1", {"role": "member"})
    append(chain, "event_deleted", "event-1", {"kind": 9})
    return chain


def scenarios():
    base = build()
    recorded = verify_from_genesis(base)

    grown = copy.deepcopy(base)
    append(grown, "event_created", "event-2", {"kind": 9})

    tail_cut = copy.deepcopy(base)[:3]

    edited = copy.deepcopy(base)
    edited[1]["detail"] = {"role": "admin"}

    rewritten = copy.deepcopy(edited)
    rehash_from(rewritten, 1)

    rewritten_longer = copy.deepcopy(rewritten)
    append(rewritten_longer, "event_created", "event-2", {"kind": 9})

    prefix_cut = copy.deepcopy(base)[2:]

    later_cut = copy.deepcopy(grown)[:5]  # drops only what came after the record

    never_logged = copy.deepcopy(base)  # an action happened and no row was written

    # name, chain, recorded head, expected internal result, expected recorded-head result
    return recorded, [
        ("intact", base, recorded, True, True),
        ("grown after the record", grown, recorded, True, True),
        ("tail cut below the record", tail_cut, recorded, True, False),
        ("row edited, hashes left", edited, recorded, False, None),
        ("row edited, chain rehashed", rewritten, recorded, True, False),
        ("rehashed, then appended to", rewritten_longer, recorded, True, False),
        ("prefix cut", prefix_cut, recorded, False, None),
        ("LIMIT: cut after the record", later_cut, recorded, True, True),
        ("LIMIT: action never logged", never_logged, recorded, True, True),
        ("LIMIT: rewritten before the record", rewritten, verify_from_genesis(rewritten), True, True),
    ]


def main():
    ok = check_upstream_vector()
    print(f"upstream v2 test vector reproduced: {ok}")
    recorded, cases = scenarios()
    print(f"recorded head: seq {recorded['seq']} hash {recorded['hash']}\n")
    print(f"{'scenario':36} {'internal':9} recorded head")
    for name, chain, head, want_internal, want_recorded in cases:
        got_internal = internal_ok(chain)
        got_recorded = check_recorded_head(chain, head) if got_internal else None
        ok &= (got_internal, got_recorded) == (want_internal, want_recorded)
        word = {True: "pass", False: "FAIL", None: "-"}
        print(f"{name:36} {word[got_internal]:9} {word[got_recorded]}")
    print("\nall results as expected" if ok else "\nUNEXPECTED RESULT")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
