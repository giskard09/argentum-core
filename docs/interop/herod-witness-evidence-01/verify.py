"""Offline check of POPCORN witness receipts against draft-herod-witness-evidence-01.

  python3 -I verify.py [--out results.json]

Reads only files under sources/ (fetched beforehand, hashes in
sources/FETCH-LOG.txt). No network. Standard library plus `cryptography`
(ES256 verification only).

Two vectors:
  V1  our x402 payment of 2026-10-27, receipt pwr_c2e122b2..., the draft's
      worked example (pair_digest 4c0d3374...). The exact payload bytes were
      never disclosed (the receipt says payload_disclosed: false) and are not
      held locally, so step 1 is not run for V1.
  V2  the receipt of 2026-10-25 published whole, with its exact words, in
      personal-agent-protocol#37 comment 6406150578. Supplementary: it has
      the bytes, so step 1 can run. Its pair_digest has no published value;
      the bundle's pair_digest is computed here, so step 4 for V2 shows only
      internal consistency.

The bundles are assembled here from independent sources (RPC event logs,
AnchorRegistry logs, the published worked example), not supplied by the
witness. Steps follow the order in the task brief: payload digest, signature,
signed values against the bundle, pair digest, time interval. The draft
(section 7) numbers the pair digest recomputation as its step 2 and repeats
it from the signed values in its step 4; both are run, under step 4 here.

Where a step reads two ways, both readings are computed and reported, under
"readings". Nothing is chosen silently.
"""

from __future__ import annotations

import base64
import copy
import datetime
import hashlib
import json
import re
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

SRC = Path(__file__).resolve().parent / "sources"
USDC_BASE = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
ANCHOR_REGISTRY = "0x49feca52bc634a9ab773226d16619dec547794aa"
_HEX64 = re.compile(r"^[0-9a-f]{64}\Z")


# ---------------------------------------------------------------- keccak-256
# Pure-Python Keccak-256 (original Keccak padding 0x01, not SHA3's 0x06), used
# only to derive the AuthorizationUsed event topic instead of trusting a
# constant. Checked below against the empty-string Keccak-256 test value.
_RC = [
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
]
_ROT = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61], [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]]
_M = (1 << 64) - 1


def _rol(x, n):
    return ((x << n) | (x >> (64 - n))) & _M if n else x


def _keccak_f(a):
    for rc in _RC:
        c = [a[x][0] ^ a[x][1] ^ a[x][2] ^ a[x][3] ^ a[x][4] for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rol(c[(x + 1) % 5], 1) for x in range(5)]
        a = [[a[x][y] ^ d[x] for y in range(5)] for x in range(5)]
        b = [[0] * 5 for _ in range(5)]
        for x in range(5):
            for y in range(5):
                b[y][(2 * x + 3 * y) % 5] = _rol(a[x][y], _ROT[x][y])
        a = [[b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y]) for y in range(5)] for x in range(5)]
        a[0][0] ^= rc
    return a


def keccak256(data: bytes) -> bytes:
    rate = 136
    msg = bytearray(data) + b"\x01"
    while len(msg) % rate:
        msg += b"\x00"
    msg[-1] |= 0x80
    a = [[0] * 5 for _ in range(5)]
    for off in range(0, len(msg), rate):
        block = msg[off:off + rate]
        for i in range(rate // 8):
            x, y = i % 5, i // 5
            a[x][y] ^= int.from_bytes(block[8 * i:8 * i + 8], "little")
        a = _keccak_f(a)
    out = b""
    for i in range(4):
        out += a[i % 5][i // 5].to_bytes(8, "little")
    return out


assert keccak256(b"").hex() == "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
TOPIC_AUTH_USED = "0x" + keccak256(b"AuthorizationUsed(address,bytes32)").hex()


# ---------------------------------------------------------------- helpers
def b64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def load_keys() -> dict:
    ks = json.loads((SRC / "popcorn-keys.json").read_text(encoding="utf-8"))
    out = {}
    for k in ks["keys"]:
        assert k["kty"] == "EC" and k["crv"] == "P-256" and k["alg"] == "ES256"
        x, y = int.from_bytes(b64u(k["x"]), "big"), int.from_bytes(b64u(k["y"]), "big")
        out[k["kid"]] = ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key()
    return out, ks.get("popcorn_protocols", {})


def es256_verify(pub, jws: str) -> bool:
    h, p, s = jws.split(".")
    sig = b64u(s)
    if len(sig) != 64:
        return False
    der = encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big"))
    try:
        pub.verify(der, f"{h}.{p}".encode("ascii"), ec.ECDSA(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False


def rpc_result(name: str) -> dict:
    return json.loads((SRC / name).read_text(encoding="utf-8"))["result"]


def auth_used_nonce(txfile: str) -> tuple[str, int]:
    r = rpc_result(txfile)
    assert r["status"] == "0x1"
    logs = [l for l in r["logs"] if l["address"].lower() == USDC_BASE and l["topics"][0] == TOPIC_AUTH_USED]
    assert len(logs) == 1, txfile
    return logs[0]["topics"][2].lower(), int(r["blockNumber"], 16)


def anchored_value(txfile: str) -> str:
    r = rpc_result(txfile)
    assert r["status"] == "0x1"
    logs = [l for l in r["logs"] if l["address"].lower() == ANCHOR_REGISTRY]
    assert len(logs) == 1, txfile
    return logs[0]["topics"][1].lower()


def block_time(blockfile: str) -> str:
    t = int(rpc_result(blockfile)["timestamp"], 16)
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def pair(pid: str, pld: str) -> str:
    return hashlib.sha256(f"{pid}:{pld}".encode("ascii")).hexdigest()


def iso_ms(s: str) -> datetime.datetime:
    return datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=datetime.timezone.utc)


# ---------------------------------------------------------------- vectors
def build_vectors() -> list:
    vecs = []

    # V1: our payment, the draft's worked example.
    nonce1, blk1 = auth_used_nonce("rpc-receipt-0xc8599161b6a9a7ffaa66fde11f0ac2971a813148b071ca66da4b9a69d41c8425.json")
    pld1 = anchored_value("rpc-receipt-0x406631812795711328b19ac874acf07b3797fb9b7d2aa654c490c669faf7db02.json")
    comment = json.loads((SRC / "pap70-comment-7452913092.json").read_text(encoding="utf-8"))["body"]
    worked = re.search(r"pair digest from October 27, 2026 is ([0-9a-f]{64})", comment).group(1)
    anchored_pair = anchored_value("rpc-receipt-0xac80cc72e99380d2b1b53287e119803315ad6f7d55fbdc6e09caed6f1d47d74d.json")
    vecs.append({
        "id": "V1",
        "label": "our x402 payment 2026-10-27 (draft worked example)",
        "jws": (SRC / "receipt-2026-10-27.jws").read_text(encoding="ascii").strip(),
        "exact_bytes": None,
        "payment_tx_block_file": "rpc-block-0x32b1129.json",
        "bundle": {
            "payment_identifier": nonce1,
            "payload_digest": pld1,
            "pair_digest": worked,
        },
        "sources": {
            "payment_identifier": "AuthorizationUsed nonce, Base RPC receipt of tx 0xc8599161..., block %d" % blk1,
            "payload_digest": "AnchorRegistry log topic[1], Base RPC receipt of tx 0x40663181...",
            "pair_digest": "worked example in personal-agent-protocol#70 comment 7452913092",
            "pair_digest_also_anchored": anchored_pair,
        },
    })

    # V2: the 2026-10-25 receipt published with its exact words.
    nonce2, blk2 = auth_used_nonce("rpc-receipt-0x8c448d8447ed575e80b8676382cd0e93396b29a067ad4b2171da9b4ca5c001ce.json")
    c = (SRC / "pap37-comment-6406150578.md").read_text(encoding="utf-8")
    words = re.search(r"The exact words that were witnessed:\s*\n\n```\n(.*?)\n```", c, re.S).group(1)
    bytes_as_shown = words.encode("utf-8")
    pld2 = "0x" + hashlib.sha256(bytes_as_shown + b"\n").hexdigest()  # see reading P1
    vecs.append({
        "id": "V2",
        "label": "receipt of 2026-10-25 published with its exact words (supplementary)",
        "jws": (SRC / "receipt-2026-10-25-violet.jws").read_text(encoding="ascii").strip(),
        "exact_bytes": bytes_as_shown,
        "payment_tx_block_file": "rpc-block-0x329d92e.json",
        "bundle": {
            "payment_identifier": nonce2,
            "payload_digest": pld2,
            "pair_digest": pair(nonce2, pld2),
        },
        "sources": {
            "payment_identifier": "AuthorizationUsed nonce, Base RPC receipt of tx 0x8c448d84..., block %d" % blk2,
            "payload_digest": "SHA-256 of the exact words in personal-agent-protocol#37 comment 6406150578, with one trailing LF (reading P1)",
            "pair_digest": "computed here per section 3; no published value exists",
        },
    })
    return vecs


# ---------------------------------------------------------------- the steps
def check(vec: dict, keys: dict, protocols: dict, use_kid: str | None = None) -> dict:
    out: dict = {}
    b = vec["bundle"]
    h_b64, p_b64, _ = vec["jws"].split(".")
    header = json.loads(b64u(h_b64))
    payload = json.loads(b64u(p_b64))

    # Step 1: payload digest from the exact bytes.
    if vec["exact_bytes"] is None:
        out["1_payload_digest"] = {"result": "not_run", "why": "exact bytes not held (payload_disclosed: false)"}
    else:
        as_shown = "0x" + hashlib.sha256(vec["exact_bytes"]).hexdigest()
        with_lf = "0x" + hashlib.sha256(vec["exact_bytes"] + b"\n").hexdigest()
        out["1_payload_digest"] = {
            "result": "pass" if with_lf == b["payload_digest"] else "fail",
            "readings": {
                "P1a bytes exactly as shown in the code block": as_shown == b["payload_digest"],
                "P1b bytes as shown plus one trailing LF": with_lf == b["payload_digest"],
            },
        }

    # Step 2: signature against the published keys.
    kid = header.get("kid")
    protocol_id = payload.get("protocol_id")
    chosen = use_kid or kid
    key_ok = chosen in keys and list(keys).count(chosen) == 1
    proto_ok = protocol_id in protocols.get(chosen, [])
    sig_ok = key_ok and es256_verify(keys[chosen], vec["jws"])
    out["2_signature"] = {
        "result": "pass" if (sig_ok and proto_ok and header.get("alg") == "ES256") else "fail",
        "kid_in_header": kid,
        "kid_used": chosen,
        "protocol_id_signed": protocol_id,
        "protocol_id_allowed_for_key": proto_ok,
        "es256_valid": sig_ok,
    }

    # Step 3: signed payment identifier and payload digest against the bundle.
    s_pid = payload["payment_identifier"]
    s_pld = payload["commitment"]["payload_digest"]
    assert s_pld["algorithm"] == "sha-256"
    s_pld_hex = "0x" + b64u(s_pld["value"]).hex()
    s_pid_norm = "0x" + s_pid[len("eip3009_"):] if s_pid.startswith("eip3009_") else s_pid
    literal = (s_pid == b["payment_identifier"], s_pld["value"] == b["payload_digest"])
    normalized = (s_pid_norm == b["payment_identifier"], s_pld_hex == b["payload_digest"])
    out["3_signed_values"] = {
        "result": "pass" if all(normalized) else "fail",
        "signed_payment_identifier": s_pid,
        "signed_payload_digest": s_pld,
        "readings": {
            "S3a literal string equality of the signed values": {"payment_identifier": literal[0], "payload_digest": literal[1]},
            "S3b equality after converting to printed form (strip eip3009_, add 0x; base64url to lowercase hex)": {
                "payment_identifier": normalized[0], "payload_digest": normalized[1]},
        },
    }

    # Step 4: pair digest, from the bundle values and from the signed values.
    from_bundle = pair(b["payment_identifier"], b["payload_digest"])
    from_signed_norm = pair(s_pid_norm, s_pld_hex)
    from_signed_literal = pair(s_pid, s_pld["value"])
    out["4_pair_digest"] = {
        "result": "pass" if (from_bundle == b["pair_digest"] and from_signed_norm == b["pair_digest"]) else "fail",
        "recomputed_from_bundle_values": from_bundle,
        "recomputed_from_signed_values_printed_form": from_signed_norm,
        "readings": {
            "S3a signed values used literally": from_signed_literal == b["pair_digest"],
            "S3b signed values in printed form": from_signed_norm == b["pair_digest"],
        },
    }

    # Step 5: the signed time interval.
    win = payload["witness_window_utc"]
    e, l, w = iso_ms(win["earliest"]), iso_ms(win["latest"]), iso_ms(payload["witnessed_at_utc"])
    radius = payload["clock_accuracy_radius_ms"]
    internal = (
        e <= w <= l
        and (w - e).total_seconds() * 1000 == radius
        and (l - w).total_seconds() * 1000 == radius
        and int(w.timestamp() * 1000) == payload["unix_time_milliseconds"]
    )
    bt = block_time(vec["payment_tx_block_file"])
    btd = datetime.datetime.strptime(bt, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    out["5_time_interval"] = {
        "result": "pass" if internal else "fail",
        "window": win,
        "witnessed_at_utc": payload["witnessed_at_utc"],
        "readings": {
            "T5a interval is well formed and consistent with its own radius and unix time": internal,
            "T5b payment block time falls inside the signed window": e <= btd <= l,
        },
        "payment_block_time_utc": bt,
    }

    out["all_steps_run_pass"] = all(v["result"] == "pass" for v in out.values() if v["result"] != "not_run")
    return out


def negatives(vec: dict, keys: dict, protocols: dict) -> dict:
    """Each must make its step fail. Returns {name: failed_as_expected}."""
    res = {}

    v = copy.deepcopy(vec)
    h, p, s = v["jws"].split(".")
    sig = bytearray(b64u(s))
    sig[10] ^= 0x01
    v["jws"] = f"{h}.{p}." + base64.urlsafe_b64encode(bytes(sig)).decode().rstrip("=")
    res["N1 signature altered (one bit)"] = check(v, keys, protocols)["2_signature"]["result"] == "fail"

    v = copy.deepcopy(vec)
    pid, pld = v["bundle"]["payment_identifier"], v["bundle"]["payload_digest"]
    jcs = json.dumps({"payload_digest": pld, "payment_identifier": pid}, separators=(",", ":"), sort_keys=True)
    v["bundle"]["pair_digest"] = hashlib.sha256(jcs.encode()).hexdigest()
    res["N2a pair_digest as SHA-256(JCS({payment_identifier, payload_digest}))"] = check(v, keys, protocols)["4_pair_digest"]["result"] == "fail"

    v = copy.deepcopy(vec)
    v["bundle"]["pair_digest"] = hashlib.sha256(f"{pid[2:]}:{pld[2:]}".encode()).hexdigest()
    res["N2b pair_digest without 0x prefixes"] = check(v, keys, protocols)["4_pair_digest"]["result"] == "fail"

    v = copy.deepcopy(vec)
    v["bundle"]["pair_digest"] = hashlib.sha256(f"{pid}:{pld}".upper().replace("0X", "0x").encode()).hexdigest()
    res["N2c pair_digest with uppercase hex"] = check(v, keys, protocols)["4_pair_digest"]["result"] == "fail"

    v = copy.deepcopy(vec)
    last = v["bundle"]["payment_identifier"][-1]
    v["bundle"]["payment_identifier"] = v["bundle"]["payment_identifier"][:-1] + ("0" if last != "0" else "1")
    r = check(v, keys, protocols)
    res["N3 payment_identifier changed (last hex digit)"] = r["3_signed_values"]["result"] == "fail"

    res["N4a other published key (popcorn-time-2026-01)"] = check(vec, keys, protocols, use_kid="popcorn-time-2026-01")["2_signature"]["result"] == "fail"
    other = dict(keys)
    other["other-key"] = ec.derive_private_key(0x5EED, ec.SECP256R1()).public_key()
    res["N4b unrelated P-256 key"] = check(vec, other, {**protocols, "other-key": ["POPCORN-WITNESS/2.0"]}, use_kid="other-key")["2_signature"]["result"] == "fail"

    if vec["exact_bytes"] is not None:
        v = copy.deepcopy(vec)
        v["exact_bytes"] = v["exact_bytes"].replace(b"$0.001", b"$0.002")
        res["N5 exact bytes altered"] = check(v, keys, protocols)["1_payload_digest"]["result"] == "fail"

    v = copy.deepcopy(vec)
    h, p, s = v["jws"].split(".")
    pl = json.loads(b64u(p))
    pl["witness_window_utc"]["latest"] = "2099-01-01T00:00:00.000Z"
    v["jws"] = f"{h}." + base64.urlsafe_b64encode(json.dumps(pl, separators=(",", ":")).encode()).decode().rstrip("=") + f".{s}"
    res["N6 signed window edited without re-signing"] = check(v, keys, protocols)["2_signature"]["result"] == "fail"
    return res


def main(argv: list) -> int:
    keys, protocols = load_keys()
    out = {
        "draft": "draft-herod-witness-evidence-01",
        "event_topic_AuthorizationUsed": TOPIC_AUTH_USED,
        "vectors": [],
    }
    ok = True
    for vec in build_vectors():
        r = check(vec, keys, protocols)
        n = negatives(vec, keys, protocols)
        ok &= r["all_steps_run_pass"] and all(n.values())
        out["vectors"].append({
            "id": vec["id"],
            "label": vec["label"],
            "bundle": vec["bundle"],
            "sources": vec["sources"],
            "steps": r,
            "negative_controls_failed_as_expected": n,
        })
    out["all_pass"] = ok
    text = json.dumps(out, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    if "--out" in argv:
        Path(argv[argv.index("--out") + 1]).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
