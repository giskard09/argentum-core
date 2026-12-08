# action_ref and the composition WHAT slot

**Date:** 2026-12-08. **Status:** informational note. It states how
`action_ref` relates to the WHAT slot of
`draft-mih-sato-agent-accountability-composition-02` and to the composition
vectors of `action-state-group/agent-action-capsule`, as both read on this date.
It asks nothing of either project.

## Sources, pinned

- `draft-mih-sato-agent-accountability-composition-02`,
  <https://www.ietf.org/archive/id/draft-mih-sato-agent-accountability-composition-02.txt>
  (sha256 `40bbf62fd9dffca1edcaa94e6fc710584768cd796b700292139e6adb766a88c9`,
  3080 lines). Line numbers below refer to that file.
- `action-state-group/agent-action-capsule` at commit
  `d66926fc2e1a755037b938ca018f1a2b87f7e671`, directory
  `vectors/interop/composition/`: `README.md`, `action.json`
  (sha256 `5b22ca057ac3e4fc6f20d72410ca41494334694dbde5e4f499472281d264e837`) and
  `pos-composition-grid-curtailment/expected.json`
  (sha256 `bd7348a003bf6f7a3ddcca0af509d7ceef34490925fc173233b2de30ba68770e`).
- This repository: [`docs/spec/action-ref.md`](../../spec/action-ref.md)
  as of commit `bc0b5da891a3e50cea81f37f7d247cc347d5bb0d`, and the reference
  implementation
  [`plugins/agt_evidence_anchor/action_ref.py`](../../../plugins/agt_evidence_anchor/action_ref.py).

## What the composition draft says

- Profiles compose "either by reference to a shared *subject digest* over the
  action [...] or through an explicit, cryptographically protected
  cross-reference" (draft l.412-415, again l.425-427). The subject digest
  construction "is defined per profile [...]; no single canonicalization is
  imposed" (l.418-421).
- "Digest equality is a join key: it does not, by itself, prove truth,
  authorization, sufficiency, completeness, or policy compliance"
  (l.490-491).
- "A conformance vector freezes only after it has been recomputed by at
  least two independent implementations" (l.2111-2112).
- It names `action_ref`: "A deterministic action-identifier construction for
  the WHAT question is specified independently in
  [I-D.etcheverry-action-ref]. It is an adjacent instantiation of the WHAT
  slot — cited as live adjacent work, not positioned; the WHAT profile
  exercised here remains the one named in that slot" (l.2537-2541). The
  reference entry cites `draft-etcheverry-action-ref-03` (l.2712-2716). The
  current revision is `-05`:
  <https://datatracker.ietf.org/doc/draft-etcheverry-action-ref/>.

## action_ref is not the composition subject digest

`action_ref` is `SHA-256(JCS(preimage))` over four fields: `agent_id`,
`action_type`, `scope`, `timestamp`
([action-ref.md, Derivation, l.63-88](../../spec/action-ref.md#derivation)).
The composition vectors' subject digest is `SHA-256(JCS(action))` over the
whole action object (vectors `README.md` l.11), which in `action.json` has
seven top-level members: `action_type`, `ep_version`, `initiator`,
`parameters`, `policy_id`, `requested_at`, `target`.

The two digests have different preimages, so for the same action they are
different values. For the vector's action, with one illustrative mapping
chosen for this note (not defined by either project):

| action_ref field | taken from `action.json` | value |
|---|---|---|
| `agent_id` | `initiator` | `ep:entity:cosa-agent` |
| `action_type` | `action_type` | `grid.curtailment` |
| `scope` | `target.resource` | `dc-west-04.example` |
| `timestamp` | `requested_at` plus `.000` | `2026-07-09T04:30:00.000Z` |

- `action_ref` (v1), computed with the reference implementation:
  `11a66f0e72e38fb92fa1ecdfd4f1745e71744cf3fc7dc7d7f09144362886c3d7`
- `subject_digest`, as stated by the vector: the `subject_digest` member
  inside the `canonical_preimages.capsule_id` preimage in `expected.json`
  (read, not recomputed here); the vectors' `README.md` states the same
  value (l.20-22):
  `8cf0c36ee36a7b98f2ea7c39251ec4faa337393a8c2e14443c12783e3f51623d`

`requested_at` has second precision. Unconverted it is outside the
`action_ref` timestamp profile (`YYYY-MM-DDTHH:MM:SS.mmmZ`, action-ref.md
l.333), and the reference implementation returns
`OUT_OF_PROFILE_DOMAIN`. Another mapping (for example `scope` from
`target.system`) gives another `action_ref`; the mapping is a choice of
whoever emits the record, not something either document fixes.

Reproduce: fetch the two input files at the pinned commit, check their
sha256 against the values above, and run from the repository root

```
python3 -I docs/interop/action-ref-composition-what-slot/compute.py ACTION_JSON EXPECTED_JSON
```

The output is [`values.json`](values.json).

## How the two would be joined

Not by digest equality: the digests differ by construction. The draft's
other route applies: an explicit cross-reference, with `action_ref`
carried as a field inside the WHAT record or the subject, covered by
whatever signature or digest protects that record.

What such a join shows, and what it does not:

- It shows that the record carrying it names that `action_ref`, and so the
  four fields that hash to it. It does not show that those fields, or the
  rest of the action, describe what the agent actually did
  ([action-ref.md, Boundary, l.225-231](../../spec/action-ref.md#boundary--what-this-proves-and-what-it-does-not)).
  This is the same limit the draft states for digest equality (l.490-491).
- If the `action_ref` is anchored, the anchor is evidence that the preimage
  was committed by that time, not that the action happened (action-ref.md
  l.692-699, "Anchored values and later signature breaks").
- The cross-reference is only as protected as the record that carries it.
  This note defines no field name, signature or placement for it.

## What this note does not claim

- That `action_ref` is a WHAT profile of the composition draft. The draft
  itself says it is "not positioned" (l.2539-2540).
- That the composition vectors were run here. They were not; the only
  value taken from them is read as stated.
- Any interoperability, adoption or endorsement by either project, or by
  this one of theirs.
