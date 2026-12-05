"""Run the clean-room checker over vectors.json and compare every normative output member (SPEC AR-36).

usage: python -I run.py VECTORS_JSON [--mutation NAME] [--out RESULTS_JSON]

A vector passes when, for each of result, conditions (as a set), disposition, reason and policy_refusal, the
member is present in the output exactly when it is present in `expect`, with an equal value. The vector's
`statementId`, when given, is compared separately (AR-21 is not result-changing).
"""
import base64
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x402ar  # noqa: E402

FIELDS = ["result", "conditions", "disposition", "reason", "policy_refusal"]


def _b(s):
    return None if s is None else base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def decode_inputs(vi):
    return {
        "record": _b(vi.get("record")),
        "subject": _b(vi.get("subject")),
        "terms": [_b(t) for t in vi.get("terms") or []],
        "outcome": _b(vi.get("outcome")),
        "trust": vi.get("trust") or {},
        "chain": vi.get("chain") or [],
        "contractAccounts": vi.get("contractAccounts", True),
    }


def compare(expect, got):
    diffs = []
    for f in FIELDS:
        e_has, g_has = f in expect, f in got
        if e_has != g_has:
            diffs.append(f)
            continue
        if not e_has:
            continue
        ev, gv = expect[f], got[f]
        if f == "conditions":
            if sorted(ev) != sorted(gv):
                diffs.append(f)
        elif ev != gv:
            diffs.append(f)
    return diffs


def main(argv):
    path = argv[1]
    mutation = None
    out = None
    if "--mutation" in argv:
        mutation = argv[argv.index("--mutation") + 1]
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
    x402ar.MUTATION = mutation
    raw = open(path, "rb").read()
    data = json.loads(raw)
    rows = []
    n_ok = 0
    sid_ok = sid_n = 0
    for v in data["vectors"]:
        inp = decode_inputs(v["inputs"])
        try:
            got = x402ar.verify(inp)
        except x402ar.Refused as e:
            got = {"refused": str(e)}
        except Exception as e:  # a crash is a failure, recorded as such
            got = {"crash": "%s: %s" % (type(e).__name__, e)}
        diffs = compare(v["expect"], got)
        ok = not diffs
        n_ok += ok
        sid = None
        if v.get("statementId") is not None:
            sid_n += 1
            try:
                ok_b, env = x402ar.try_ijson(inp["record"])
                body = env["payload"] if env.get("format") == "eip712" else None
                if body is None:
                    seg = env["signature"].split(".")[1]
                    body = x402ar.parse_ijson(x402ar.b64u_decode_canonical(seg))
                sid = x402ar.statement_id(body)
            except Exception as e:
                sid = "error: %s" % e
            sid_ok += sid == v["statementId"]
        rows.append({
            "id": v["id"], "case": v["case"], "variant": v["variant"], "form": v["form"],
            "compared": FIELDS, "expected": v["expect"], "obtained": got, "ok": ok, "diff": diffs,
            "statementId": {"expected": v.get("statementId"), "obtained": sid,
                            "ok": None if v.get("statementId") is None else sid == v["statementId"]},
        })
    summary = {
        "vectors_sha256": hashlib.sha256(raw).hexdigest(),
        "mutation": mutation,
        "pass": n_ok, "total": len(rows), "score": "%d/%d" % (n_ok, len(rows)),
        "statementId": "%d/%d" % (sid_ok, sid_n),
    }
    if out:
        with open(out, "w") as fh:
            json.dump({"summary": summary, "vectors": rows}, fh, indent=1, sort_keys=True)
            fh.write("\n")
    print(json.dumps(summary))
    for r in rows:
        if not r["ok"]:
            print("FAIL", r["id"], r["diff"], "expected", json.dumps(r["expected"]), "obtained", json.dumps(r["obtained"]))
    return 0 if n_ok == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
