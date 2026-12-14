"""Reference verifier for order-substitution-v1.

  distinguish  recomputes both refs; checks they equal the declared values and
               that (ref_1 != ref_2) equals `expected`. Absent artifacts (before
               settlement) count as not distinguishing.
  retry        recomputes both attempt refs, derives the idempotency key and the
               admitted payload under the vector's declared integration, applies
               the idempotency-ref v1.1 decision rule to the second admission and
               checks the outcome against `expected_outcome`.
  downgrade    checks the carrier's signature stand-in (HMAC-SHA256, test key)
               when the carrier is signed, then recomputes the order-binding
               artifact against the carried ref, or recomputes action_ref for an
               unsigned envelope. The first step that fails must be
               `expected_failure` (or none).

    python3 verify.py    # exit 0 iff every vector scores as declared
"""
import hashlib
import hmac
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent.parent))
from jcs import jcs_bytes  # noqa: E402


def ref(artifact):
    return hashlib.sha256(jcs_bytes(artifact)).hexdigest()


def order_binding_ref(artifact):
    return hashlib.sha256(jcs_bytes(artifact)).hexdigest()


def signature_ok(key, carrier, mac):
    return hmac.compare_digest(hmac.new(key.encode(), jcs_bytes(carrier), hashlib.sha256).hexdigest(), mac or "")


def idempotency_key(v, attempt):
    if v["integration"]["key_source"] == "order_binding_ref":
        return order_binding_ref(attempt)
    return v["order_id"]


def admitted_payload(v, attempt):
    payload = dict(v["payment_intent"])
    if v["integration"]["admitted_payload_includes_nonce"]:
        payload["authorization_nonce"] = attempt["authorization_nonce"]
    return payload


def decide(prior, key, digest):
    """idempotency-ref v1.1 decision rule for one dispatch within window_ms."""
    if key not in prior:
        return "EXECUTE"
    return "DUPLICATE" if prior[key] == digest else "CONFLICT"


def load():
    return json.loads((HERE / "vectors.json").read_text())


def compute(spec, artifact):
    if artifact is None:
        return None
    return order_binding_ref(artifact) if spec == "order-binding-ref" else ref(artifact)


def score_distinguish(v):
    p = []
    r1, r2 = compute(v["spec"], v["order_1"]), compute(v["spec"], v["order_2"])
    if r1 != v["order_1_ref"] or r2 != v["order_2_ref"]:
        p.append("declared refs do not recompute")
    distinct = r1 is not None and r2 is not None and r1 != r2
    if distinct is not v["expected"]:
        p.append("distinguishes=%s, expected %s" % (distinct, v["expected"]))
    return p


def score_retry(v):
    p = []
    a, b = v["attempt_a"], v["attempt_b"]
    if order_binding_ref(a) != v["attempt_a_ref"] or order_binding_ref(b) != v["attempt_b_ref"]:
        p.append("attempt refs do not recompute")
    if (order_binding_ref(a) != order_binding_ref(b)) is not v["expected_attempts_distinct"]:
        p.append("attempt distinctness differs from declared")
    prior = {}
    first = decide(prior, idempotency_key(v, a), ref(admitted_payload(v, a)))
    if first != "EXECUTE":
        p.append("first admission is %s, expected EXECUTE" % first)
    prior[idempotency_key(v, a)] = ref(admitted_payload(v, a))
    second = decide(prior, idempotency_key(v, b), ref(admitted_payload(v, b)))
    if second != v["expected_outcome"]:
        p.append("retry is %s, expected %s" % (second, v["expected_outcome"]))
    return p


def first_failure(v, key):
    c = v["carrier"]
    if v["carrier_signed"]:
        if not signature_ok(key, c, v["carrier_mac"]):
            return "signature"
        art = v["order_binding_artifact"]
        if art is not None and order_binding_ref(art) != c.get("order_binding_ref"):
            return "digest"
        return "none"
    if ref(c["preimage"]) != c["action_ref"]:
        return "digest"
    return "none"


def score_downgrade(v, key):
    got = first_failure(v, key)
    return [] if got == v["expected_failure"] else ["first failure %s, expected %s" % (got, v["expected_failure"])]


def score(v, key):
    k = v["kind"]
    if k == "distinguish":
        return score_distinguish(v)
    if k == "retry":
        return score_retry(v)
    if k == "downgrade":
        return score_downgrade(v, key)
    return ["unknown kind %r" % k]


def load_vectors():
    return load()["vectors"]


def main():
    doc = load()
    bad = 0
    for v in doc["vectors"]:
        p = score(v, doc["test_key"])
        print("%s  %s%s" % ("OK  " if not p else "FAIL", v["id"], "" if not p else "  " + "; ".join(p)))
        bad += bool(p)
    print("\n%d vector(s) failed" % bad if bad else "\nall vectors score as declared")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
