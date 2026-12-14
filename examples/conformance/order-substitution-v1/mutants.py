"""Mutants for order-substitution-v1. Each one changes verify.py the way a real
implementation could get it wrong. Two checks per mutant:
  1. the corpus catches it (some vector scores wrong);
  2. the vector that names it in motivating_mutant is among those that catch it.

    python3 mutants.py    # exit 0 iff both checks hold for every mutant
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = (HERE / "verify.py").read_text()

OBR = '''def order_binding_ref(artifact):
    return hashlib.sha256(jcs_bytes(artifact)).hexdigest()'''


def obr(expr):
    return [(OBR, "def order_binding_ref(artifact):\n    return hashlib.sha256(jcs_bytes(%s)).hexdigest()" % expr)]


MUTANTS = {
    # Hashes the payment terms but not the authorization nonce: every order under the
    # same terms gets the same ref, which is the substitution this set is about.
    "nonce-not-hashed": obr('{k: x for k, x in artifact.items() if k != "authorization_nonce"}'),
    # Treats the version as metadata outside the preimage: a version edit leaves the
    # ref unchanged, so a downgrade by relabelling is not caught by digest.
    "version-not-hashed": obr('{k: x for k, x in artifact.items() if k != "version"}'),
    # Uses order_binding_ref as the idempotency key whatever the integration says:
    # a re-signed retry gets a fresh key and executes as a second payment.
    "key-source-ignored": [('    if v["integration"]["key_source"] == "order_binding_ref":\n        return order_binding_ref(attempt)\n    return v["order_id"]',
                            '    return order_binding_ref(attempt)')],
    # Puts the nonce in the admitted payload whatever the integration says: the
    # re-signed retry becomes a CONFLICT instead of a DUPLICATE.
    "payload-includes-nonce": [('    if v["integration"]["admitted_payload_includes_nonce"]:\n        payload["authorization_nonce"]',
                                '    if True:\n        payload["authorization_nonce"]')],
    # Accepts the carrier without checking its signature: a carrier with the binding
    # removed and its version edited passes.
    "carrier-signature-not-checked": [('        if not signature_ok(key, c, v["carrier_mac"]):\n            return "signature"\n', '')],
    # Trusts the carried ref without recomputing the order-binding artifact offered
    # with it: payment fields can be removed from the artifact unnoticed.
    "order-binding-not-recomputed": [('        if art is not None and order_binding_ref(art) != c.get("order_binding_ref"):\n            return "digest"\n', '')],
}


def load_ns(src, name):
    ns = {"__file__": str(HERE / "verify.py"), "__name__": "mutant"}
    exec(compile(src, name, "exec"), ns)
    return ns


def caught_by(src):
    ns = load_ns(src, "verify_mutant.py")
    doc = ns["load"]()
    return [v["id"] for v in doc["vectors"] if ns["score"](v, doc["test_key"])]


def main():
    bad = 0
    base = caught_by(SRC)
    print("unmutated verifier fails %d vector(s)" % len(base))
    bad += bool(base)
    ns = load_ns(SRC, "verify.py")
    motive = {v["motivating_mutant"]: v["id"] for v in ns["load"]()["vectors"] if v["motivating_mutant"]}
    unknown = set(motive) - set(MUTANTS)
    if unknown:
        print("BAD  vectors name mutants not defined here: %s" % sorted(unknown))
        bad += 1
    for name, edits in MUTANTS.items():
        src = SRC
        for old, new in edits:
            if src.count(old) != 1:
                print("BAD  %s: mutation site not found exactly once" % name)
                bad += 1
                break
            src = src.replace(old, new, 1)
        else:
            caught = caught_by(src)
            want = motive.get(name)
            if not caught:
                print("BAD  %s: not caught by any vector" % name)
                bad += 1
            elif want is None:
                print("BAD  %s: no vector names it as motivating_mutant" % name)
                bad += 1
            elif want not in caught:
                print("BAD  %s: caught by %s but not by its motivating vector %s" % (name, caught, want))
                bad += 1
            else:
                print("ok   %s: caught by %s" % (name, ", ".join(caught)))
    print("\n%d problem(s)" % bad if bad else "\nevery mutant is caught by its motivating vector")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
