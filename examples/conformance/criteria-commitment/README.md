# criteria-commitment — were the acceptance checks fixed before the delivery record?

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
| `checks` | `BOUND`, `NOT_BOUND`, `MISMATCH` |
| `verdict` | `PASS` / `FAIL` of the presented checks, or none when there is an `error` |
| `pinned` | `true` when the verifier supplied its own copy of `commitment_ref`, it matched, and evaluation reached a result |
| `order` | `ESTABLISHED` only with `checks` = `BOUND` and anchor times that date the commitment strictly before the delivery record; otherwise `NOT_ESTABLISHED` |

On errors other than `CHECKS_MISMATCH`, the other fields hold their default values. `checks` = `NOT_BOUND` means the commitment
names no checks only when `error` is empty; with an error other than `CHECKS_MISMATCH` it says
nothing about the commitment (`neg-text-changed` commits to checks and reports `NOT_BOUND`). The
same errors report `pinned` = `false` even when the verifier's copy matches (`neg-text-changed`,
`neg-output-changed`).

## Limits

- Without the verifier's own copy of `commitment_ref`, someone who rewrites checks, commitment and
  delivery together passes. An outside date does not replace that copy: the rewritten records can be
  dated again and give `BOUND`, `PASS`, `ESTABLISHED` with `pinned` = `false` (vectors
  `everything-rewritten-not-pinned-LIMIT` and `everything-rewritten-and-reanchored-LIMIT`).
- `ESTABLISHED` means the commitment was dated before the delivery record. It does not show that the
  work was done after the commitment.
- `anchors` is taken as given. That both times come from one source outside the parties is the job
  of whoever builds it; the code does not check it.
- It does not show that the checks are good ones or that anyone accepted the commitment.

Run: `python3 verify.py`
