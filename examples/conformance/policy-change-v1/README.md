# policy-change-v1: this set does not follow the current `authorization_ref` section

It differs from the `authorization_ref` section of `docs/spec/action-ref.md` in these ways:

- Its `action_ref` preimage has five fields (it adds `authorization_ref`), so its values are
  not `action-ref-v1` values, which use four.
- Its `authorization_ref` is the SHA-256 of the JCS policy snapshot, not of the four-field
  decision record.
- Its reference values carry a `sha256:` prefix.

The vectors are unchanged and `verify.py` still checks them as written.
