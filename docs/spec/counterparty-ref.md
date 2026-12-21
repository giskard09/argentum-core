# counterparty-ref-v1 — Specification

**Stable tag:** `counterparty-ref-v1.0`
**Status:** stable
**Canonical fixture:** [`examples/conformance/counterparty-ref/`](../../examples/conformance/counterparty-ref/)

---

## What is counterparty-ref

`counterparty_ref` is a SHA-256 hex pointer to a counterparty reputation snapshot
captured at the moment an action was admitted. It enables a verifier to establish
the reputation context under which a transaction occurred — without embedding the
full reputation record in the trail.

**Two distinct layers:**

| Layer | What it records |
|-------|----------------|
| Wallet reputation | On-chain history, balances, slashing events — persistent, cross-provider |
| Action recording | What the agent did in this interaction — Mycelium trails |

`counterparty_ref` lives at the wallet-reputation layer. It is not a trail of
actions — it is a snapshot of standing. This distinction matters for verifiability:
wallet reputation survives provider churn; action trails require provider continuity.

**Anchor requirement:** for long-term verifiability, the preimage SHOULD be anchored
on-chain at the time of snapshot via a permissionless anchor (see
[counterparty_ref_anchor](#counterparty_ref_anchor-optional-extension-field) below).
A `counterparty_ref` without an anchor degrades to a locally-trusted hash —
a verifier cannot confirm the snapshot was not post-dated.

---

## Preimage schema

```json
{
  "provider_id":     "<string — identity of the reputation provider>",
  "rubric_version":  "<string — rubric used to compute the score, e.g. mycelium.rubric.v1>",
  "timestamp":       "<ISO 8601 UTC, e.g. 2026-06-21T00:00:00.000Z>",
  "trailing_days":   <integer — lookback window used for the snapshot>,
  "wallet":          "<EVM address, checksummed>"
}
```

Field order in the source object is irrelevant — JCS canonicalization normalizes it.

### Why timestamp is required

A preimage without `timestamp` is a floating hash: it cannot be placed in time,
cannot be confirmed as pre-dating the action it gates, and cannot be compared against
an on-chain anchor. `timestamp` converts a content hash into a commitment.

Implementations that omit `timestamp` (e.g. `sha256(wallet || provider_id ||
rubric_version || days)`) produce non-comparable hashes across invocations and cannot
satisfy the anchor requirement.

---

## Derivation

```
counterparty_ref = SHA-256(JCS(preimage))
```

JCS: RFC 8785 canonical JSON: object keys sorted recursively by UTF-16 code units (§3.2.3), no whitespace, literal UTF-8 — **not** `json.dumps(sort_keys=True)`, which sorts by code point and diverges for keys outside the BMP. Reference implementation: [`jcs.py`](../../jcs.py).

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

preimage = {
    "provider_id":    "mycelium.argentum.v1",
    "rubric_version": "mycelium.rubric.v1",
    "timestamp":      "2026-06-21T00:00:00.000Z",
    "trailing_days":  30,
    "wallet":         "0xDcc84E9798E8eB1b1b48A31B8f35e5AA7b83DBF4",
}

counterparty_ref = hashlib.sha256(jcs(preimage).encode()).hexdigest()
```

---

## Usage in TrailRecord

`counterparty_ref` is an optional field in `TrailRecord`. When present, it asserts
that the action was admitted after evaluating the counterparty's reputation snapshot.

```json
{
  "action_type":      "token_transfer",
  "agent_id":         "pioneer-agent-001",
  "counterparty_ref": "<sha256 hex>",
  "scope":            "mycelium.safeagent"
}
```

---

## counterparty_ref_anchor (optional extension field)

`counterparty_ref_anchor` is an optional companion field to `counterparty_ref`.
When present, it provides a verifiable on-chain pointer to the transaction that
anchored the preimage hash at snapshot time.

### Purpose

A `counterparty_ref` without an anchor is locally-trusted: a verifier cannot confirm
the snapshot was not post-dated. `counterparty_ref_anchor` resolves this by pointing
to the chain transaction that made the commitment immutable and timestamped.

### Mechanism (permissionless anchor)

The anchor is recorded by calling `anchor(bytes32 ref)` on a dedicated anchor registry
contract. The call is **permissionless** — any party can anchor any hash — and emits an
`Anchored(bytes32 indexed ref, address indexed anchoredBy, uint256 timestamp)` event.
Permissionlessness is deliberate: the anchor's verifiability must not depend on the
operator that produced the snapshot. This is what separates an operator-independent
anchor from an operator-gated one.

### Anchor registry (deployed)

The anchor is recorded on **AnchorRegistry**, a dedicated single-purpose contract:
no owner, no funds, no roles — `anchor(bytes32)` is its only function. It is deployed
at one canonical address across every chain via CREATE2 (salt
`keccak256("mycelium.anchor.registry.v1")`):

`0x49fEcA52bC634a9Ab773226D16619deC547794aa`

| Chain | Chain ID | Address |
|-------|----------|---------|
| Arbitrum One | 42161 | `0x49fEcA52bC634a9Ab773226D16619deC547794aa` |
| Base | 8453 | `0x49fEcA52bC634a9Ab773226D16619deC547794aa` |
| Ink | 57073 | `0x49fEcA52bC634a9Ab773226D16619deC547794aa` |

The single canonical address is itself the verifier binding: a conformant
`counterparty_ref_anchor.contract` MUST equal this address. An anchor recorded on any
other contract is out of spec — it reintroduces operator choice over where the
commitment lives, which is exactly what the permissionless registry removes.

Source: [`giskard-payments/src/AnchorRegistry.sol`](https://github.com/giskard09/giskard-payments/blob/main/src/AnchorRegistry.sol).

### Schema

```json
"counterparty_ref_anchor": {
  "chain_id": "<integer — EVM chain ID where the anchor tx was submitted>",
  "contract": "<checksummed address of the anchor registry on that chain>",
  "tx_hash":  "<hash of the anchor(bytes32) transaction>"
}
```

| Field | Type | Description |
|-------|------|-------------|
| `chain_id` | integer | EVM chain ID where the anchor tx was submitted. |
| `contract` | string | Checksummed address of the anchor registry on that chain. |
| `tx_hash` | string | Hash of the `anchor(bytes32)` transaction that anchored `counterparty_ref`. |

### Worked example (real on-chain anchor)

Taking the preimage from [Derivation](#derivation) above, its
`counterparty_ref` is:

```
f969b8828e9c23a07cce4b1e2f10e7771ceca6ef9d924b2461819f548227fee0
```

That hash was anchored on Arbitrum One by calling
`anchor(0xf969…fee0)` on the registry. The resulting `counterparty_ref_anchor`:

```json
"counterparty_ref_anchor": {
  "chain_id": 42161,
  "contract": "0x49fEcA52bC634a9Ab773226D16619deC547794aa",
  "tx_hash":  "0xce34a07e547f670d7dbade05e42e164d869f126cd68e9504dba60214d51406cc"
}
```

Anyone can verify it against a public RPC:

```bash
cast receipt 0xce34a07e547f670d7dbade05e42e164d869f126cd68e9504dba60214d51406cc \
  --rpc-url https://arb1.arbitrum.io/rpc
```

The transaction's `Anchored` event carries the `counterparty_ref` above as its indexed
`ref` topic and `block.timestamp` as the commitment time — no operator cooperation
required. `block.timestamp` is the time the block producer declared, not an
independently proven one (see the caveat under Verification).

### Verification

A verifier who holds `counterparty_ref` and `counterparty_ref_anchor` can:

1. Recompute `counterparty_ref` from the preimage fields (JCS + SHA-256).
2. Query `chain_id` for `tx_hash`.
3. Confirm the transaction called `anchor(bytes32(counterparty_ref))` on `contract`,
   or read the `Anchored` event with `ref == counterparty_ref`.
4. Read the block timestamp — this is the commitment time, independent of the provider.
   It is the value the block producer declared within the chain's consensus bounds, not an
   independently proven time: a producer can declare a time that is consensus-valid yet
   earlier than the block's true position. Same caveat, and same consequence for any
   ordering check that compares against it, as in
   [anchoring-precedence-ref-v1](anchoring-precedence-ref-v1.md). On a rollup the producer is
   the sequencer, and its timestamp is bounded by per-chain parameters rather than by the
   parent chain's clock (on Arbitrum Nitro chains, `delaySeconds`/`futureSeconds` from
   `maxTimeVariation()`): see the sequencer-set timestamp caveat in the same document, and
   declare a lag bound `d` before comparing this time with another clock.

No cooperation from the provider is required after step 1. The anchor is verifiable by any
party with access to an RPC for the declared `chain_id`. A public RPC is a third party in
that path: it can withhold or misreport what it serves. A verifier who needs more than
"the endpoint said so" queries its own node or cross-checks independent endpoints.

---

## Relationship to other primitives

| Primitive | What it points to |
|-----------|------------------|
| `action_ref` | the action itself |
| `negotiation_ref` | prior agreement that admitted the action |
| `signing_trust_ref` | key model of the signer |
| `counterparty_ref` | reputation snapshot of the counterparty at admission time |

These fields are orthogonal and composable — a single trail entry may carry all four.
