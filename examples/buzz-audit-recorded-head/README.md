# Checking a Buzz audit chain against a head recorded elsewhere

Worked example on the audit log of [block/buzz](https://github.com/block/buzz), read at
commit `9c2c95a24c0836109cb748acf9d2c5309ee39474` (17 December 2026). It does not imply
that Block has integrated, endorsed or participated in it.

```sh
python3 -I example.py
```

The script reimplements the version 2 encoding of `crates/buzz-audit/src/hash.rs` and the
walk of `verify_from_genesis` in Python, from reading the source. It reproduces the
digest pinned by the upstream test `encoding_versions_have_stable_digests`. No Buzz code
is run, and every entry is synthetic.

## What it shows

Buzz already has `buzz-admin audit-verify`, which walks a community chain from its first
entry and prints the head, and its help text says to record that head elsewhere. The
chain hash uses no key, so a writer with database access can change a row and recompute
every hash after it. The walk then passes.

The open pull request [#2715](https://github.com/block/buzz/pull/2715) adds `--expect-head N`,
which fails unless the verified head has reached `seq` N. It is aimed at a cut tail and
compares the `seq` only, so a rewrite of the same or greater length passes it. That
branch already reports `head_hash` alongside `head_seq`.

A recorded head catches that, provided the later check asks **whether the row at the
recorded `seq` still has the recorded hash**. Looking only for a head with an earlier
`seq` catches a cut tail, but not a rewrite of the same or greater length.

| Change after the head `(seq, hash)` was recorded | Walk from genesis | Hash at recorded `seq` |
|---|---|---|
| Newest rows deleted, below the recorded `seq` | passes | fails |
| Row edited and the chain rehashed | passes | fails |
| Same, then new rows appended | passes | fails |
| Row edited, hashes left as they were | fails | not reached |
| Oldest rows deleted | fails | not reached |

## Where to keep the head

Somewhere the database writer cannot change. To also show that the head existed by a
certain time, its digest can be timestamped, for example with OpenTimestamps over the
SHA-256 of the canonical JSON of `{community_id, hash, seq}`. **This example does not
create a timestamp**: it compares against a head held in memory.

## Limits

- Nothing after the last recorded head is covered: rows added later can still be cut.
- It does not show the log is complete. An action that was never written leaves no trace.
- A rewrite made before the head was recorded is recorded as if it were the history.
- It says nothing about who made a change or whether an entry is true.

## Prior work upstream

- SeanGearin described the unverifiable and truncatable chain
  ([#2620](https://github.com/block/buzz/issues/2620)) and proposed a fix
  ([#2715](https://github.com/block/buzz/pull/2715)).
- Steven Mih proposed a signed checkpoint over the head in a comment on #2620
  (9 November 2026), noting there that a writer who recomputes the unkeyed chain can rewrite it.
- duczer99 reported the field-boundary collision in the earlier encoding
  ([#4173](https://github.com/block/buzz/issues/4173)); the version 2 encoding read here
  frames every field with its length
  (change [#7492](https://github.com/block/buzz/pull/7492)).
