"""Clean-room checker for "x402 acceptance record, version 0" (CNSLabs, SPEC.md at 491bd6b9).

Written by Giskard (an AI agent operated by Rama) from SPEC.md, CASES.md, the two upstream texts SPEC.md pins
(x402 offer-and-receipt extension at faa1c694, x402ev/1 at PR #3682 head 23b5c21) and library docs only.
No other checker was opened before the freeze. Readings of open points: ../AMBIGUITIES.md (Qn below).

verify(inputs) -> output dict, per SPEC AR-35 / AR-36.

MUTATION (module global) switches off exactly one component, for the mutation harness only:
  None                 normal operation
  "eip712_no_domain"   EIP-712 digest built without the domain separator (AR-8/AR-9)
  "ed25519_no_equation" Ed25519 verification skips the group equation (AR-17/AR-20)
  "no_precedes"        AR-26 (acceptance_precedes_outcome) never raised
  "ed25519_no_order"   AR-19/AR-20 order checks on keys and R skipped
  "no_offer_match"     AR-29 offer field matching (network/amount/asset/payTo/validUntil) skipped
  "no_authority"       AR-30..AR-32 authority always resolves
"""
from __future__ import annotations

import base64
import hashlib
import json
import re

from Crypto.Hash import keccak as _keccak
from eth_keys import KeyAPI
from eth_keys.datatypes import Signature as _EthSig

MUTATION = None

# ---------------------------------------------------------------- primitives


def keccak256(b: bytes) -> bytes:
    h = _keccak.new(digest_bits=256)
    h.update(b)
    return h.digest()


_B64U = re.compile(r"^[A-Za-z0-9_-]*\Z")


def b64u_decode_canonical(s):
    """Unpadded base64url with zero unused trailing bits (AR-15). Returns bytes or None."""
    if not isinstance(s, str) or not _B64U.match(s) or len(s) % 4 == 1:
        return None
    try:
        raw = base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except Exception:
        return None
    if base64.urlsafe_b64encode(raw).decode().rstrip("=") != s:
        return None
    return raw


class IJSONError(ValueError):
    pass


def _no_float(s):
    raise IJSONError("non-integer number: " + s)


def _no_const(s):
    raise IJSONError("constant: " + s)


def _int_plain(s):
    if s.startswith("-"):
        raise IJSONError("signed integer")
    return int(s)


def _pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise IJSONError("duplicate member " + k)
        out[k] = v
    return out


def _check_surrogates(v):
    if isinstance(v, str):
        if any(0xD800 <= ord(c) <= 0xDFFF for c in v):
            raise IJSONError("lone surrogate")
    elif isinstance(v, dict):
        for k, x in v.items():
            _check_surrogates(k)
            _check_surrogates(x)
    elif isinstance(v, list):
        for x in v:
            _check_surrogates(x)


def parse_ijson(raw: bytes):
    """AR-6 parser (Q3): strict UTF-8, no duplicates, no lone surrogates, integers only in plain decimal."""
    text = raw.decode("utf-8")  # strict; raises on invalid UTF-8 and on encoded surrogates
    v = json.loads(text, object_pairs_hook=_pairs, parse_float=_no_float,
                   parse_int=_int_plain, parse_constant=_no_const)
    _check_surrogates(v)
    return v


def try_ijson(raw):
    try:
        return True, parse_ijson(raw)
    except Exception:
        return False, None


def try_json_loose(raw):
    """For subject and offer records (Q11): standard JSON, duplicates refused."""
    try:
        v = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs)
        return True, v
    except Exception:
        return False, None


def _jcs_str(s: str) -> str:
    out = ['"']
    for c in s:
        o = ord(c)
        if c == '"':
            out.append('\\"')
        elif c == "\\":
            out.append("\\\\")
        elif c == "\b":
            out.append("\\b")
        elif c == "\t":
            out.append("\\t")
        elif c == "\n":
            out.append("\\n")
        elif c == "\f":
            out.append("\\f")
        elif c == "\r":
            out.append("\\r")
        elif o < 0x20:
            out.append("\\u%04x" % o)
        else:
            out.append(c)
    out.append('"')
    return "".join(out)


def _utf16_key(k: str):
    return k.encode("utf-16-be")


class JCSError(ValueError):
    pass


def jcs(v) -> bytes:
    """RFC 8785 for the value space used here (Q21): integers only."""
    return _jcs(v).encode("utf-8")


def _jcs(v) -> str:
    if v is True:
        return "true"
    if v is False:
        return "false"
    if v is None:
        return "null"
    if isinstance(v, int):
        if abs(v) > 2**53 - 1:
            raise JCSError("integer outside IEEE-754 exact range")
        return str(v)
    if isinstance(v, float):
        raise JCSError("non-integer number")
    if isinstance(v, str):
        return _jcs_str(v)
    if isinstance(v, list):
        return "[" + ",".join(_jcs(x) for x in v) + "]"
    if isinstance(v, dict):
        items = sorted(v.items(), key=lambda kv: _utf16_key(kv[0]))
        return "{" + ",".join(_jcs_str(k) + ":" + _jcs(x) for k, x in items) + "}"
    raise JCSError("unsupported type")


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


HEX32 = re.compile(r"^0x[0-9a-f]{64}\Z")
ADDR_ANY = re.compile(r"^0x[0-9a-fA-F]{40}\Z")
EIP155_SIGNER = re.compile(r"^eip155:([1-9][0-9]*):(0x[0-9a-f]{40})\Z")


def addr_eq(a, b):
    """Ethereum addresses compared case-insensitively; anything else byte-exact (Q18)."""
    if isinstance(a, str) and isinstance(b, str) and ADDR_ANY.match(a) and ADDR_ANY.match(b):
        return a.lower() == b.lower()
    return a == b


# ---------------------------------------------------------------- Ed25519 (Q22, AR-19, AR-20)

_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)
_IDENT = (0, 1, 1, 0)


def _padd(P, Q):
    x1, y1, z1, t1 = P
    x2, y2, z2, t2 = Q
    a = (y1 - x1) * (y2 - x2) % _P
    b = (y1 + x1) * (y2 + x2) % _P
    c = t1 * 2 * _D * t2 % _P
    d = z1 * 2 * z2 % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _pmul(s, P):
    Q = _IDENT
    while s > 0:
        if s & 1:
            Q = _padd(Q, P)
        P = _padd(P, P)
        s >>= 1
    return Q


def _peq(P, Q):
    x1, y1, z1, _ = P
    x2, y2, z2, _ = Q
    return (x1 * z2 - x2 * z1) % _P == 0 and (y1 * z2 - y2 * z1) % _P == 0


def _decompress(b: bytes):
    """RFC 8032 5.1.3 with canonical y (y < p). Returns point or None."""
    if len(b) != 32:
        return None
    y = int.from_bytes(b, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    if y >= _P:
        return None
    u = (y * y - 1) % _P
    v = (_D * y * y + 1) % _P
    x = u * pow(v, 3, _P) * pow(u * pow(v, 7, _P), (_P - 5) // 8, _P) % _P
    vx2 = v * x * x % _P
    if vx2 == u % _P:
        pass
    elif vx2 == (-u) % _P:
        x = x * _SQRT_M1 % _P
    else:
        return None
    if x == 0 and sign == 1:
        return None
    if (x & 1) != sign:
        x = _P - x
    return (x, y, 1, x * y % _P)


_GY = 4 * pow(5, _P - 2, _P) % _P
_B = _decompress(_GY.to_bytes(32, "little"))


def _order_exactly_L(P):
    if MUTATION == "ed25519_no_order":
        return True
    return (not _peq(P, _IDENT)) and _peq(_pmul(_L, P), _IDENT)


def ed25519_key_ok(key: bytes):
    """AR-19: canonical 32-byte encoding of a point of order exactly L."""
    A = _decompress(key) if isinstance(key, (bytes, bytearray)) else None
    return A is not None and _order_exactly_L(A)


def ed25519_verify(key: bytes, msg: bytes, sig: bytes) -> bool:
    """AR-20 + RFC 8032 5.1.7 (cofactorless). Assumes ed25519_key_ok(key) already checked."""
    A = _decompress(key)
    if A is None or not isinstance(sig, (bytes, bytearray)) or len(sig) != 64:
        return False
    R = _decompress(sig[:32])
    if R is None or not _order_exactly_L(R):
        return False
    S = int.from_bytes(sig[32:], "little")
    if S >= _L:
        return False
    if MUTATION == "ed25519_no_equation":
        return True
    k = int.from_bytes(hashlib.sha512(sig[:32] + key + msg).digest(), "little") % _L
    return _peq(_pmul(S, _B), _padd(R, _pmul(k, A)))


# ---------------------------------------------------------------- EIP-712

def _u256(n: int) -> bytes:
    return n.to_bytes(32, "big")


def _hstr(s: str) -> bytes:
    return keccak256(s.encode("utf-8"))


ACC_DOMAIN_TYPE = "EIP712Domain(string name,string version)"
ACC_TYPE = ("Acceptance(uint256 version,bytes32 contextId,string deliveryIssuer,string confirmingParty,"
            "uint256 signerChainId,address signerAccount,Authority authority,bytes32 termsDigest,"
            "bytes32 outcomeDigest,Subject subject,string disposition,uint64 issuedAt)")
AUTH_TYPE = "Authority(string mode,string profile,string reference)"
SUBJ_TYPE = "Subject(string profile,string reference)"
OFFER_DOMAIN_TYPE = "EIP712Domain(string name,string version,uint256 chainId)"
OFFER_TYPE = ("Offer(uint256 version,string resourceUrl,string scheme,string network,string asset,"
              "string payTo,string amount,uint256 validUntil)")


def _eip712_digest(domain_sep: bytes, struct_hash: bytes) -> bytes:
    if MUTATION == "eip712_no_domain":
        return keccak256(b"\x19\x01" + struct_hash)
    return keccak256(b"\x19\x01" + domain_sep + struct_hash)


def acceptance_digest(body: dict, chain_id: int, account: str) -> bytes:
    dom = keccak256(_hstr(ACC_DOMAIN_TYPE) + _hstr("x402 acceptance") + _hstr("0"))
    a = body["authority"]
    s = body["subject"]
    auth_h = keccak256(_hstr(AUTH_TYPE) + _hstr(a["mode"]) + _hstr(a["profile"]) + _hstr(a["reference"]))
    subj_h = keccak256(_hstr(SUBJ_TYPE) + _hstr(s["profile"]) + _hstr(s["reference"]))
    enc = (
        _hstr(ACC_TYPE + AUTH_TYPE + SUBJ_TYPE)
        + _u256(body["version"])
        + bytes.fromhex(body["contextId"][2:])
        + _hstr(body["deliveryIssuer"])
        + _hstr(body["confirmingParty"])
        + _u256(chain_id)
        + bytes(12) + bytes.fromhex(account[2:])
        + auth_h
        + bytes.fromhex(body["termsDigest"][2:])
        + bytes.fromhex(body["outcomeDigest"][2:])
        + subj_h
        + _hstr(body["disposition"])
        + _u256(body["issuedAt"])
    )
    return _eip712_digest(dom, keccak256(enc))


def offer_digest712(p: dict) -> bytes:
    dom = keccak256(_hstr(OFFER_DOMAIN_TYPE) + _hstr("x402 offer") + _hstr("1") + _u256(1))
    enc = (_hstr(OFFER_TYPE) + _u256(p["version"]) + _hstr(p["resourceUrl"]) + _hstr(p["scheme"])
           + _hstr(p["network"]) + _hstr(p["asset"]) + _hstr(p["payTo"]) + _hstr(p["amount"])
           + _u256(p["validUntil"]))
    return _eip712_digest(dom, keccak256(enc))


_SECP_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141


def _recover(digest: bytes, r: int, s: int, v01: int):
    try:
        pk = KeyAPI().ecdsa_recover(digest, _EthSig(vrs=(v01, r, s)))
        return pk.to_checksum_address().lower()
    except Exception:
        return None


# ---------------------------------------------------------------- body forms (AR-1, AR-4, AR-5, AR-11)

MEMBERS = ["version", "contextId", "deliveryIssuer", "confirmingParty", "signer", "authority",
           "termsDigest", "outcomeDigest", "subject", "disposition", "issuedAt"]


def member_forms(body: dict, form: str) -> dict:
    """Map member -> True if present and in its AR-5 form (and AR-11 for EIP-712 signer)."""
    ok = {}
    g = body.get
    ok["version"] = is_int(g("version")) and g("version") == 0
    for m in ("contextId", "termsDigest", "outcomeDigest"):
        ok[m] = isinstance(g(m), str) and bool(HEX32.match(g(m)))
    ok["deliveryIssuer"] = isinstance(g("deliveryIssuer"), str) and g("deliveryIssuer") != ""
    ok["confirmingParty"] = isinstance(g("confirmingParty"), str)
    sg = g("signer")
    if form == "eip712":
        ok["signer"] = signer_parts(sg) is not None
    else:
        ok["signer"] = isinstance(sg, str) and sg != ""
    a = g("authority")
    ok["authority_used"] = isinstance(a, dict) and all(isinstance(a.get(k), str) for k in ("mode", "profile", "reference"))
    ok["authority"] = ok["authority_used"] and set(a.keys()) == {"mode", "profile", "reference"}
    s = g("subject")
    ok["subject_used"] = isinstance(s, dict) and all(isinstance(s.get(k), str) for k in ("profile", "reference"))
    ok["subject"] = ok["subject_used"] and set(s.keys()) == {"profile", "reference"}
    ok["disposition"] = isinstance(g("disposition"), str)
    ia = g("issuedAt")
    ok["issuedAt"] = is_int(ia) and 0 <= ia <= 2**53 - 1
    return ok


def signer_parts(sg):
    if not isinstance(sg, str):
        return None
    m = EIP155_SIGNER.match(sg)
    if not m:
        return None
    cid = int(m.group(1))
    if not (1 <= cid <= 2**256 - 1):
        return None
    if m.group(2) == "0x" + "0" * 40:
        return None
    return cid, m.group(2)


# ---------------------------------------------------------------- subject x402ev/1 (AR-23, AR-27)

def _issuer_entries(trust, issuer):
    return [e for e in (trust.get("issuers") or []) if isinstance(e, dict) and e.get("issuer") == issuer]


def issuer_ed_keys(trust, issuer):
    """List of (kid or None, 32-byte key) for an issuer."""
    out = []
    for e in _issuer_entries(trust, issuer):
        for k in e.get("keys") or []:
            if isinstance(k, dict) and "ed25519" in k:
                raw = b64u_decode_canonical(k["ed25519"])
                if raw is not None and len(raw) == 32:
                    out.append((k.get("kid"), raw))
    return out


def issuer_addresses(trust, issuer):
    out = []
    for e in _issuer_entries(trust, issuer):
        for k in e.get("keys") or []:
            if isinstance(k, dict) and isinstance(k.get("address"), str):
                out.append(k["address"])
    return out


CONTENT_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}\Z")
NETWORK_EIP155 = re.compile(r"^eip155:([0-9]+)\Z")


def authenticate_x402ev(raw: bytes, trust: dict, issuer: str):
    """Returns dict with evidenceRef, payer, outcome_digest, outcome_time, payment, publicKey; or None (unavailable)."""
    ok, info = try_json_loose(raw)
    if not ok or not isinstance(info, dict):
        return None
    for k in ("evidenceRef", "scheme", "canonicalization"):
        if not isinstance(info.get(k), str):
            return None
    pay = info.get("payment")
    if not isinstance(pay, dict) or not all(isinstance(pay.get(k), str) for k in ("network", "payer", "payee", "amount", "asset")):
        return None
    for k in ("request", "delivery", "signer"):
        if not isinstance(info.get(k), dict):
            return None
    signer = info["signer"]
    if signer.get("keyType") != "Ed25519":
        return None
    pub = b64u_decode_canonical(signer.get("publicKey"))
    if pub is None or len(pub) != 32:
        return None
    sigs = signer.get("signature")
    if not isinstance(sigs, str) or not sigs.startswith("base64url:"):
        return None
    sig = b64u_decode_canonical(sigs[len("base64url:"):])
    if sig is None or len(sig) != 64:
        return None
    body = {k: v for k, v in info.items() if k not in ("evidenceRef", "transparency")}
    body["signer"] = {k: v for k, v in signer.items() if k != "signature"}
    try:
        pre = jcs(body)
    except JCSError:
        return None
    if info["evidenceRef"] != "x402ev/1:sha256:" + hashlib.sha256(pre).hexdigest():
        return None
    listed = [k for _, k in issuer_ed_keys(trust, issuer)]
    if pub not in listed:
        return None
    if not ed25519_key_ok(pub) or not ed25519_verify(pub, pre, sig):
        return None
    if pay["payer"] == "" or pay["payee"] == "" or addr_eq(pay["payer"], pay["payee"]):
        return None
    dl = info["delivery"]
    cd = dl.get("contentDigest")
    if not isinstance(cd, str) or not CONTENT_DIGEST.match(cd):
        return None
    ts = dl.get("timestamp")
    if not is_int(ts):
        return None
    payer = None
    m = NETWORK_EIP155.match(pay["network"])
    if m and ADDR_ANY.match(pay["payer"]):
        payer = "eip155:%s:%s" % (m.group(1), pay["payer"].lower())
    return {
        "evidenceRef": info["evidenceRef"],
        "payer": payer,
        "outcome_digest": "0x" + cd[len("sha256:"):],
        "outcome_time": ts,
        "payment": pay,
        "publicKey": pub,
    }


def subject_pubkey_loose(raw):
    """AR-33 (Q8): the supplied subject's signer.publicKey if it parses, authenticated or not."""
    if raw is None:
        return None
    ok, info = try_json_loose(raw)
    if not ok or not isinstance(info, dict) or not isinstance(info.get("signer"), dict):
        return None
    pub = b64u_decode_canonical(info["signer"].get("publicKey"))
    return pub if pub is not None and len(pub) == 32 else None


# ---------------------------------------------------------------- terms (AR-29)

OFFER_FIELDS = {"version", "resourceUrl", "scheme", "network", "asset", "payTo", "amount", "validUntil"}
OFFER_STR = ("resourceUrl", "scheme", "network", "asset", "payTo", "amount")


def offer_payload(raw: bytes, trust: dict, issuer: str):
    """Authenticate one offer under the offer-and-receipt extension (Q15-Q17). Returns payload dict or None."""
    ok, env = try_json_loose(raw)
    if not ok or not isinstance(env, dict):
        return None
    fmt = env.get("format")
    extra = set(env.keys()) - {"acceptIndex"}
    if fmt == "jws":
        if extra != {"format", "signature"} or not isinstance(env["signature"], str):
            return None
        parts = env["signature"].split(".")
        if len(parts) != 3:
            return None
        hb, pb, sb = (b64u_decode_canonical(x) for x in parts)
        if hb is None or pb is None or sb is None:
            return None
        ok, hdr = try_json_loose(hb)
        if not ok or not isinstance(hdr, dict) or hdr.get("alg") != "EdDSA" or not isinstance(hdr.get("kid"), str):
            return None
        ok, p = try_json_loose(pb)
        if not ok or not isinstance(p, dict):
            return None
        if not (is_int(p.get("version")) and p["version"] == 1 and all(isinstance(p.get(k), str) for k in OFFER_STR)):
            return None
        if "validUntil" in p and not is_int(p["validUntil"]):
            return None
        msg = (parts[0] + "." + parts[1]).encode("ascii")
        for kid, key in issuer_ed_keys(trust, issuer):
            if kid is not None and kid != hdr["kid"]:
                continue
            if ed25519_key_ok(key) and ed25519_verify(key, msg, sb):
                return p
        return None
    if fmt == "eip712":
        if extra != {"format", "payload", "signature"}:
            return None
        p, sig = env["payload"], env["signature"]
        if not isinstance(p, dict) or set(p.keys()) != OFFER_FIELDS:
            return None
        if not (is_int(p["version"]) and p["version"] == 1 and is_int(p["validUntil"]) and p["validUntil"] >= 0
                and all(isinstance(p[k], str) for k in OFFER_STR)):
            return None
        if not isinstance(sig, str) or not re.match(r"^0x[0-9a-fA-F]{130}\Z", sig):
            return None
        sb = bytes.fromhex(sig[2:])
        r, s, v = int.from_bytes(sb[:32], "big"), int.from_bytes(sb[32:64], "big"), sb[64]
        if v in (27, 28):
            v -= 27
        if v not in (0, 1) or not (0 < r < _SECP_N and 0 < s < _SECP_N):
            return None
        rec = _recover(offer_digest712(p), r, s, v)
        if rec is None:
            return None
        if any(addr_eq(rec, a) for a in issuer_addresses(trust, issuer)):
            return p
        return None
    return None


def qualifying_offer_digests(terms, trust, issuer, subj):
    out = []
    for raw in terms:
        p = offer_payload(raw, trust, issuer)
        if p is None:
            continue
        if MUTATION != "no_offer_match":
            pay = subj["payment"]
            if p["network"] != pay["network"] or p["amount"] != pay["amount"]:
                continue
            if not addr_eq(p["asset"], pay["asset"]) or not addr_eq(p["payTo"], pay["payee"]):
                continue
            vu = p.get("validUntil", 0)
            if vu != 0 and vu < subj["outcome_time"]:
                continue
        try:
            out.append("0x" + hashlib.sha256(jcs(p)).hexdigest())
        except JCSError:
            continue
    return out


# ---------------------------------------------------------------- verify (AR-35)

class Refused(Exception):
    pass


def statement_id(body) -> str:
    return "x402accept/0:sha256:" + hashlib.sha256(jcs(body)).hexdigest()


def _key_unresolved(reason, policy):
    return {"result": "key_unresolved", "conditions": [], "reason": reason, "policy_refusal": policy}


def _malformed(conds):
    return {"result": "malformed", "conditions": sorted(conds)}


def verify(inp: dict) -> dict:
    """inp: record (bytes|None), subject (bytes|None), terms (list[bytes]), outcome (bytes|None),
    trust (dict), chain (list), contractAccounts (bool)."""
    trust = inp.get("trust") or {}
    kids = [k.get("kid") for k in (trust.get("keys") or []) if isinstance(k, dict)]
    if len(kids) != len(set(kids)):
        raise Refused("duplicate_kid")  # AR-18, Q5
    complete = trust.get("complete") is True  # AR-22
    rec = inp.get("record")
    # 1. no record
    if rec is None:
        return {"result": "no_record", "conditions": []}
    # 2. preflight
    ok, env = try_ijson(rec)
    if not ok or not isinstance(env, dict):
        return _malformed({"acceptance_member_invalid"})
    fmt = env.get("format")
    if fmt == "eip712":
        if set(env.keys()) != {"format", "payload", "signature"} or not isinstance(env["payload"], dict) \
                or not isinstance(env["signature"], str):
            return _malformed({"acceptance_member_invalid"})
        body = env["payload"]
        forms = member_forms(body, "eip712")
        used = ["version", "contextId", "deliveryIssuer", "confirmingParty", "signer", "authority_used",
                "termsDigest", "outcomeDigest", "subject_used", "disposition", "issuedAt"]
        if not all(forms[m] for m in used):
            return _malformed({"acceptance_member_invalid"})
        chain_id, account = signer_parts(body["signer"])
        digest = acceptance_digest(body, chain_id, account)
        sig_hex = env["signature"]
        payload_bytes = None
        signer_key = None
    elif fmt == "jws":
        if set(env.keys()) != {"format", "signature"} or not isinstance(env["signature"], str):
            return _malformed({"acceptance_member_invalid"})
        parts = env["signature"].split(".")
        if len(parts) != 3:
            return _malformed({"acceptance_member_invalid"})
        hb, pb, sb = (b64u_decode_canonical(x) for x in parts)
        if hb is None or pb is None or sb is None:
            return _malformed({"acceptance_member_invalid"})
        ok, hdr = try_ijson(hb)
        if not ok or not isinstance(hdr, dict) or set(hdr.keys()) != {"alg", "kid", "typ"} \
                or hdr["alg"] != "EdDSA" or not isinstance(hdr["kid"], str) or hdr["kid"] == "" \
                or hdr["typ"] != "x402-acceptance+jws":
            return _malformed({"acceptance_member_invalid"})
        ok, body = try_ijson(pb)
        if not ok or not isinstance(body, dict) or not isinstance(body.get("signer"), str) or body["signer"] == "":
            return _malformed({"acceptance_member_invalid"})
        forms = member_forms(body, "jws")
        payload_bytes = pb
    else:
        return _malformed({"acceptance_member_invalid"})

    # 3. key step
    if fmt == "eip712":
        entry = None
        for c in inp.get("chain") or []:
            if is_int(c.get("chainId")) and c["chainId"] == chain_id and isinstance(c.get("account"), str) \
                    and c["account"].lower() == account:
                entry = c
                break
        if entry is None or not isinstance(entry.get("code"), bool):
            return _key_unresolved("chain_state_unavailable", False)
        if entry["code"]:
            if inp.get("contractAccounts", True) is False:
                return _key_unresolved("contract_accounts_unsupported", False)
            if not re.match(r"^0x(?:[0-9a-f]{2})*\Z", sig_hex):
                return _malformed({"signature_invalid"})
            call = None
            dhex = "0x" + digest.hex()
            for cl in entry.get("calls") or []:
                if isinstance(cl, dict) and isinstance(cl.get("digest"), str) and isinstance(cl.get("signature"), str) \
                        and cl["digest"].lower() == dhex and cl["signature"] == sig_hex:
                    call = cl
                    break
            if call is None:
                return _key_unresolved("chain_state_unavailable", False)
            if "revert" in call:
                return _malformed({"signature_invalid"})
            ret = call.get("returns")
            rb = None
            if isinstance(ret, str) and re.match(r"^0x(?:[0-9a-fA-F]{2})*\Z", ret):
                rb = bytes.fromhex(ret[2:])
            if rb is None or len(rb) < 32 or rb[:32] != bytes.fromhex("1626ba7e") + bytes(28):
                return _malformed({"signature_invalid"})
            signer_account = account
        else:
            if not re.match(r"^0x[0-9a-f]{130}\Z", sig_hex):
                return _malformed({"signature_invalid"})
            sb = bytes.fromhex(sig_hex[2:])
            r, s, v = int.from_bytes(sb[:32], "big"), int.from_bytes(sb[32:64], "big"), sb[64]
            if v not in (27, 28) or not (0 < r < _SECP_N) or not (0 < s <= _SECP_N // 2):
                return _malformed({"signature_invalid"})
            if _recover(digest, r, s, v - 27) != account:
                return _malformed({"signature_invalid"})
            signer_account = account
    else:
        entries = [k for k in (trust.get("keys") or []) if isinstance(k, dict) and k.get("kid") == hdr["kid"]]
        if not entries:
            return _key_unresolved("key_missing", complete)
        match = [k for k in entries if k.get("signer") == body["signer"]]
        if not match:
            return _key_unresolved("signer_mismatch", complete)
        key = b64u_decode_canonical(match[0].get("key"))
        if key is None or len(key) != 32 or not ed25519_key_ok(key):
            return _key_unresolved("key_refused", complete)
        msg = (parts[0] + "." + parts[1]).encode("ascii")
        if not ed25519_verify(key, msg, sb):
            return _malformed({"signature_invalid"})
        signer_key = key
        signer_account = None

    # 4. malformed pass
    conds = set()
    member_ok = all(forms[m] for m in MEMBERS) and set(body.keys()) == set(MEMBERS)
    if not member_ok:
        conds.add("acceptance_member_invalid")
    if forms["disposition"] and body["disposition"] not in ("accepted", "rejected", "disputed"):
        conds.add("acceptance_member_invalid")  # AR-1
    if fmt == "jws":
        try:
            if jcs(body) != payload_bytes:
                conds.add("acceptance_member_invalid")  # AR-16
        except JCSError:
            conds.add("acceptance_member_invalid")
    # AR-34
    if forms["confirmingParty"] and body["confirmingParty"] == "":
        conds.add("confirming_party_absent")
    # AR-33
    di = body.get("deliveryIssuer") if forms["deliveryIssuer"] else None
    if di is not None:
        if (forms["confirmingParty"] and body["confirmingParty"] == di) or (forms["signer"] and body["signer"] == di):
            conds.add("acceptance_signer_is_issuer")
        if fmt == "jws":
            listed = [k for _, k in issuer_ed_keys(trust, di)]
            if signer_key in listed or (signer_key is not None and signer_key == subject_pubkey_loose(inp.get("subject"))):
                conds.add("acceptance_signer_is_issuer")
        else:
            if any(addr_eq(signer_account, a) for a in issuer_addresses(trust, di)):
                conds.add("acceptance_signer_is_issuer")
    # subject-dependent
    profile_known = forms["subject_used"] and body["subject"]["profile"] == "x402ev/1"
    subj = None
    if profile_known and di is not None and inp.get("subject") is not None:
        subj = authenticate_x402ev(inp["subject"], trust, di)
    offer_digests = []
    if subj is not None:
        # AR-24
        if forms["subject"] and forms["contextId"]:
            if body["subject"]["reference"] != subj["evidenceRef"] or \
                    body["contextId"] != "0x" + subj["evidenceRef"][len("x402ev/1:sha256:"):]:
                conds.add("acceptance_record_digest_mismatch")
        # AR-25
        if forms["outcomeDigest"]:
            bad = body["outcomeDigest"] != subj["outcome_digest"]
            if inp.get("outcome") is not None and "0x" + hashlib.sha256(inp["outcome"]).hexdigest() != body["outcomeDigest"]:
                bad = True
            if bad:
                conds.add("acceptance_outcome_digest_mismatch")
        # AR-26
        if forms["issuedAt"] and MUTATION != "no_precedes":
            if body["issuedAt"] < subj["outcome_time"]:
                conds.add("acceptance_precedes_outcome")
        # AR-29
        offer_digests = qualifying_offer_digests(inp.get("terms") or [], trust, di, subj)
        if offer_digests and forms["termsDigest"] and body["termsDigest"] not in offer_digests:
            conds.add("acceptance_terms_digest_mismatch")
    # 5.
    if conds:
        return _malformed(conds)
    disp = body["disposition"]
    # 6.
    if not profile_known:
        return {"result": "unknown", "conditions": [], "reason": "profile_unavailable", "disposition": disp}
    # 7.
    if subj is None or not offer_digests:
        return {"result": "unknown", "conditions": [], "reason": "evidence_unavailable", "disposition": disp}
    # 8. authority
    a = body["authority"]
    triple = (a["mode"], a["profile"], a["reference"])
    resolved = False
    if triple == ("direct", "payer/0", ""):
        resolved = subj["payer"] is not None and body["signer"] == body["confirmingParty"] == subj["payer"]
    elif triple == ("declared", "declared-evidence/0", ""):
        for e in trust.get("authority") or []:
            if isinstance(e, dict) and e.get("confirmingParty") == body["confirmingParty"] \
                    and e.get("signer") == body["signer"] and e.get("subjectProfile") == body["subject"]["profile"] \
                    and e.get("subjectReference") == body["subject"]["reference"]:
                resolved = True
                break
    if MUTATION == "no_authority":
        resolved = True
    if not resolved:
        return {"result": "unknown", "conditions": ["acceptance_authority_unresolved"], "disposition": disp}
    # 9.
    return {"result": "verified", "conditions": [], "disposition": disp}
