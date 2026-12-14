"""Builds vectors.json for order-substitution-v1.

Failure class: two x402 orders for the same offer, with the same delivered
content, the same parties and the same resource path. The delivery made for
order 1 is presented as the delivery for order 2. The question for each of our
refs: does it tell order 1 from order 2, and from when on?

Each order carries its own EIP-3009 authorization nonce. All nonces, addresses
and transaction hashes here are synthetic test values, derived from labels with
SHA-256. None of them exists on any chain.

Three kinds of vector:

  distinguish  one ref computed for order 1 and for order 2 (or absent before
               settlement). `expected` says whether the two values differ.
  retry        order 1 paid twice: attempt a, then a re-signed retry with a new
               nonce for the same intent (idempotency-ref Invariant 5). The
               dedup decision of idempotency-ref v1.1 is applied to the second
               admission under the integration the vector declares.
  downgrade    a carrier that binds order_binding_ref is altered: the binding
               removed and the version edited, or the order-binding artifact
               stripped of its payment fields. `expected_failure` names the step
               that must catch it: signature, digest, or none (policy only).

order_binding_ref is the draft profile of docs/spec/order-binding-ref.md
(unnumbered draft, not a published version).

The carrier's signature is stood in for by HMAC-SHA256 under a published test
key, so the set stays stdlib-only. It models "a signature over the carrier";
it makes no claim about any signature scheme.

`expected`, `expected_class`, `expected_outcome` and `expected_failure` are
written by hand below. Only the hashes are computed.

Deterministic: stdlib plus this repository's jcs.py, no clock, no randomness.

    python3 build.py          # rewrites vectors.json
    python3 build.py --check  # exit 1 if vectors.json on disk differs
"""
import hashlib
import hmac
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent.parent))
from jcs import jcs_bytes  # noqa: E402

OUT = HERE / "vectors.json"
TEST_KEY = "order-substitution-v1 test key (published; not a secret)"


def h(obj):
    return hashlib.sha256(jcs_bytes(obj)).hexdigest()


def label(s):
    return "0x" + hashlib.sha256(("order-substitution-v1/" + s).encode()).hexdigest()


def mac(obj):
    return hmac.new(TEST_KEY.encode(), jcs_bytes(obj), hashlib.sha256).hexdigest()


# The example offer of docs/spec/offer-identity-ref.md (Derivation section).
OFFER = {
    "x402Version": 1,
    "accepts": [{
        "scheme": "exact",
        "network": "base-sepolia",
        "maxAmountRequired": "10000",
        "resource": "https://api.example.com/weather",
        "description": "Current weather data for a given location",
        "mimeType": "application/json",
        "payTo": "0x209693Bc6afc0C5328bA36FaF03C514EF312287C",
        "maxTimeoutSeconds": 60,
        "asset": "0x036CbD53842c5426634e7929541eC2318f3dCF7e",
    }],
}
OFFER_REF = h(OFFER)
ACC = OFFER["accepts"][0]
PAYER = "0xA11ce00000000000000000000000000000000001"
NETWORK_CAIP2 = "eip155:84532"  # base-sepolia
DELIVERY = {"resource": ACC["resource"], "body": {"location": "Buenos Aires", "temp_c": 21}}
CONTENT_DIGEST = h(DELIVERY)

NONCE = {k: label("nonce/" + k) for k in ("order-1", "order-2", "order-1-retry")}
TX = {k: label("tx/" + k) for k in ("order-1", "order-2")}


def preimage(ts):
    return {"action_type": "x402.payment.execute", "agent_id": "buyer-agent-001",
            "scope": "x402:payment", "timestamp": ts}


def settlement(tx):
    side = {"amount": "10000", "asset": ACC["asset"]}
    return {"network": "base-sepolia", "transaction": tx, "offer_identity_ref": OFFER_REF,
            "payer_debit": dict(side, address=PAYER), "payee_credit": dict(side, address=ACC["payTo"]),
            "version": "settlement-evidence-ref-v1"}


def idem(key):
    return {"action_type": "x402.payment.execute", "agent_id": "buyer-agent-001",
            "idempotency_key": key, "scope": "x402:payment", "window_ms": 300000,
            "version": "idempotency-ref-v1.1"}


def order_binding(nonce):
    return {"version": "order-binding-ref-draft", "scheme": ACC["scheme"], "network": NETWORK_CAIP2,
            "payer": PAYER, "payTo": ACC["payTo"], "asset": ACC["asset"], "value": "10000",
            "authorization_nonce": nonce, "offer_identity_ref": OFFER_REF}


def payment_intent():
    # admitted payload of idempotency-ref v1.1 for one order: what will be paid, not which
    # authorization pays it. No nonce: a re-signed retry carries the same intent.
    return {"scheme": ACC["scheme"], "network": NETWORK_CAIP2, "payer": PAYER, "payTo": ACC["payTo"],
            "asset": ACC["asset"], "value": "10000", "offer_identity_ref": OFFER_REF}


def distinguish():
    T1, T2 = "2026-12-14T15:00:00.000Z", "2026-12-14T15:00:05.000Z"
    rows = [
        ("d01-action-ref-distinct-ms", "action-ref", preimage(T1), preimage(T2), True, "incidental-timestamp", None,
         "Differs only because the two timestamps differ. Nothing in the preimage names the payment."),
        ("d02-action-ref-same-ms", "action-ref", preimage(T1), preimage(T1), False, "no", None,
         "Same agent, action_type, scope and millisecond: the two orders share one action_ref."),
        ("d03-offer-identity-ref", "offer-identity-ref", OFFER, OFFER, False, "no", None,
         "Both orders were paid under the same advertised offer, so the same offer_identity_ref (T1 is offer substitution, not order substitution)."),
        ("d04-settlement-evidence-ref-pre", "settlement-evidence-ref", None, None, False, "post-settlement-only", None,
         "Before settlement there is no settlement_artifact to hash: nothing to compare."),
        ("d05-settlement-evidence-ref-post", "settlement-evidence-ref", settlement(TX["order-1"]), settlement(TX["order-2"]), True, "post-settlement-only", None,
         "After settlement the two transactions differ, so the refs differ. The artifact names the transfer, not the order or the delivery."),
        ("d06-idempotency-ref-durable-key", "idempotency-ref", idem("ord_0001"), idem("ord_0002"), True, "yes-if-key-per-order", None,
         "Keys minted per order at admission (Invariants 5 and 6). The key is a label the client chose; it is not tied to the payment."),
        ("d07-idempotency-ref-content-key", "idempotency-ref", idem("charge:" + OFFER_REF), idem("charge:" + OFFER_REF), False, "no", None,
         "Key derived from the offer with no declared domain invariant: non-conformant under Invariant 6, and the second order collapses into the first."),
        ("d08-order-binding-ref", "order-binding-ref", order_binding(NONCE["order-1"]), order_binding(NONCE["order-2"]), True, "yes-pre-settlement", "nonce-not-hashed",
         "The authorization nonce is in the preimage; it exists, signed by the payer, before settlement."),
        ("d09-order-binding-ref-version-edit", "order-binding-ref", order_binding(NONCE["order-2"]), dict(order_binding(NONCE["order-2"]), version="order-binding-ref-draft-0"), True, "yes-pre-settlement", "version-not-hashed",
         "Same order, version string edited: the version is in the preimage, so the ref changes (the digest half of the downgrade case)."),
    ]
    out = []
    for vid, spec, a, b, exp, cls, mut, note in rows:
        out.append({"id": vid, "kind": "distinguish", "spec": spec, "order_1": a, "order_2": b,
                    "order_1_ref": None if a is None else h(a), "order_2_ref": None if b is None else h(b),
                    "expected": exp, "expected_class": cls, "motivating_mutant": mut, "note": note})
    return out


def retry():
    a, b = order_binding(NONCE["order-1"]), order_binding(NONCE["order-1-retry"])
    rows = [
        ("r01-durable-key-intent-payload", "durable_order_id", False, "DUPLICATE", "payload-includes-nonce",
         "Key ord_0001 for both attempts, admitted payload without the nonce: the re-signed retry is reconciled, not executed again."),
        ("r02-key-is-order-binding-ref", "order_binding_ref", False, "EXECUTE", None,
         "Key taken from order_binding_ref: the new nonce gives a new key, and the retry executes as a second payment. Violates Invariant 5."),
        ("r03-payload-includes-nonce", "durable_order_id", True, "CONFLICT", "key-source-ignored",
         "Nonce inside the admitted payload: the retry fails closed. No double charge, but the legitimate retry is blocked."),
    ]
    out = []
    for vid, key_source, payload_has_nonce, outcome, mut, note in rows:
        out.append({"id": vid, "kind": "retry", "order_id": "ord_0001", "payment_intent": payment_intent(),
                    "attempt_a": a, "attempt_b": b, "attempt_a_ref": h(a), "attempt_b_ref": h(b),
                    "integration": {"key_source": key_source, "admitted_payload_includes_nonce": payload_has_nonce},
                    "expected_attempts_distinct": True, "expected_outcome": outcome,
                    "motivating_mutant": mut, "note": note})
    return out


def downgrade():
    ob = order_binding(NONCE["order-2"])
    receipt = {"receipt_version": 2, "resource": ACC["resource"], "payer": PAYER, "network": NETWORK_CAIP2,
               "content_digest": CONTENT_DIGEST, "order_binding_ref": h(ob)}
    sig = mac(receipt)
    stripped_receipt = {k: v for k, v in receipt.items() if k != "order_binding_ref"}
    stripped_receipt["receipt_version"] = 1
    ob_stripped = {k: v for k, v in ob.items() if k not in ("payer", "payTo", "asset", "value", "authorization_nonce")}
    ob_stripped["version"] = "order-binding-ref-draft-0"
    ob_version_only = dict(ob, version="order-binding-ref-draft-0")
    env = {"action_ref": h(preimage("2026-12-14T15:00:05.000Z")), "order_binding_ref": h(ob),
           "preimage": preimage("2026-12-14T15:00:05.000Z")}
    env_stripped = {k: v for k, v in env.items() if k != "order_binding_ref"}
    rows = [
        ("g00-intact", True, receipt, sig, ob, "none", None,
         "Control: signature and digest both hold."),
        ("g01-binding-removed-version-edited", True, stripped_receipt, sig, None, "signature", "carrier-signature-not-checked",
         "order_binding_ref removed from the signed carrier and receipt_version set to 1; the signature no longer verifies."),
        ("g02-payment-fields-removed", True, receipt, sig, ob_stripped, "digest", "order-binding-not-recomputed",
         "Carrier intact; the order-binding artifact offered with it has its payment fields removed and its version edited; it does not recompute to the carried ref."),
        ("g03-version-only-edited", True, receipt, sig, ob_version_only, "digest", None,
         "Only the version string of the order-binding artifact is edited; the version is inside the preimage, so the digest changes."),
        ("g04-unsigned-envelope-sibling-removed", False, env_stripped, None, None, "none", None,
         "Our envelope is not signed and sibling refs are envelope-only: removing order_binding_ref leaves action_ref valid. Only a policy that requires the field catches this."),
    ]
    out = []
    for vid, signed, carrier, s, artifact, fail, mut, note in rows:
        out.append({"id": vid, "kind": "downgrade", "carrier_signed": signed, "carrier": carrier, "carrier_mac": s,
                    "order_binding_artifact": artifact, "expected_failure": fail,
                    "motivating_mutant": mut, "note": note})
    return out


def build():
    return {
        "set": "order-substitution-v1",
        "test_key": TEST_KEY,
        "offer_identity_ref": OFFER_REF,
        "content_digest": CONTENT_DIGEST,
        "vectors": distinguish() + retry() + downgrade(),
    }


def main():
    text = json.dumps(build(), indent=2, ensure_ascii=False) + "\n"
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text() != text:
            print("vectors.json differs from build.py output")
            return 1
        print("vectors.json matches build.py output")
        return 0
    OUT.write_text(text)
    print("wrote %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
