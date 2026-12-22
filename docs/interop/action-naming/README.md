# One act, two names

Two systems record an agent's refund. One calls it `payment.refund`, the other `refund.create`. Can a third party
tell that the records concern the same kind of act?

In draft-etcheverry-action-ref-05, `action_type` is a "semantic label" (Section 3.1) and part of the hashed
preimage. Section 6 asks that `scope` be consistent across the parties that derive a reference; the draft states no
such rule for `action_type`. Two honest names therefore give two references. The converse also holds: equal
references show equal labels, not equal effects.

These cases are for two systems that each derive the reference. When the ledger sits downstream of the gate, Section
8.2 already avoids the first problem: the ledger may carry the `action_ref` that the gate derived, and must not
re-derive it from a different preimage. The question was discussed in
[issue 243](https://github.com/giskard09/argentum-core/issues/243).

These cases leave `action_ref` as it is. They add, beside it, a description that each system publishes for its own
label:

| member | meaning |
|---|---|
| `class` | a value of `governed_action_class` in agent-governance-vocabulary (741b4c9): read, write, transfer, delegate, publish, compose |
| `target` | the kind of thing acted on |
| `changes` | what the act changes on it |
| `inverse` | the label that undoes it, or null |
| `oversight` | the least a person must do before it proceeds |

`class`, `target` and `changes` are compared to decide whether the two descriptions agree. `inverse` and
`oversight` are reported when they differ and never decide the answer.

| case | same `action_ref` | result |
|---|---|---|
| same-label | yes | same as described |
| two-labels-described | no | same as described |
| two-labels-undescribed | no | not established |
| same-label-other-effect | **yes** | **described differently** |
| two-labels-other-occurrence | no | same kind, occurrence not established |
| same-act-other-oversight | no | same as described; oversight differs |

Run `python3 replay.py` with Python 3.11 or later. It first recomputes the Section 3.5 example of the draft.

## Limits

A description is its publisher's statement. Agreement between two descriptions does not show that either act took
place, or that the systems behave as described. The comparison is on exact strings, so two parties that name `target`
or `changes` differently are back to the same problem one level down; a shared list of values would be needed.
The records stipulate equal timestamps to the millisecond, which two real systems would rarely have. Synthetic data.
Prepared with an AI assistant.
