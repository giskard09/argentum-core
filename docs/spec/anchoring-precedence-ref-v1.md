# anchoring-precedence-ref-v1 — Specification

**Status:** stable  
**Version:** 1.0  
**Canonical fixture:** [`examples/conformance/anchoring-precedence-ref/vectors.json`](../../examples/conformance/anchoring-precedence-ref/vectors.json)

---

## What is anchoring-precedence-ref

`anchoring-precedence-ref` answers a question that existence proofs alone cannot: did an external, independently verifiable commitment to the proposed action precede the terminal outcome?

A system that only confirms an anchor exists can be manipulated by a participant who anchors after learning the outcome. `anchoring-precedence-ref` separates these two properties — existence and temporal ordering — into separately recomputable invariants, so each can be verified or falsified independently without trusting any party in the action pipeline.

**Principle of mechanism-neutrality:** the board does not bless a mechanism — it publishes which invariant each mechanism satisfies (Bitcoin OTS, on-chain Arbitrum, any external clock). A verifier checks invariants, not named mechanisms.

---

## Derivation

`anchoring_precedence_ref` is `SHA-256(JCS(envelope))` where:

- **JCS** is RFC 8785 canonical JSON: object keys sorted recursively by UTF-16 code units (§3.2.3), no whitespace, literal UTF-8 — **not** `json.dumps(sort_keys=True)`, which sorts by code point and diverges for keys outside the BMP. Reference implementation: [`jcs.py`](../../jcs.py)
- **Reference verifier note (2026-11-26).** From its first revision (`7274077`, 2026-06-28) until this change, `examples/conformance/anchoring-precedence-ref/verify.py` computed JCS with `json.dumps(sort_keys=True, ensure_ascii=False)`, which the first bullet says not to use: it differs from RFC 8785 for object keys outside the BMP and for number forms (`1.0`, `0.000001`). No published vector contains such data (all 192 JSON subtrees of `vectors.json` canonicalize to identical bytes under both), so no published hash and no verdict changes. The verifier now calls `jcs.py`; an integer outside ±(2^53−1) is reported as a `canonical_envelope` failure. The spec text did not change. Two additive vectors in `vectors-jcs.json` carry an extra `ext` field with such data (hashes checked against `jcs.py` and, once, against Node.js).
- **SHA-256** lowercase hex
- `envelope` must contain at minimum: `trail_id`, `anchor_block_time`, `mechanism`, `outcome_ts_ms`, `version`

```python
import hashlib, json

def jcs(obj):
    # RFC 8785 §3.2.3: object keys sorted recursively by UTF-16 code units.
    # Not json.dumps(sort_keys=True): that sorts by code point and diverges
    # from RFC 8785 for keys outside the BMP. Floats additionally need
    # ECMA-262 Number::toString formatting -- see jcs.py.
    def canon(o):
        if isinstance(o, dict):
            return {k: canon(o[k]) for k in sorted(o, key=lambda k: k.encode("utf-16-be", "surrogatepass"))}
        if isinstance(o, list):
            return [canon(v) for v in o]
        return o
    return json.dumps(canon(obj), separators=(',', ':'), ensure_ascii=False)

envelope = {
    "anchor_block_time": 1782677381,
    "mechanism":         "on-chain",
    "outcome_ts_ms":     1782677980000,
    "trail_id":          "b4377bcd-7342-4f7d-bdb3-daf41201bd47",
    "version":           "anchoring-precedence-ref-v1",
}
anchoring_precedence_ref = hashlib.sha256(jcs(envelope).encode()).hexdigest()
# 906a51a3be93e9ab5c4911080b2e1dc4ad07bbbc9711aa997f212ea95257008c
```

---

## Envelope fields

| Field | Type | Description |
|-------|------|-------------|
| `trail_id` | string | Stable identifier linking this record to the Mycelium trail. |
| `anchor_block_time` | integer \| null | Unix seconds of the externally confirmed anchor point. `null` means no external commitment exists — `anchoring_existence` fails. |
| `mechanism` | string | Mechanism that produced the anchor (e.g. `"on-chain"`, `"bitcoin-ots"`, `"trusted-timestamp"`). Informational — the verifier checks invariants, not the mechanism label. |
| `outcome_ts_ms` | integer | Millisecond epoch timestamp of the terminal outcome. |
| `version` | string | Always `"anchoring-precedence-ref-v1"`. |

---

## The five invariants

Each invariant is separately recomputable. A verifier MUST check all five independently — passing four while skipping one is not conformant.

### 1. canonical_envelope

The bytes produced by `JCS(envelope)` hash to the declared `anchoring_precedence_ref`. Any party with the envelope fields can recompute and compare.

**Fails when:** the declared hash does not match `SHA-256(JCS(envelope))` — envelope was mutated after commitment.

### 2. admission_invariant

An independent signer — outside the control of the actor and the executor — verifies the same canonical hash. The signer identity must not resolve to the actor or executor controller.

**Fails when:** the admitting signer is the actor, the executor, or an entity they control. Independence is the property; the identity of the signer is the evidence. **Also fails (as UNRESOLVED, not a pass) when the admission commitment is absent from the record entirely** — a record that never supplies it was never checked on this axis, which is not the same claim as "admission passed." A verifier MUST NOT treat a missing admission commitment as an implicit pass; see line 70 above and [`examples/conformance/anchoring-precedence-ref/vectors.json`](../../examples/conformance/anchoring-precedence-ref/vectors.json) vector `admission-hash-absent` for a reproduction of this shape and its regression test.

**Co-signer blocks MUST include the published pubkey alongside `issuer` / `kid` / `jws_signature`.** Without the pubkey in the fixture, a referee can only verify the primary admission leg without out-of-band lookup. Both JWS legs must be recomputable from the fixture alone.

### 3. anchoring_existence

`anchor_block_time` is non-null and the commitment is confirmed by the declared mechanism's external record (block explorer, OTS file, timestamp authority). The anchor must be independently retrievable without querying the actor.

**Fails when:** `anchor_block_time` is `null`, or the external record cannot be retrieved, or the record does not match the commitment.

### 4. anchoring_precedence

The anchor point strictly precedes the terminal outcome:

```
anchor_block_time * 1000 < outcome_ts_ms
```

Equality is not conformant — strict ordering is required. The multiplication converts Unix seconds to milliseconds for comparison with `outcome_ts_ms`.

**Fails when:** `anchor_block_time * 1000 >= outcome_ts_ms`. This includes anchors created at the same millisecond as the outcome.

**Normative caveat — `anchor_block_time` is a miner-claimed value, not an independently proven one.** For on-chain mechanisms, `anchor_block_time` is the block timestamp as declared by the miner within Bitcoin/Ethereum consensus bounds (for Bitcoin: Median Time Past of the 11 preceding blocks as the lower bound, ~2 hours of network-adjusted time as the upper bound — an asymmetric window). This check computes on that value directly (`anchor_block_time * 1000 < outcome_ts_ms`), not merely displays it, so the caveat carries more weight here than in a display-only context. A miner may declare a timestamp earlier than the block's true chronological position while remaining fully consensus-valid — real, non-monotonic Bitcoin blocks exist (e.g. block 156114, timestamped before its own parent by roughly 2 hours; block 790402, timestamped 2 minutes before its parent). **This means `anchoring_precedence` can false-pass**: a backdated-but-consensus-valid `anchor_block_time` will satisfy the strict-ordering check even when the anchor did not, in absolute wall-clock terms, actually precede the outcome. There is no fix available within this profile — closing this gap requires an independent time source outside the miner's declared value, which the profile does not have access to. This is a declared limitation, not a bug pending a fix, matching the same treatment `OUT_OF_PROFILE_DOMAIN` receives in [`action-ref.md`](./action-ref.md) for its own domain boundary. See [`examples/conformance/anchoring-precedence-ref/vectors.json`](../../examples/conformance/anchoring-precedence-ref/vectors.json) vector `known-limitation-miner-claimed-backdated` for a reproduction of this shape.

**Normative caveat — sequencer-set timestamps on rollups.** On a rollup, `anchor_block_time` can come from the chain's sequencer rather than from the parent chain, within bounds the chain configures. On Arbitrum Nitro chains, a block's timestamp is at least its parent block's (`createNewHeader` in `arbos/block_processor.go`), and the `SequencerInbox` contract bounds a batch's messages to `[block.timestamp − delaySeconds, block.timestamp + futureSeconds]` of the batch's own parent-chain time; both values are set per chain and are read from `maxTimeVariation()` on that chain's `SequencerInbox`, so this profile states no default. A single anchor therefore cannot be dated before blocks that already exist, but the whole chain's clock can lag the parent chain by up to `delaySeconds`, and `anchoring_precedence` can false-pass by that margin: the shift is made by the sequencer operator, not by the key holder. A verifier that compares `anchor_block_time` with an outcome time `T` on another clock declares a lag bound `d` (on Nitro chains, at least the `delaySeconds` the chain had configured when the anchor was made) and one policy: (a) strict rule `anchor_block_time + d < T`, or (b) treat `T − d ≤ anchor_block_time < T` as `unverifiable` unless the anchor's relation to `T` is established independently. A finalized parent-chain batch gives only an upper bound on when the anchor was published. The policy, `d` and `T` are declared in the verifier's configuration. On OP Stack chains such as Ink, and on Base, which runs its own client (`base/base`), the rule differs. A block's timestamp follows its parent's on the chain's block-time schedule (on Base, 200 ms blocks since Denim, so consecutive blocks can carry the same whole-second timestamp), it is never earlier than the timestamp of the block's L1 origin, and a block whose timestamp is more than `max_sequencer_drift` ahead of that origin must contain no sequencer transactions (1,800 s on OP Stack chains since Fjord; 21,600 s on Base mainnet since Denim, activated 2026-11-05; the value in force is selected by the L1 origin's timestamp; the `max_sequencer_drift = 600` still present in both chain configs is the pre-Fjord value). **The drift limit is not the lag bound `d`.** How long after a block's timestamp its batch can still reach the parent chain is bounded by the sequencing window: a batch is valid only if its L1 inclusion height is at most `seq_window_size` blocks above its epoch. The sequencer can therefore give an old scheduled timestamp to a transaction it received later, up to that limit. The configured value for Base and Ink mainnet is 3600: at least 43,200 s at 12 s per slot, and more for every missed slot, so a fixed `d` of 12 hours can be too small. For a past anchor the exact limit is the timestamp of the L1 block at height `epoch + seq_window_size`. This bound holds only for an L2 block derived from finalized L1 data: a block the sequencer has published but whose batch is not yet on L1 has not been checked against the window and can still be replaced. On these chains a verifier therefore requires the anchor's block to be finalized, and `d` has to be at least the duration of that window, with the value read for the chain and the date of the anchor. Sources, read 2026-12-30: `ethereum-optimism/specs` at `a372bef`, `specs/protocol/derivation.md`, `specs/protocol/fjord/derivation.md` and `specs/protocol/overview.md` (Epochs and the Sequencing Window); `base/base` at `7f94f84`, `docs/invariants/derivation.md` (items 13 to 15), `crates/consensus/protocol/src/batch/single.rs`, `crates/common/genesis/src/rollup.rs` and `crates/common/chains/src/config.rs`; `ethereum-optimism/superchain-registry` at `f03068f`, `superchain/configs/mainnet/ink.toml`. Source for the Arbitrum wording: ERC-8373, *Sequencer-set anchor times* (ethereum/ERCs#2389).

Credit: Jonna Fassbender (`draft-fassbender-scitt-time-anchor-05`), scitt@ietf.org, 2026-08-26, confirming this profile's invariant needs the same caveat her draft introduces for Bitcoin OTS.

**Non-normative reframing (for a future revision, not this one):** what this profile actually proves is not a *time* — it is that the artifact existed before block H was appended to the canonical chain. If the outcome can itself be located at a block height, precedence becomes a comparison of block heights, and the miner's declared clock drops out of the calculation entirely. Not adopted in this version; noted here for a future `anchoring-precedence-ref-v2`.

### 5. chain_invariant

The terminal record traces back to the proposed action that originated the trail. The `trail_id` in the envelope must resolve to a trail whose root action is the proposed action under governance.

**Fails when:** the `trail_id` resolves to a different proposed action, or cannot be resolved, or the resolution path is broken.

---

## Mechanism examples (non-normative)

| Mechanism | Satisfies existence | Satisfies precedence | Notes |
|-----------|--------------------|--------------------|-------|
| On-chain Arbitrum | ✓ if tx confirmed | ✓ if block precedes outcome, subject to the sequencer-set timestamp caveat above (declare `d` and the policy) | `anchor_block_time` = block timestamp from chain, set by the sequencer within per-chain bounds |
| On-chain Base / Ink | ✓ if tx confirmed | ✓ if block precedes outcome, subject to the same caveat (finalized block, `d` at least the sequencing window) | `anchor_block_time` = block timestamp from chain, on the chain's block-time schedule |
| Bitcoin OTS | ✓ if OTS file verifiable | ✓ if Bitcoin block precedes outcome | OTS upgrade path to Bitcoin block |
| Trusted timestamp authority (RFC 3161) | ✓ | ✓ if TSA timestamp precedes outcome | Requires TSA to be independent of actor |
| Internal ordering log | ✗ | ✗ | No external confirmation — fails `anchoring_existence` |

---

## Multiple mechanisms for one trail (non-normative)

Nothing in the five invariants requires exactly one envelope per `trail_id`. A trail MAY be anchored by more than one mechanism: each envelope is self-contained (own `mechanism`, own `anchor_block_time`, same `trail_id`) and independently verifiable against all five invariants, so a second envelope with a different mechanism was always checkable — this section only writes down the composition pattern, it does not change any invariant.

This is useful because mechanisms fail in different ways. A trusted-timestamp (RFC 3161) commitment depends on one TSA key that can age or be revoked. A Bitcoin OTS commitment depends on no signing key, but inherits the miner-claimed-timestamp caveat under invariant 4 (`anchoring_precedence`) above. Carrying both means a verifier is not forced to trust a single aging or caveated commitment.

How many envelopes must pass, and whether a renewal is required once one ages out, is a policy decision outside this profile's scope — the same separation of invariant (what this profile checks) from mechanism (what satisfies it) that governs one envelope governs a set of them. A system embedding `anchoring_precedence_ref` envelopes inside a larger format (e.g. a dispute-evidence pack with its own digest boundary) needs its own rule for where multiple envelopes live relative to that boundary — this profile does not prescribe one.

**Envelopes do not pool their properties.** The invariants are evaluated on each envelope alone. A relying party cannot take the early time from one envelope (for instance, a witness operated by the party making the claim) and the independence from another (for instance, an OpenTimestamps proof stamped after the outcome): what it requires of an anchor has to hold in one and the same envelope. If the envelope from the independent mechanism fails `anchoring_precedence`, there is no independent evidence of precedence, even when another envelope passes. A proof stamped late bounds the time only as tightly as it was stamped (late stamping raised by Toshikatsu Oga, [agent-evidence-vectors#352](https://github.com/probityai/agent-evidence-vectors/issues/352#issuecomment-7824152005), 17 December 2026).

**Real-world example (credit: Roberto Locatelli).** `ap2-evidence-pack` v1.5.0 composes exactly this shape inside its own digest boundary: an `anchors` list sits outside the pack's digest, each entry is closed per `mechanism`, and how many must pass (`--min-anchors`) is a policy kept at the relying party rather than decided by the pack — the same split this section describes. See [SPEC §3.3 at the pinned commit](https://github.com/robertolocatelli81-dev/ap2-evidence-pack/blob/9608b3211e4103fe87be60f4487280aef52db9db/SPEC_AP2_EVIDENCE.md#33-additional-time-anchors-anchors-normative-150).

---

## Relationship to other refs

| Ref | What it answers |
|-----|----------------|
| `action_ref` | What did the agent do, exactly? |
| `delegation_chain_ref` | Was the authorization chain valid end-to-end? |
| `anchoring-precedence-ref` | Did an independent external commitment precede the outcome? |

---

## Cross-references

- `action_ref` derivation: [`docs/spec/action-ref.md`](./action-ref.md)
- `delegation_chain_ref`: [`docs/spec/delegation-chain-ref.md`](./delegation-chain-ref.md)
- TrailRecord schema: [`docs/MYCELIUM_TRAILS_REFERENCE.md`](../MYCELIUM_TRAILS_REFERENCE.md)
