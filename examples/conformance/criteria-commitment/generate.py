#!/usr/bin/env python3
"""Writes vectors.json. Synthetic values only."""
import json
from pathlib import Path

from verify import checks_digest, commitment_ref, delivery_ref, sha

TEXT = "Deliver a release note that states the version and stays short."
STRICT = [{"op": "contains", "value": "version 2.0"}, {"op": "max_bytes", "value": 80}]
LOOSE = [{"op": "contains", "value": "version"}]
TIGHT = [{"op": "contains", "value": "version 2.0"}, {"op": "contains", "value": "checksum"}]
GOOD = "Release note: version 2.0 is out."
BAD = "Release note: a new version is out."
T1, T2 = 1800000000, 1800000600


def job(output=GOOD, checks=STRICT, committed=None, text=TEXT):
    """A consistent bundle. `committed` = checks whose digest goes into the commitment (or None)."""
    c = {"job_id": "job-1", "text_sha256": sha(text.encode())}
    if committed is not None:
        c["checks_sha256"] = checks_digest(committed)
    d = {"commitment_ref": commitment_ref(c), "output_sha256": sha(output.encode())}
    return {"spec_text": text, "checks": checks, "commitment": c, "delivery": d, "output": output}


def anchors(bundle, t_commit=T1, t_delivery=T2):
    return {commitment_ref(bundle["commitment"]): t_commit,
            delivery_ref(bundle["delivery"]): t_delivery}


vectors = []


def add(vid, bundle, pinned=None, times=None, error=None, checks="NOT_BOUND", verdict=None,
        order="NOT_ESTABLISHED"):
    v = {"id": vid, "bundle": bundle}
    if pinned:
        v["pinned_ref"] = pinned
    if times:
        v["anchors"] = times
    v["expected"] = {"error": error, "checks": checks, "verdict": verdict,
                     "pinned": pinned is not None and error in (None, "CHECKS_MISMATCH"),
                     "order": order}
    vectors.append(v)


def ref(b):
    return commitment_ref(b["commitment"])


# 1. Only the text is committed: the checks change, the verdict changes, nothing shows it.
text_only = job()
add("text-only-original-checks", text_only, pinned=ref(text_only), verdict="PASS")
swapped = job(checks=TIGHT)
add("text-only-checks-swapped-same-ref", swapped, pinned=ref(text_only), verdict="FAIL")
bad_only = job(output=BAD)
add("text-only-bad-output", bad_only, pinned=ref(text_only), verdict="FAIL")
add("text-only-bad-output-checks-loosened", job(output=BAD, checks=LOOSE), pinned=ref(text_only),
    verdict="PASS")

# 2. Text and checks committed: a change shows.
both = job(committed=STRICT)
add("checks-committed-swapped", job(checks=TIGHT, committed=STRICT), pinned=ref(both),
    error="CHECKS_MISMATCH", checks="MISMATCH")
rewritten = job(output=BAD, checks=LOOSE, committed=LOOSE)
add("everything-rewritten-pinned", rewritten, pinned=ref(both), error="COMMITMENT_NOT_PINNED")
add("everything-rewritten-not-pinned-LIMIT", rewritten, checks="BOUND", verdict="PASS")

# 3. Order.
late = job()
late_checks_record = {"job_id": "job-1", "checks_sha256": checks_digest(STRICT)}
t_late = anchors(late)
t_late[commitment_ref(late_checks_record)] = T2 + 600
add("checks-committed-after-delivery", late, pinned=ref(late), times=t_late, verdict="PASS")
add("commitment-anchored-after-delivery", both, pinned=ref(both),
    times=anchors(both, T2 + 600, T2), checks="BOUND", verdict="PASS")
add("same-anchor-time", both, pinned=ref(both), times=anchors(both, T2, T2), checks="BOUND",
    verdict="PASS")
add("no-anchors", both, pinned=ref(both), checks="BOUND", verdict="PASS")
add("only-commitment-anchored", both, pinned=ref(both), times={ref(both): T1}, checks="BOUND",
    verdict="PASS")

# 4. Controls.
add("control-meets", both, pinned=ref(both), times=anchors(both), checks="BOUND", verdict="PASS",
    order="ESTABLISHED")
fails = job(output=BAD, committed=STRICT)
add("control-does-not-meet", fails, pinned=ref(fails), times=anchors(fails), checks="BOUND",
    verdict="FAIL", order="ESTABLISHED")

# Other inputs altered.
add("neg-text-changed", dict(both, spec_text=TEXT + " Or anything."), pinned=ref(both),
    error="TEXT_MISMATCH")
add("neg-output-changed", dict(both, output=BAD), pinned=ref(both), error="OUTPUT_MISMATCH")
other = job(committed=LOOSE)
add("neg-delivery-cites-other", dict(both, delivery=other["delivery"]), pinned=ref(both),
    error="DELIVERY_CITES_OTHER_COMMITMENT")
add("neg-empty-checks", job(checks=[], committed=[]), error="CHECKS_INVALID")
add("neg-unknown-check", job(checks=[{"op": "always", "value": "x"}]), error="CHECKS_INVALID")
add("neg-boolean-limit", job(checks=[{"op": "max_bytes", "value": True}]), error="CHECKS_INVALID")
add("neg-extra-commitment-field",
    dict(both, commitment=dict(both["commitment"], note="x")), error="MALFORMED")

# One vector per rule.
for vid, check, output in [("control-too-long", {"op": "max_bytes", "value": 10}, GOOD),
                           ("control-forbidden-text", {"op": "not_contains", "value": "2.0"}, GOOD)]:
    b = job(output=output, checks=[check], committed=[check])
    add(vid, b, pinned=ref(b), checks="BOUND", verdict="FAIL")
add("neg-check-extra-key", job(checks=[{"op": "contains", "value": "a", "not": True}]),
    error="CHECKS_INVALID")
add("neg-empty-check-value", job(checks=[{"op": "contains", "value": ""}]), error="CHECKS_INVALID")
add("neg-boolean-anchor", both, pinned=ref(both), times=anchors(both, False, T2), checks="BOUND",
    verdict="PASS")
add("neg-bundle-extra-field", dict(both, note="x"), error="MALFORMED")
add("neg-commitment-not-object", dict(both, commitment=["x"]), error="MALFORMED")
add("neg-commitment-without-text", dict(both, commitment={"job_id": "job-1"}), error="MALFORMED")
add("neg-delivery-extra-field", dict(both, delivery=dict(both["delivery"], note="x")),
    error="MALFORMED")
add("neg-output-not-string", dict(both, output=1), error="MALFORMED")

# Checks, commitment and delivery rewritten and dated again, with no pinned copy: an outside date
# alone does not catch it.
redone = job(output=BAD, checks=LOOSE, committed=LOOSE)
add("everything-rewritten-and-reanchored-LIMIT", redone, times=anchors(redone), checks="BOUND",
    verdict="PASS", order="ESTABLISHED")
for vid, job_id in [("neg-empty-job-id", ""), ("neg-job-id-not-string", 1)]:
    add(vid, dict(both, commitment=dict(both["commitment"], job_id=job_id)), error="MALFORMED")

Path(__file__).with_name("vectors.json").write_text(
    json.dumps({"profile": "criteria-commitment", "vectors": vectors,
                "provenance": {"authored_by": "giskard09 (argentum-core)",
                               "verification_mode": "asserted",
                               "independently_reproduced_by": []}}, indent=2) + "\n")
print(len(vectors))
