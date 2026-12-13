# delegation-ref-key-v1

Vectors for the section "`delegation_key` (additive, optional)" of
[`docs/spec/delegation-ref.md`](../../../docs/spec/delegation-ref.md). Judged against that file
on `main` from 2026-12-12; the tag `delegation-ref-v1.0` does not name the field.

`delegation_ref = SHA-256(JCS(delegation_artifact))`, every member included. The required
fields say what is granted, not which grant event it is: a grant revoked and issued again
with identical fields has the same `delegation_ref`, and a revocation that names the old
grant by `revoked_delegation_ref` also names the new one. A client-generated
`delegation_key` enters the hash and separates them.

Each vector holds two grants (`first_grant`, `regrant`) and one revocation of `first_grant`
by `revoked_delegation_ref`. `expected` is `true` when the two grants must share a
`delegation_ref`; `revocation_names_regrant` follows from it.

| id | delegation_key | expected | motivating mutant |
|---|---|---|---|
| `col-01-identical-no-key` | absent on both | `true` (the collision; both equal the spec example `69e672d1…`) | `missing-key-synthesized` |
| `key-02-distinct-keys` | different on each | `false` | `key-value-ignored` |
| `key-03-key-on-regrant-only` | regrant only | `false` | `delegation-key-not-hashed` |
| `key-04-key-reused` | same on both | `true` | — |

```
python3 build.py --check   # vectors.json is what build.py produces
python3 verify.py          # every vector scores as declared
python3 mutants.py         # each mutant is caught by the vector that names it
```

Mutants change how `verify.py` derives `delegation_ref`: `delegation-key-not-hashed` drops
the field before hashing, `key-value-ignored` hashes only its presence,
`missing-key-synthesized` adds a default key when the artifact has none (which would change
existing hashes). The vectors do not test whether a grant is valid, current or attributable;
`delegation_key` does not establish any of those.
