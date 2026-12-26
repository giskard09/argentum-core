# delegation-chain-ref · revoked-ancestor

A differential vector requested by MoltyCel (AAE conformance vectors author,
x402#2332): the same `chain_artifact`/`leaf_preimage` verified twice — once
alone, once alongside a `revocation_artifact` that revokes the mid-chain
ancestor hop (`hops[1]`, `pioneer-agent-001 -> lightning`) before the leaf
action's timestamp.

**What it tests:** that the chain verifier's verdict is unchanged by a revocation artifact. Both runs PASS.

**What it does not test:** whether a revocation is enforced on later use. `verify.py` does not read revocation fields and stays that way. Enforcement lives in a separate layer: `verify_enforcement.py` implements AAE-02 §7.5 (a relying party that already knows a parent is revoked MUST treat its descendants as invalid) and checks it against `enforcement-vectors.json` under two models: `default` (no enforcement) and `7.5` (structural AND enforcement). The structural verdict is identical under both models; the runner checks that for every case. The directory name predates this description and does not by itself assert enforcement.

## What it exercises

3-hop chain, `mycelium:payment` scope throughout:

```
giskard-self -> pioneer-agent-001 -> lightning -> soma-agent
```

`hops[1]`'s delegation (`pioneer-agent-001` delegating to `lightning`) is
revoked at `2026-08-15T09:00:00.000Z`, before the leaf action executes at
`2026-09-01T12:00:00.000Z`. The two vectors carry byte-identical
`chain_artifact` and `leaf_preimage` — the only difference between them is
whether a `revocation_artifact` for the ancestor hop exists alongside the
submission.

## Result

Both vectors PASS with an empty failure list. `run verify.py` prints an
explicit differential check confirming `baseline verdict == with-revocation
verdict -> True`.

This is not a bug in the reference verifier — it is the documented "what it
does not do" from `docs/spec/delegation-chain-ref.md`:

> `delegation_chain_ref` does not validate that individual delegation
> artifacts are still in force (see `revocation-ref.md` for invalidation).

`delegation_chain_ref`'s six invariants (`chain_continuity`, `root_anchoring`,
`leaf_anchoring`, `monotonic_scope_narrowing`, `hop_signature_valid`,
`replay_detected`) are computed entirely from `chain_artifact` and
`leaf_preimage`. Neither `revocation_ref` nor `revoked_action_ref` enters
`delegation_chain_ref`'s hash or any invariant check — a verifier holding
only this spec's tooling has no way to know a chain contains a revoked
ancestor unless it separately cross-references `revocation-ref.md` records,
which `revocation-ref.md` itself does not define how to do for an ancestor
mid-chain (see the note on `revoked_action_ref` below).

## `revoked_action_ref` targets a `delegation_ref`, not an `action_ref`

`revocation-ref.md`'s schema anchors `revoked_action_ref` to a trail action's
`action_ref` (invariant 3: "links back to the delegation" via the action that
*used* it). This vector's `revocation_artifact` instead points
`revoked_action_ref` directly at `hops[1].delegation_ref` — the delegation
grant itself, not an action that consumed it — because
`delegation-chain-ref.md` does not yet define what an ancestor-in-a-chain
revocation event should reference. The spec has since added
`revoked_delegation_ref`; `verify_enforcement.py` reads `revoked_action_ref` as a
`delegation_ref` only for these vectors, through an explicit option. That was a
separate modeling
question from the one this vector demonstrates: regardless of what
`revoked_action_ref` points at, the chain verifier does not look at it.

## What changed in the spec because of this

`docs/spec/delegation-chain-ref.md` gained a new section, "Revocation and
already-committed hops (default model)", naming explicit default behavior for
implementers who do not define their own policy: hops that already executed
stay valid; a revoked ancestor blocks only future use of the chain, not
retroactive invalidation of what already closed. This is the same treatment
already given to `OUT_OF_PROFILE_DOMAIN` elsewhere in the spec suite — a
declared limit, not a fix, since fixing would require the chain verifier to
grow a real revocation-checking invariant, which is out of scope here.

## Scope: this vector is preimage-level, not shape-level

This vector proves the divergence described above (`delegation_chain_ref`
PASS vs a cascading verifier's FAIL) on the one constructed preimage tested
here — it does not prove that AAE-vs-`delegation_chain_ref` diverge on
*every* input matching the abstract shape "ancestor revoked, verdict
unchanged." That stronger, shape-level claim needs either a preimage set
spanning the shape's variation space, or a from-construction argument.

On our side, the from-construction argument already holds:
`delegation-chain-ref.md`'s default model (see the "What changed in the
spec" section above) states the future-only, non-cascading behavior as a
declared default, not as a property observed only on this one preimage —
any preimage matching this shape diverges from a cascading scheme by
definition. Whether AAE's cascading behavior is similarly definitional
(rather than a property of this specific constructed case) has not been
confirmed and is not claimed here.

Distinction and terminology (preimage-level DISTINCT vs shape-level
generalization) credited to babyblueviper1
(x402-foundation/x402#2332, comment 5493831377).

## Run

```
python verify.py
```

Expected: `2/2 passed`, with the differential check printing `True`.

## Canonicalization of this copy (declared limit)

This directory carries its own copy of the delegation-chain verifier, `verify.py`, written when the directory was added (`2c197dc`, 2026-09-01) and not updated with [`../verify.py`](../verify.py), which `../verify.py`'s docstring calls a frozen copy. Its `jcs()` is `json.dumps(sort_keys=True, ensure_ascii=False)`. That is **not** RFC 8785: it orders object keys outside the Basic Multilingual Plane by code point instead of by UTF-16 code unit, and writes numbers in Python's form (`1.0`, `1e-06`) instead of ECMAScript's (`1`, `0.000001`). The spec ([`delegation-chain-ref.md`](../../../../docs/spec/delegation-chain-ref.md), Derivation) requires RFC 8785. Nothing here claims otherwise: this copy is not an RFC 8785 implementation.

The copy is left as it is so that its bytes, which `../SHA256SUMS` lists, stay tied to the vectors of this directory. No object in this directory's JSON files has a key outside the BMP or a number whose two forms differ (every JSON subtree canonicalizes to the same bytes under this copy and under the repo's `jcs.py`); `tests/test_delegation_chain_frozen_jcs.py` checks that and fails if such data is added, so the choice between changing the copy and keeping it is made again then. For the current reference behaviour (RFC 8785 since 2026-11-26) see [`../verify.py`](../verify.py).

## Provenance

Gap identified by MoltyCel (x402#2332) via a differential test comparing this
verifier's verdict against AAE's own verifier on the same preimage with an
ancestor revoked. Confirmed against `docs/spec/delegation-chain-ref.md:15`
("does not validate that individual delegation artifacts are still in
force... implementer's policy") and `docs/spec/revocation-ref.md` (103 lines,
no ancestor/cascade semantics defined) before treating the gap as real.
