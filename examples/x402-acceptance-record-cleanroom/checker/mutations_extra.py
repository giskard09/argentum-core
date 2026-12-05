"""Finer mutations, written AFTER the freeze, applied by monkeypatching so the frozen x402ar.py is not edited.
Each switches off one narrower component than the built-in MUTATION flags. They measure the vectors, not the
checker: a mutation that leaves the score at 127/127 marks a rule no vector exercises on its own.

usage: python -I mutations_extra.py VECTORS_JSON
"""
import base64
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x402ar  # noqa: E402
import run  # noqa: E402

_orig_verify = x402ar.ed25519_verify
_orig_qualifying = x402ar.qualifying_offer_digests


def _is_acceptance_msg(msg):
    try:
        hdr = json.loads(base64.urlsafe_b64decode(msg.split(b".")[0] + b"=" * (-len(msg.split(b".")[0]) % 4)))
        return hdr.get("typ") == "x402-acceptance+jws"
    except Exception:
        return False


def _qualifying(skip):
    def f(terms, trust, issuer, subj):
        out = []
        for raw in terms:
            p = x402ar.offer_payload(raw, trust, issuer)
            if p is None:
                continue
            pay = subj["payment"]
            if "network" not in skip and p["network"] != pay["network"]:
                continue
            if "amount" not in skip and p["amount"] != pay["amount"]:
                continue
            if "asset_payto" not in skip and (not x402ar.addr_eq(p["asset"], pay["asset"])
                                              or not x402ar.addr_eq(p["payTo"], pay["payee"])):
                continue
            vu = p.get("validUntil", 0)
            if "validUntil" not in skip and vu != 0 and vu < subj["outcome_time"]:
                continue
            out.append("0x" + hashlib.sha256(x402ar.jcs(p)).hexdigest())
        return out
    return f


def record_no_equation(key, msg, sig):
    """Acceptance JWS: keep the R/S encoding and order checks, skip only the group equation."""
    if _is_acceptance_msg(msg):
        R = x402ar._decompress(sig[:32]) if len(sig) == 64 else None
        return R is not None and x402ar._order_exactly_L(R) and int.from_bytes(sig[32:], "little") < x402ar._L
    return _orig_verify(key, msg, sig)


def evidence_no_equation(key, msg, sig):
    """Subject and offer signatures: keep encodings/order, skip only the group equation."""
    if not _is_acceptance_msg(msg):
        R = x402ar._decompress(sig[:32]) if len(sig) == 64 else None
        return R is not None and x402ar._order_exactly_L(R) and int.from_bytes(sig[32:], "little") < x402ar._L
    return _orig_verify(key, msg, sig)


EXTRA = {
    "X1_offer_no_validUntil": ("qualifying", {"validUntil"}),
    "X2_offer_no_asset_payto": ("qualifying", {"asset_payto"}),
    "X3_offer_no_network": ("qualifying", {"network"}),
    "X4_offer_no_amount": ("qualifying", {"amount"}),
    "X5_record_jws_no_equation": ("verify", record_no_equation),
    "X6_evidence_no_equation": ("verify", evidence_no_equation),
}


def main(path):
    rows = {}
    for name, (kind, arg) in EXTRA.items():
        x402ar.ed25519_verify = _orig_verify
        x402ar.qualifying_offer_digests = _orig_qualifying
        if kind == "qualifying":
            x402ar.qualifying_offer_digests = _qualifying(arg)
        else:
            x402ar.ed25519_verify = arg
        data = json.load(open(path, "rb"))
        fails = []
        for v in data["vectors"]:
            got = x402ar.verify(run.decode_inputs(v["inputs"]))
            if run.compare(v["expect"], got):
                fails.append(v["id"])
        n = len(data["vectors"])
        rows[name] = {"score": "%d/%d" % (n - len(fails), n), "failing": fails}
        print(name, rows[name]["score"], " ".join(fails))
    x402ar.ed25519_verify = _orig_verify
    x402ar.qualifying_offer_digests = _orig_qualifying
    return rows


if __name__ == "__main__":
    main(sys.argv[1])
