# envelope-algorithm-fields-v1

Vectors for one rule of [`docs/spec/action-ref.md`](../../../docs/spec/action-ref.md),
section "Algorithm fields are not committed" (added 2026-12-08, version 1.3):

> A verifier therefore MUST NOT choose a hash function or a serialization from these
> fields. [...] If `hash_algo` is present and is not `"sha256"`, or `preimage_format` is
> present and does not name RFC 8785 JCS (`"jcs-rfc8785"` and `"jcs-rfc8785-v1"` both do),
> the verifier MUST NOT report the receipt as verified. It also MUST NOT recompute with
> the declared values instead.

## Revision

This set is judged against `main` from commit 6066005 on. The tagged texts
`action-ref-v1.0` and `action-ref-v2.0` keep the older sentence, under which a hash change
would be carried by `hash_algo`, so the set does not apply to either tag. The vectors
change no digest: every `action_ref` here is a v1 value or a value that a v1 verifier
must refuse.

## What a run reproduces

Each vector is a receipt envelope and an expected verdict: `accept` (the verifier reports the
receipt as verified) or `reject` (it does not).

| Vector | Expected | Built to catch a verifier that |
|---|---|---|
| pos-01-canonical-fields | accept | (control) |
| pos-02-jcs-rfc8785-name | accept | accepts only `jcs-rfc8785-v1` |
| pos-03-fields-absent | accept | requires the fields to be present |
| neg-01-hash-algo-other-digest-sha256 | reject | does not check `hash_algo` |
| neg-02-preimage-format-other-digest-jcs | reject | does not check `preimage_format` |
| neg-03-hash-algo-selects-derivation | reject | recomputes with the declared `hash_algo` |
| neg-04-preimage-format-selects-serialization | reject | serializes as `preimage_format` declares |
| neg-05-hash-algo-case | reject | case-folds `hash_algo` |
| neg-06-preimage-format-prefix | reject | prefix-matches `preimage_format` |
| neg-07-hash-algo-null | reject | treats `null` as absent |

In neg-01, neg-02, neg-05, neg-06 and neg-07 the digest itself recomputes correctly: the
verdict comes from the field, not from the hash. In neg-03 and neg-04 the digest matches
only under the declared values, which the verifier must not use.

## Run

```
python3 build.py --check   # vectors.json is what build.py produces
python3 verify.py          # reference verifier: 10/10, exit 0
python3 mutants.py         # 9 mutants, each caught by the vector that names it
```

Standard library and this repository's `jcs.py`. No clock, no randomness, no network.

## Running your own implementation

`run_command.py` feeds each envelope, as compact JSON, to a command on stdin.
The command answers with its exit status: 0 means accept (it would report the receipt as
verified), and any other status means reject. A command that runs past 30 seconds counts as
reject. The script compares each verdict with `expected` and writes a JSON report.

```
python3 run_command.py --command "<your command>"
python3 run_command.py --command "python3 reference_command.py"   # this set's own verifier
python3 adapter_mutants.py                                        # 5 mutants of the adapter, each caught
```

`run_command.py` only transports inputs and compares outputs; the verdict is the command's.
`reference_command.py` wraps `verify_envelope()` from `verify.py`. A run with it uses the
vectors' author's implementation, not an independent one.

## Limits

- The reference verifier covers v1 strings only. A `v2:` string is reported
  `reject` because this set has no v2 vector, not because v2 is invalid.
- The rule concerns `hash_algo` and `preimage_format` only. These vectors do not test the
  preimage domain rules or the timestamp grammar; other sets in this directory do.
