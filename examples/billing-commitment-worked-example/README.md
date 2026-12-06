# billing-commitment-worked-example

**Status:** worked example, 2026-12-05. Not a spec, not a conformance profile, and not a claim about any insurer, provider or deployment.

## The setting

An insurer pays providers (clinics, hospitals) for services to the people it covers, and audits their bills: was each billed service real, and is the amount right? The case comes from the author's earlier work in workers' compensation insurance. Nothing here is drawn from a client.

The question is what `action_ref` ([spec](../../docs/spec/action-ref.md)) can and cannot add to that audit, without trusting the provider's own system.

## The setup

- At the time of each service, the provider commits an `action_ref` over four fields (`agent_id`, `action_type`, `scope`, `timestamp`) to a log.
- **Assumption, not implemented here:** the log is kept by someone other than the provider (the insurer or a third party), it is append-only, and the log keeper assigns `committed_at`. If the provider keeps the log or can rewrite it, none of the outcomes below mean anything.
- Later the provider issues a bill. For each billed line, the auditor recomputes `action_ref` from the four fields on the bill and looks for it in the log, committed before the bill was issued.

## The cases

| Line | What really happened | Verifier outcome | Caught? |
|---|---|---|---|
| control | Service took place, committed at the time | `COMMITMENT_PRECEDES_BILL` | n/a |
| case 1 | Service did not take place, never committed | `NO_PRIOR_COMMITMENT` | yes |
| case 1b | Service did not take place, committed only after the bill went out | `NO_PRIOR_COMMITMENT` | yes |
| case 2 | Service did not take place, but the provider committed it at the time anyway | `COMMITMENT_PRECEDES_BILL` | **no** |

Run it:

```
python3 -I examples/billing-commitment-worked-example/cases.py
```

It exits 0 only when every line gets the outcome above and the verifier's answer for case 2 has the same shape and outcome as for the control.

## What the check establishes

- **Case 1 and 1b:** a billed line that was not committed before the bill stands out, whether it was never committed or backfilled afterwards. That is a reason to ask the provider, not proof of fraud.
- A line whose four fields were changed after the commitment recomputes to a different `action_ref` and stands out the same way.
- An exact duplicate of a billed line gives the same `action_ref`, so an auditor comparing lines can spot the repeat (`cases.py` does not check for repeats). A duplicate with a shifted timestamp gives a new `action_ref`. It falls under case 1 only if no commitment for the shifted record was made before the bill; a provider that also committed the shifted record in time gets a prior commitment for it.

## What it does not establish

- **Case 2: that the service took place.** A provider willing to commit a false service at the time gets a matching identifier. The record is false but internally consistent, and the verifier gives it the same outcome, with the same shape, as the control. Closing that gap needs evidence from someone other than the provider, such as the patient's confirmation or a record from the equipment, committed independently.
- **The amount.** It is not one of the four fields, so an inflated price is outside this check.
- **Anything about the log itself.** Who keeps it, whether it is append-only and who assigns `committed_at` are the assumptions above, not properties this example proves.
- **Dates.** `cases.py` compares `committed_at` with the bill's `issued_at` as strings and does not validate either. That is correct here only because every value has the same fixed-width form (`YYYY-MM-DDTHH:MM:SS.sssZ`).

## Files

- `cases.py`: the scenario, the check and the expected outcomes. It uses this repository's `compute_action_ref` (`plugins/agt_evidence_anchor/action_ref.py`).
