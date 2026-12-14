# order-substitution-v1

Two x402 orders for the same offer, with the same delivered content, parties and resource path, each paid with its own EIP-3009 authorization nonce. The delivery made for order 1 is presented as the delivery for order 2. For each ref in this repository, the set records whether it tells the two orders apart, and from when on. It also covers a re-signed retry (new nonce, same intent) and a downgrade of a carrier that binds the order.

All nonces, addresses and transaction hashes are synthetic, derived from labels with SHA-256. The carrier's signature is stood in for by HMAC-SHA256 under a published test key (stdlib only); it models "a signature over the carrier", not a particular scheme. `order_binding_ref` is the unnumbered draft in [`docs/spec/order-binding-ref.md`](../../../docs/spec/order-binding-ref.md).

## Vectors

| id | ref | case | expected |
|---|---|---|---|
| d01 | action-ref | timestamps differ | distinct (only by timestamp) |
| d02 | action-ref | same millisecond | same |
| d03 | offer-identity-ref | same offer | same |
| d04 | settlement-evidence-ref | before settlement | nothing to compare |
| d05 | settlement-evidence-ref | after settlement | distinct (post-settlement only) |
| d06 | idempotency-ref | key minted per order | distinct |
| d07 | idempotency-ref | key derived from the offer (Invariant 6 violation) | same |
| d08 | order-binding-ref | distinct nonces | distinct, before settlement |
| d09 | order-binding-ref | version edited | distinct |
| r01 | retry | durable key, intent payload without nonce | DUPLICATE |
| r02 | retry | key = order_binding_ref (Invariant 5 violation) | EXECUTE (second payment) |
| r03 | retry | nonce in the admitted payload | CONFLICT |
| g00 | downgrade | intact control | no failure |
| g01 | downgrade | binding removed, carrier version edited | signature |
| g02 | downgrade | payment fields removed, version edited | digest |
| g03 | downgrade | version edited only | digest |
| g04 | downgrade | unsigned envelope, sibling ref removed | none (policy only) |

## Run

```
python3 -I -B build.py --check   # vectors.json is what build.py writes
python3 -I -B verify.py          # every vector scores as declared
python3 -I -B mutants.py         # every mutant is caught by its motivating vector
```
