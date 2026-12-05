"""Billing audit against commitments made at the time of service.

Two cases, plus a control line:

  control  A real service, committed when it happened, billed later.
  case 1   A billed line with no earlier commitment. The check catches it.
  case 1b  Same, but the provider commits the line after the bill was
           issued, trying to backfill it. The check still catches it.
  case 2   A false service, committed when it supposedly happened, so the
           record is internally consistent. The check cannot catch it.

Run:  python3 -I examples/billing-commitment-worked-example/cases.py
Exits 0 when every line gets its expected outcome and the control and case 2
are indistinguishable to the verifier; exits 1 otherwise.

Assumption this example does not implement: the commitment log is kept by a
party other than the provider (the insurer or a third party), is append-only,
and assigns committed_at itself. If the provider keeps the log, or can
rewrite it, none of the outcomes below mean anything.
"""

from __future__ import annotations

import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "plugins" / "agt_evidence_anchor"))

from action_ref import compute_action_ref  # noqa: E402

PROVIDER_AGENT = "clinic-north/billing-agent"
ACTION_TYPE = "service.rendered"

# What the provider committed, at the time of each service, to a log it does
# not control. committed_at is assigned by the log keeper.
COMMITMENT_LOG = [
    {
        # control: the session took place
        "action_ref": compute_action_ref(
            PROVIDER_AGENT, ACTION_TYPE, "claim:WC-0412/physio-45min", "2026-11-03T14:00:00.000Z"
        ),
        "committed_at": "2026-11-03T14:00:04.211Z",
    },
    {
        # case 2: the session did NOT take place, but the provider committed
        # it at the time anyway
        "action_ref": compute_action_ref(
            PROVIDER_AGENT, ACTION_TYPE, "claim:WC-0412/physio-45min", "2026-11-17T14:00:00.000Z"
        ),
        "committed_at": "2026-11-17T14:00:03.870Z",
    },
    {
        # case 1b: backfilled after the bill went out
        "action_ref": compute_action_ref(
            PROVIDER_AGENT, ACTION_TYPE, "claim:WC-0412/physio-45min", "2026-11-24T14:00:00.000Z"
        ),
        "committed_at": "2026-12-01T10:12:55.402Z",
    },
]

BILL = {
    "issued_at": "2026-11-30T09:00:00.000Z",
    "lines": [
        {
            "label": "control",
            "fields": {
                "agent_id": PROVIDER_AGENT,
                "action_type": ACTION_TYPE,
                "scope": "claim:WC-0412/physio-45min",
                "timestamp": "2026-11-03T14:00:00.000Z",
            },
            "amount": "80.00",
            "truth": "service took place",
        },
        {
            "label": "case 1",
            "fields": {
                "agent_id": PROVIDER_AGENT,
                "action_type": ACTION_TYPE,
                "scope": "claim:WC-0412/physio-45min",
                "timestamp": "2026-11-10T14:00:00.000Z",
            },
            "amount": "80.00",
            "truth": "service did not take place; never committed",
        },
        {
            "label": "case 1b",
            "fields": {
                "agent_id": PROVIDER_AGENT,
                "action_type": ACTION_TYPE,
                "scope": "claim:WC-0412/physio-45min",
                "timestamp": "2026-11-24T14:00:00.000Z",
            },
            "amount": "80.00",
            "truth": "service did not take place; committed only after the bill",
        },
        {
            "label": "case 2",
            "fields": {
                "agent_id": PROVIDER_AGENT,
                "action_type": ACTION_TYPE,
                "scope": "claim:WC-0412/physio-45min",
                "timestamp": "2026-11-17T14:00:00.000Z",
            },
            "amount": "80.00",
            "truth": "service did not take place; committed at the time anyway",
        },
    ],
}

EXPECTED = {
    "control": "COMMITMENT_PRECEDES_BILL",
    "case 1": "NO_PRIOR_COMMITMENT",
    "case 1b": "NO_PRIOR_COMMITMENT",
    "case 2": "COMMITMENT_PRECEDES_BILL",
}


def check_line(fields: dict, log: list, bill_issued_at: str) -> dict:
    """What a verifier can say about one billed line from the bytes alone.

    It sees the four fields on the bill and the log. It does not see the
    'truth' or 'amount' of the line: those are outside what it checks.
    Timestamps are fixed-width RFC 3339 UTC strings, so string order is time
    order.
    """
    ref = compute_action_ref(
        fields["agent_id"], fields["action_type"], fields["scope"], fields["timestamp"]
    )
    times = sorted(e["committed_at"] for e in log if e["action_ref"] == ref)
    if times and times[0] < bill_issued_at:
        return {
            "action_ref": ref,
            "outcome": "COMMITMENT_PRECEDES_BILL",
            "committed_at": times[0],
            "establishes": "a record with these four fields was committed before the bill was issued",
            "does_not_establish": "that the service took place, or that the billed amount is right",
        }
    return {
        "action_ref": ref,
        "outcome": "NO_PRIOR_COMMITMENT",
        "committed_at": times[0] if times else None,
        "establishes": "nothing with these four fields was committed before the bill was issued",
        "does_not_establish": "why: a missing commitment is a reason to ask, not proof of fraud",
    }


def main() -> int:
    results = {}
    for line in BILL["lines"]:
        results[line["label"]] = check_line(line["fields"], COMMITMENT_LOG, BILL["issued_at"])

    ok = True
    for line in BILL["lines"]:
        label = line["label"]
        got = results[label]["outcome"]
        mark = "OK  " if got == EXPECTED[label] else "FAIL"
        ok &= got == EXPECTED[label]
        print(f"{mark} {label:8} {got:26} (truth: {line['truth']})")

    # The point of case 2: apart from the identifier itself, the verifier's
    # answer for the false line has the same shape and the same outcome as
    # for the real one.
    shape = lambda r: {k: v for k, v in r.items() if k not in ("action_ref", "committed_at")}  # noqa: E731
    same = shape(results["control"]) == shape(results["case 2"])
    print(("OK  " if same else "FAIL") + " control and case 2 are indistinguishable to the verifier")
    ok &= same

    print(json.dumps(results, indent=2, sort_keys=True))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
