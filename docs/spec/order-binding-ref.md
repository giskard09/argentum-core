# order-binding-ref — Draft

**Status:** draft, unnumbered. No stable tag and no published version. The field list and the rules below may change before a version is assigned.
**Vectors:** [`examples/conformance/order-substitution-v1/`](../../examples/conformance/order-substitution-v1/)

---

## What is order-binding-ref

`order_binding_ref` is a SHA-256 hex pointer to the payment authorization of one x402 order: the scheme, the network, the payer, the payee, the asset, the authorized value and the authorization's own nonce.

**Why this exists:** two orders for the same offer, with the same delivered content and the same parties, are indistinguishable to the refs this repository already defines, until settlement. `action_ref` differs only by its timestamp, and not at all within one millisecond. `offer_identity_ref` is the same for every order under one offer. `settlement_evidence_ref` exists only after settlement and names the transfer, not the delivery. `idempotency_ref` differs only if the integration mints one key per order, and that key is a label the client chose, not tied to the payment. The delivery made for order 1 can then be presented as the delivery for order 2. The payer's authorization is the one per-order value that exists before settlement and that the payer signed: an EIP-3009 authorization carries a unique `nonce`. Hashing it with the payment terms gives each order a reference a delivery can be bound to.

**What it does not do:** it does not verify the payer's signature over the authorization, does not check that the nonce is unused, and does not prove settlement. Those checks belong to the payment rail. It does not identify the logical order across retries (see Invariant 1).

---

## Derivation

`order_binding_ref` is `SHA-256(JCS(order_binding_artifact))`, lowercase hex, with JCS as RFC 8785 ([`jcs.py`](../../jcs.py)).

`order_binding_artifact` contains:

| Field | Value |
|---|---|
| `version` | `"order-binding-ref-draft"` while this is a draft |
| `scheme` | the x402 scheme selected for this payment (e.g. `exact`) |
| `network` | CAIP-2 chain identifier (e.g. `eip155:84532`) |
| `payer` | the authorizing address (`from` of the authorization) |
| `payTo` | the payee address (`to` of the authorization) |
| `asset` | the token contract address |
| `value` | the authorized amount, as a decimal string |
| `authorization_nonce` | the authorization's unique nonce (for EIP-3009, the `bytes32` `nonce`) |
| `offer_identity_ref` | optional: the [`offer_identity_ref`](./offer-identity-ref.md) of the offer paid under |

For a scheme other than EIP-3009, `authorization_nonce` is that scheme's unique identifier of one authorization. A scheme without one cannot carry this ref.

---

## Invariants

**1. One authorization, not one logical order.** A retry that re-signs the payment with a new nonce has a new `order_binding_ref`. It therefore MUST NOT be used as, or be derived into, the `idempotency_key` of [`idempotency-ref`](./idempotency-ref.md): the key would change between attempts of the same intent (idempotency-ref Invariant 5), and the retry would execute as a second payment (vector `r02`). The key comes from a durable order id minted at admission. The admitted payload of idempotency-ref v1.1 is the payment intent without the nonce, so a re-signed retry is a DUPLICATE (`r01`). Putting the nonce in the admitted payload fails closed as CONFLICT, which avoids a second charge but blocks the legitimate retry (`r03`).

**2. Two orders, two references.** Two orders with distinct authorization nonces have distinct `order_binding_ref` values, whatever else they share (`d08`).

**3. The version is in the preimage.** Editing `version`, or removing payment fields and relabelling the version, changes the digest. Against a carried reference this is a digest failure, not a policy decision (`d09`, `g02`, `g03`).

**4. Envelope-only; removal needs a signed carrier to be caught.** Like the other sibling refs, `order_binding_ref` does not enter the `action_ref` preimage, and our envelope carries no signature over its sibling fields. Removing `order_binding_ref` from an unsigned envelope leaves `action_ref` valid; only a policy requiring the field catches that (`g04`). Carried inside a signed artifact, for example a binding entry in a signed receipt, removing it or editing the carrier's version breaks the signature (`g01`).

**5. Optional, and its absence makes no claim.** Same treatment as `offer_identity_ref` Invariant 4.

---

## Relationship to other refs

| Ref | Two orders, same offer and content |
|---|---|
| `action_ref` | differs only by timestamp; identical within one millisecond |
| `offer_identity_ref` | identical |
| `settlement_evidence_ref` | differs only after settlement, and names the transfer, not the delivery |
| `idempotency_ref` | differs if keys are minted per order; the key is not tied to the payment |
| `order_binding_ref` | differs before settlement, by the payer's authorization nonce |

After settlement, an EIP-3009 transfer records the `(authorizer, nonce)` pair it consumed, so a verifier holding both `order_binding_ref`'s artifact and the settlement transaction can match them. This draft states that link; the reference vectors do not perform a ledger lookup.

---

## Out of scope

A re-signed retry issued while the first authorization is still valid leaves two authorizations that can both settle. Preventing that (cancelling the first, or waiting until its validity window closes) is the integration's job; this ref only makes the two attempts distinguishable.

---

## Cross-references

- [`action-ref.md`](./action-ref.md), Boundary: effect binding is a sibling concern, not part of the four-field preimage.
- [`offer-identity-ref.md`](./offer-identity-ref.md), [`settlement-evidence-ref.md`](./settlement-evidence-ref.md), [`idempotency-ref.md`](./idempotency-ref.md).
- [`action-ref-x402-binding.md`](./action-ref-x402-binding.md): how a ref is carried as a binding in a signed x402 receipt.
