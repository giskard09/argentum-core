# criteria-commitment — are the acceptance checks fixed when the job is created?

Draft conformance vectors. If a job commits only to the text of its specification, the executable
checks used to judge the delivery can be replaced and the commitment does not show it.

```
commitment     = {job_id, text_sha256, checks_sha256?}
commitment_ref = SHA-256("mycelium.criteria-commitment:v1:commitment:" || JCS(commitment))
delivery       = {commitment_ref, output_sha256}
delivery_ref   = SHA-256("mycelium.criteria-commitment:v1:delivery:" || JCS(delivery))
checks_sha256  = SHA-256(JCS(checks))
```

`checks` is a non-empty list of `{op, value}` with `op` in `contains`, `not_contains`, `max_bytes`.

| Result field | Values |
|--------------|--------|
| `checks` | `BOUND`, `NOT_BOUND` (the commitment names no checks), `MISMATCH` |
| `verdict` | `PASS` / `FAIL` of the presented checks, or none when an input does not hold |
| `pinned` | the verifier's own copy of `commitment_ref` matched |
| `order` | `ESTABLISHED` only with `checks` = `BOUND` and one outside source dating the commitment strictly before the delivery record; otherwise `NOT_ESTABLISHED` |

## Limits

- Without a `commitment_ref` or a time obtained outside the bundle, someone who rewrites checks,
  commitment and delivery together passes (vector `everything-rewritten-not-pinned-LIMIT`).
- `ESTABLISHED` means the commitment existed before the delivery record was dated. It does not show
  that the work was done after the commitment.
- It does not show that the checks are good ones, that the commitment was accepted by anyone, or
  that the anchor source is honest. `anchors` is taken as given by the verifier.

Run: `python3 verify.py`
