# READ-LOG

Every file or URL read before and after the freeze, in order. Times are UTC. SHA-256 is of the bytes as fetched.
Source pin: CNSLabs/x402-acceptance-record commit 491bd6b9e858993aa4f7d58188d324a67eb77991 (resolved with `gh api repos/CNSLabs/x402-acceptance-record/commits/491bd6b9`).

| time (UTC) | what | sha256 | note |
|---|---|---|---|
| 2026-12-05T16:45:08Z | git tree listing of 491bd6b9 root (names only, gh api git/trees) | - | listing, no file contents |
| 2026-12-05T16:45:08Z | CNSLabs/x402-acceptance-record@491bd6b9e858993aa4f7d58188d324a67eb77991:README.md | e0148cf5b464bbed0c2c8c2744e38f5606946a39af7cf520be9a7daca8661ef7 | allowed |
| 2026-12-05T16:45:09Z | CNSLabs/x402-acceptance-record@491bd6b9e858993aa4f7d58188d324a67eb77991:SPEC.md | 82881ba0efdeb70fe64594f5af0c912ceb8e9190d7e91d5ed583335bf0176f4b | allowed |
| 2026-12-05T16:45:09Z | CNSLabs/x402-acceptance-record@491bd6b9e858993aa4f7d58188d324a67eb77991:CASES.md | fd8c8268e82ba7ae457507b0e3657dd42de2eb25d7cf973bd45d2fbceb5929f1 | allowed |
| 2026-12-05T16:45:09Z | CNSLabs/x402-acceptance-record@491bd6b9e858993aa4f7d58188d324a67eb77991:NOTICE.md | a3fd9dda3a5bba6674eb7711fc1a4abb564e6ccb911e5e35b03801b7f652ba0a | allowed |
| 2026-12-05T16:45:10Z | CNSLabs/x402-acceptance-record@491bd6b9e858993aa4f7d58188d324a67eb77991:LICENSE | f18a5cbf481bbc01079de9516a0d534ee33ea778ccd7ccb334f281dff847909c | allowed |
| 2026-12-05T16:45:10Z | CNSLabs/x402-acceptance-record@491bd6b9e858993aa4f7d58188d324a67eb77991:LICENSE-CC0 | a2010f343487d3f7618affe54f789f5487602331c0a8d03f49e9a7c547cf0499 | allowed |
| 2026-12-05T16:45:24Z | CNSLabs/x402-acceptance-record@491bd6b9e858993aa4f7d58188d324a67eb77991:conformance/vectors/vectors.json | 8c20c905ae9af000f9664ee78bf73a6ac2c47f501c221789b835121a0af16ec5 | allowed by brief (only this file under conformance/) |
| 2026-12-05T16:45:55Z | x402-foundation/x402@faa1c694c66a3732aaabbce93bdae140e521a67d:specs/extensions/extension-offer-and-receipt.md | 51151bd2b7dd174bc4a44b712234c074e45ca6c752c44ce077a94a4d97596ae9 | pinned by SPEC AR-29 / References |
| 2026-12-05T16:46:01Z | whawk46/x402@23b5c21125982961a2d4c13faf3cb5a6d6d7c03b:specs/extensions/execution_evidence.md (x402 PR #3682 head) | 97b084e5ee4ebf29aee81f31e4c2150d72388f3e578a0cd60c181a83a68d3491 | pinned by SPEC AR-27 / References |

## What of vectors.json was looked at before the freeze

Before the freeze, vectors.json was inspected by script for: top-level members (profile, specification,
generator, fixture), the fixture block, input member names and types, one full vector's `inputs` (AR-C01-a-eip712),
the shape of trust/chain/terms entries, which vectors carry `outcome` or `trust.complete`, and the key names and
value types of `expect` objects. No `expect` value was printed. Expected results per case were in any case visible
in CASES.md, which this run read in full: this is a run with the expected outputs visible in prose, not a run blind
to them. Nothing under conformance/ other than conformance/vectors/vectors.json was opened, listed or fetched,
apart from the root tree listing that shows the name `conformance` (logged above).

No checker, report, ledger or comment by others was opened: not conformance/checker*, r1/, DISAGREEMENTS.md,
IMPLEMENTATION-NOTES, provenance/, nor babyblueviper1/preaction-governance-conformance, x402-foundation/tsc#4
comments or holistis/x402-run-index. draft-krausz-verification-state-03 was not read; SPEC AR-18..AR-20 and AR-35
restate the key-step rules used.

Library documentation consulted from memory and by self-test only (checker/selftest.py): rfc8785 0.1.4, PyNaCl,
eth_account 0.14.0, eth_keys 0.8.0, pycryptodome keccak.
