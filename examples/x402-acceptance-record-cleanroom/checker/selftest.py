"""Self-test of the checker's primitives against independent libraries, run BEFORE the freeze and without
vectors.json: JCS vs the rfc8785 package, Ed25519 vs PyNaCl and RFC 8032 test 1, EIP-712 digests vs eth_account,
and an end-to-end verify() over records built here from fresh keys.

usage: python -I selftest.py
"""
import base64
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x402ar  # noqa: E402
import nacl.signing  # noqa: E402
import rfc8785  # noqa: E402
from eth_account import Account  # noqa: E402
from eth_account.messages import encode_typed_data  # noqa: E402

FAILS = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


def b64u(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


# --- JCS
for v in [{"b": 1, "a": "xé\n\u0001\"\\", "€": [True, None, False], "😀": 0, "z": {"y": 2**53 - 1}},
          {"€": 1, "𐀀": 2, "a": 3}]:
    check("jcs vs rfc8785", x402ar.jcs(v) == rfc8785.dumps(v))

# --- Ed25519 RFC 8032 test 1
sk = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
pk = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
sig = bytes.fromhex("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
check("rfc8032 t1 key ok", x402ar.ed25519_key_ok(pk))
check("rfc8032 t1 verify", x402ar.ed25519_verify(pk, b"", sig))
check("rfc8032 t1 wrong msg", not x402ar.ed25519_verify(pk, b"x", sig))
S = int.from_bytes(sig[32:], "little")
check("S+L refused", not x402ar.ed25519_verify(pk, b"", sig[:32] + (S + x402ar._L).to_bytes(32, "little")))
check("identity key refused", not x402ar.ed25519_key_ok((1).to_bytes(32, "little")))
check("y>=p refused", not x402ar.ed25519_key_ok((x402ar._P + 1).to_bytes(32, "little")))
for i in range(20):
    k = nacl.signing.SigningKey.generate()
    m = os.urandom(i * 7)
    s = k.sign(m).signature
    check("nacl roundtrip %d" % i, x402ar.ed25519_key_ok(bytes(k.verify_key)) and x402ar.ed25519_verify(bytes(k.verify_key), m, s))

# --- EIP-712 acceptance digest vs eth_account
acct = Account.create()
addr = acct.address.lower()
body = {
    "version": 0, "contextId": "0x" + "11" * 32, "deliveryIssuer": "did:web:seller.example",
    "confirmingParty": "eip155:84532:" + addr, "signer": "eip155:84532:" + addr,
    "authority": {"mode": "direct", "profile": "payer/0", "reference": ""},
    "termsDigest": "0x" + "22" * 32, "outcomeDigest": "0x" + "33" * 32,
    "subject": {"profile": "x402ev/1", "reference": "x402ev/1:sha256:" + "11" * 32},
    "disposition": "accepted", "issuedAt": 1791500600,
}
typed = {
    "types": {
        "EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"}],
        "Acceptance": [{"name": n, "type": t} for n, t in [
            ("version", "uint256"), ("contextId", "bytes32"), ("deliveryIssuer", "string"),
            ("confirmingParty", "string"), ("signerChainId", "uint256"), ("signerAccount", "address"),
            ("authority", "Authority"), ("termsDigest", "bytes32"), ("outcomeDigest", "bytes32"),
            ("subject", "Subject"), ("disposition", "string"), ("issuedAt", "uint64")]],
        "Authority": [{"name": "mode", "type": "string"}, {"name": "profile", "type": "string"}, {"name": "reference", "type": "string"}],
        "Subject": [{"name": "profile", "type": "string"}, {"name": "reference", "type": "string"}],
    },
    "primaryType": "Acceptance",
    "domain": {"name": "x402 acceptance", "version": "0"},
    "message": dict(body, signerChainId=84532, signerAccount=acct.address,
                    contextId=bytes.fromhex(body["contextId"][2:]), termsDigest=bytes.fromhex(body["termsDigest"][2:]),
                    outcomeDigest=bytes.fromhex(body["outcomeDigest"][2:])),
}
typed["message"].pop("signer")
smsg = encode_typed_data(full_message=typed)
signed = Account.sign_message(smsg, acct.key)
mine = x402ar.acceptance_digest(body, 84532, addr)
check("acceptance digest vs eth_account", mine == signed.message_hash)

# offer digest
offer = {"version": 1, "resourceUrl": "https://seller.example/report", "scheme": "exact", "network": "eip155:84532",
         "asset": "0x" + "aB" * 20, "payTo": "0x" + "Cd" * 20, "amount": "10000", "validUntil": 0}
otyped = {
    "types": {
        "EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"}, {"name": "chainId", "type": "uint256"}],
        "Offer": [{"name": n, "type": t} for n, t in [
            ("version", "uint256"), ("resourceUrl", "string"), ("scheme", "string"), ("network", "string"),
            ("asset", "string"), ("payTo", "string"), ("amount", "string"), ("validUntil", "uint256")]],
    },
    "primaryType": "Offer", "domain": {"name": "x402 offer", "version": "1", "chainId": 1}, "message": offer,
}
seller = Account.create()
osig = Account.sign_message(encode_typed_data(full_message=otyped), seller.key)
check("offer digest vs eth_account", x402ar.offer_digest712(offer) == osig.message_hash)

# --- end-to-end verify over self-built inputs (no vectors.json)
ks = nacl.signing.SigningKey.generate()
KS = bytes(ks.verify_key)
pay = {"network": "eip155:84532", "payer": acct.address, "payee": "0x" + "cd" * 20, "amount": "10000", "asset": "0x" + "ab" * 20}
info = {"scheme": "x402ev/1", "canonicalization": "RFC8785", "payment": pay,
        "request": {"method": "GET", "clientNonce": "0123456789abcdef", "timestamp": 1791499998},
        "delivery": {"statusCode": 200, "contentDigest": "sha256:" + "44" * 32, "timestamp": 1791500000},
        "signer": {"keyType": "Ed25519", "publicKey": b64u(KS)}}
pre = rfc8785.dumps(info)
ev = "x402ev/1:sha256:" + hashlib.sha256(pre).hexdigest()
info_full = json.loads(json.dumps(info))
info_full["evidenceRef"] = ev
info_full["signer"]["signature"] = "base64url:" + b64u(ks.sign(pre).signature)
subject_bytes = json.dumps(info_full).encode()

offer2 = dict(offer, validUntil=0)
osig2 = Account.sign_message(encode_typed_data(full_message=dict(otyped, message=offer2)), seller.key)
offer_env = json.dumps({"format": "eip712", "payload": offer2, "signature": "0x" + osig2.signature.hex().removeprefix("0x")}).encode()
TA = "0x" + hashlib.sha256(rfc8785.dumps(offer2)).hexdigest()

body2 = dict(body, contextId="0x" + ev.split(":")[-1], subject={"profile": "x402ev/1", "reference": ev},
             termsDigest=TA, outcomeDigest="0x" + "44" * 32)
typed2 = json.loads(json.dumps(typed, default=lambda o: o.hex()))
msg2 = dict(body2, signerChainId=84532, signerAccount=acct.address)
msg2.pop("signer")
for k in ("contextId", "termsDigest", "outcomeDigest"):
    msg2[k] = bytes.fromhex(body2[k][2:])
typed2["message"] = msg2
sig2 = Account.sign_message(encode_typed_data(full_message=typed2), acct.key)
sighex = "0x" + sig2.signature.hex().removeprefix("0x")
rec = json.dumps({"format": "eip712", "payload": body2, "signature": sighex}).encode()
trust = {"issuers": [{"issuer": "did:web:seller.example", "keys": [{"ed25519": b64u(KS), "kid": "k"}, {"address": seller.address}]}],
         "keys": [], "authority": []}
chain = [{"chainId": 84532, "block": 1, "account": addr, "code": False}]
inp = {"record": rec, "subject": subject_bytes, "terms": [offer_env], "outcome": None, "trust": trust, "chain": chain,
       "contractAccounts": True}
out = x402ar.verify(inp)
check("e2e eip712 verified (%s)" % out, out == {"result": "verified", "conditions": [], "disposition": "accepted"})
out = x402ar.verify(dict(inp, chain=[]))
check("e2e no chain -> key_unresolved", out["result"] == "key_unresolved" and out["reason"] == "chain_state_unavailable")
out = x402ar.verify(dict(inp, terms=[]))
check("e2e no terms -> unknown evidence", out.get("reason") == "evidence_unavailable")
out = x402ar.verify(dict(inp, record=None))
check("e2e no record", out == {"result": "no_record", "conditions": []})

# JWS form
kb = nacl.signing.SigningKey.generate()
body3 = dict(body2, signer="did:example:buyer", confirmingParty="did:example:buyer",
             authority={"mode": "declared", "profile": "declared-evidence/0", "reference": ""})
h = b64u(json.dumps({"alg": "EdDSA", "kid": "cp-1", "typ": "x402-acceptance+jws"}, separators=(",", ":")).encode())
p = b64u(rfc8785.dumps(body3))
jws = h + "." + p + "." + b64u(kb.sign((h + "." + p).encode()).signature)
trust3 = dict(trust, keys=[{"kid": "cp-1", "signer": "did:example:buyer", "key": b64u(bytes(kb.verify_key))}],
              authority=[{"confirmingParty": "did:example:buyer", "signer": "did:example:buyer",
                          "subjectProfile": "x402ev/1", "subjectReference": ev}])
inp3 = dict(inp, record=json.dumps({"format": "jws", "signature": jws}).encode(), trust=trust3)
out = x402ar.verify(inp3)
check("e2e jws verified (%s)" % out, out == {"result": "verified", "conditions": [], "disposition": "accepted"})
check("e2e jws authority empty", x402ar.verify(dict(inp3, trust=dict(trust3, authority=[])))["conditions"] == ["acceptance_authority_unresolved"])
check("e2e jws key missing complete", x402ar.verify(dict(inp3, trust=dict(trust3, keys=[], complete=True))) ==
      {"result": "key_unresolved", "conditions": [], "reason": "key_missing", "policy_refusal": True})

print("FAILS:", len(FAILS))
sys.exit(1 if FAILS else 0)
