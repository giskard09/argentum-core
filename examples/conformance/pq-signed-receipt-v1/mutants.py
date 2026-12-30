"""Mutants of the reference verifier. Each must change at least one verdict.

    python3 mutants.py
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = (HERE / "verify.py").read_text(encoding="utf-8")

MUTANTS = {
    "ml-dsa-not-required": ('REQUIRED_ALGS = ("ml-dsa-65", "ed25519")', 'REQUIRED_ALGS = ("ed25519",)'),
    "ed25519-not-required": ('REQUIRED_ALGS = ("ml-dsa-65", "ed25519")', 'REQUIRED_ALGS = ("ml-dsa-65",)'),
    "signature-not-verified": ('if not any(check_signature(', 'if not any(True or check_signature('),
    "key-read-from-receipt": ('and s.get("public_key") == trusted[alg]]\n        if not mine:', ']\n        trusted = {**trusted, alg: mine[-1]["public_key"]} if mine else trusted\n        if not mine:'),
    "first-entry-per-alg-only": ('if s.get("alg") == alg and s.get("public_key") == trusted[alg]]', 'if s.get("alg") == alg][:1]\n        mine = [s for s in mine if s.get("public_key") == trusted[alg]]'),
    "signature-order-fixed": ('sigs = [s for s in receipt.get("signatures") or [] if isinstance(s, dict)]', 'sigs = [s for i, s in enumerate(receipt.get("signatures") or []) if i >= len(receipt["signatures"]) - 2 and s.get("alg") == ["ml-dsa-65", "ed25519"][i % 2]]'),
    "action-ref-not-checked": ('    if not ok:\n        return "reject", reason\n', ''),
    "packet-version-ignored": ('if payload.get("packet_version") != "1.0":', 'if False:'),
    "hash-algo-ignored": ('if "hash_algo" in payload and payload["hash_algo"] != "sha256":', 'if False:'),
    "only-one-jcs-name": ('JCS_NAMES = ("jcs-rfc8785", "jcs-rfc8785-v1")', 'JCS_NAMES = ("jcs-rfc8785-v1",)'),
    "digest-not-compared": ('if digest != ref:', 'if False:'),
    "extra-field-allowed": ('sorted(pre) == sorted(PREIMAGE_KEYS)', 'set(PREIMAGE_KEYS) <= set(pre)'),
    "last-entry-decides": ('if not any(check_signature(alg, trusted[alg], s.get("signature"), data) for s in mine):', 'if not check_signature(alg, trusted[alg], mine[-1].get("signature"), data):'),
    "first-entry-decides": ('if not any(check_signature(alg, trusted[alg], s.get("signature"), data) for s in mine):', 'if not check_signature(alg, trusted[alg], mine[0].get("signature"), data):'),
    "every-entry-must-verify": ('if not any(check_signature(', 'if not all(check_signature('),
    "optional-fields-required": ('if "hash_algo" in payload and', 'if "hash_algo" not in payload or'),
    "preimage-format-ignored": ('if "preimage_format" in payload and payload["preimage_format"] not in JCS_NAMES:', 'if False:'),
    "null-as-absent": ('if "hash_algo" in payload and', 'if payload.get("hash_algo") is not None and'),
    "action-ref-case-folded": ('ref = payload.get("action_ref")', 'ref = str(payload.get("action_ref")).lower()'),
    "sorted-json-not-jcs": ('data = jcs_bytes(receipt["payload"])', 'data = json.dumps(receipt["payload"], sort_keys=True, separators=(",", ":")).encode()'),
    "signature-encoding-lax": ('if not (isinstance(signature_hex, str) and LOWER_HEX.fullmatch(signature_hex)):', 'if not isinstance(signature_hex, str):'),
}


def verdicts(src, doc):
    ns = {"__file__": str(HERE / "verify.py"), "__name__": "mutant"}
    exec(compile(src, "verify_mutant.py", "exec"), ns)
    out = []
    for v in doc["vectors"]:
        try:
            out.append(ns["verify_envelope"](v["envelope"], doc["trusted_keys"])[0])
        except Exception:
            out.append("error")
    return out


def main():
    doc = json.loads((HERE / "vectors.json").read_text(encoding="utf-8"))
    want = [v["expected"] for v in doc["vectors"]]
    bad = verdicts(SRC, doc) != want
    for name, (old, new) in MUTANTS.items():
        if SRC.count(old) != 1:
            print("BAD  %s: mutation site not found exactly once" % name)
            bad += 1
            continue
        got = verdicts(SRC.replace(old, new, 1), doc)
        diff = [doc["vectors"][i]["id"] for i in range(len(want)) if got[i] != want[i]]
        print("%s %-26s %s" % ("OK  " if diff else "BAD ", name, ", ".join(diff[:3]) or "survives"))
        bad += not diff
    print("\n%s" % ("all mutants caught" if not bad else "%d problem(s)" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
