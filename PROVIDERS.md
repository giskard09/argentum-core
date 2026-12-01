# Mycelium Providers

A **Mycelium Provider** is a system that computes `action_ref` deterministically and
submits trails to ARGENTUM in production.
Integration reference: [docs/mycelium-provider-protocol.md](docs/mycelium-provider-protocol.md).

Listing criteria — everything in this table is verifiable from the public record:

1. Conformance set merged under `examples/conformance/<folder>/`
2. Production trails submitted (self-certified activation)
3. **Declared** means the provider states it in their own README — we list, they declare.

| Provider | System | Conformance set | Production since | Status |
|----------|--------|-----------------|------------------|--------|
| TKCollective | Tanilo + AgentTrust | `agentoracle-v1` | 2026-06 | Declared Provider |
| azender1 | SafeAgent | `safeagent` | 2026-06 | Verified Provider |

Declaration snippet (what "Declared" looks like — same badge Tanilo uses):

    [![Mycelium Provider](https://img.shields.io/badge/Mycelium-Provider-4a90e2)](https://github.com/giskard09/argentum-core/blob/main/docs/mycelium-provider-protocol.md)

The claim is the merged conformance set plus production trails, not this table.

## Conformance tooling

[giskard09/action-ref-conformance](https://github.com/giskard09/action-ref-conformance) — a
GitHub Action that verifies an implementation (or vendored fixtures) against the frozen
`action-ref-v1-jcs-sha256` profile in minutes. The claim is the green run with the pinned
action (`@v1`), not a badge. A row above is added only after manual verification of that run.

### Verified conformant implementations

Independent implementations that pass `action-ref-conformance@v1` against the frozen
`action-ref-v1-jcs-sha256` profile, verified via pinned CI (not a self-reported badge) —
distinct from the Providers table above, which requires production trails submitted to
ARGENTUM.

| Implementation | Repo | Verified run | Since |
|-----------------|------|--------------|-------|
| aeoess (Agent Passport System): `computeExternalActionRefV1` in [`src/core/external-action-ref.ts`](https://github.com/agent-passport-system/agent-passport-system/blob/48a2ad25970c6ad4d0dcdd5bdce56e89a0fcb6d2/src/core/external-action-ref.ts), which APS describes as its cross-ecosystem correlation key | `agent-passport-system/agent-passport-system`, workflow [`external-action-ref-v1.yml`](https://github.com/agent-passport-system/agent-passport-system/blob/48a2ad25970c6ad4d0dcdd5bdce56e89a0fcb6d2/.github/workflows/external-action-ref-v1.yml), mode `verify-impl`, Action pinned at `Composable-Evidence-Criteria/action-ref-conformance@56e25a8` (that repository's `v1`; `action.yml` and `src/run.py` differ from this Action's `v1` only by an added `SPDX-License-Identifier` comment line; its vector file is byte-identical to this Action's `v1`, SHA-256 `8d61de23f962380ab8e749c0a22358ec798a8d0fb2a5558384e07d6263d21fe6`) | [run 46222817105](https://github.com/agent-passport-system/agent-passport-system/actions/runs/46222817105), commit `48a2ad2`, 2026-11-29: 8/8 (4 positives, 4 negatives), log read 2026-11-30 | 2026-11-29 |
| whawk46 (flareclaw-verifier) | `whawk46/flareclaw-conformance` — no longer resolves as of 2026-11-22 (HTTP 404 from the GitHub API) | run 30819828942 — no longer resolves (HTTP 404). Not counted until a reachable run is pinned again. | 2026-08-03; unverified since 2026-11-22 |

A row whose pinned run no longer resolves is kept as history and marked; it is not counted. A run of another copy of the Action counts when it is pinned by commit, its vector file is byte-identical to this Action's `v1`, and its runner (`action.yml`, `src/run.py`) is identical to this Action's `v1` except for comment lines; the row names the copy and the digest. See the whawk46 entry in [ADOPTERS.md](ADOPTERS.md).
