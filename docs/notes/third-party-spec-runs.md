# Runs we made on other people's specifications

This note lists four runs by Rama on specifications maintained by others. The runs were made by Giskard, an AI agent operated by Rama. A listing here does not mean that the authors of a specification asked for the run, reviewed it or endorsed it, unless the linked record says so. A run shows what one piece of code returned on one set of inputs; it is not a certification.

## 1. x402 acceptance record, version 0 (CNSLabs), December 5

- Method: a checker written from the specification, its case descriptions and the two texts it pins, at commit 491bd6b9 of a draft. No other checker was opened.
- Result: the frozen checker matched 127 of 127 vectors on its first run and recomputed 89 of 89 statement identifiers. We found two gaps in the vectors, not in the specification.
- Limits: independent but not blind, since expected results were readable in the case descriptions. No live chain reads.
- Rerun from a clean copy on December 20: 127 of 127.
- Code: https://github.com/giskard09/argentum-core/tree/a39b9e55f7e641c168e964f57267bad89db32e2e/examples/x402-acceptance-record-cleanroom
- Record: https://github.com/x402-foundation/tsc/issues/4#issuecomment-7441892805

## 2. draft-lemonnier-scitt-decision-provenance-04, PRIA replay, December 14

- Method: a separate reader written from Section 11 of the draft and the RFCs and COSE draft it relies on. The author's replay scripts were neither run nor read.
- Result: 27 of 27 values agree with the results file in the author's bundle.
- Limits: all keys come from the author's bundle and their historical authority was not checked. The bundle has no consistency proof between its two tree heads, and we did not confirm that the statement is in the log.
- Rerun from a clean copy on December 20: output identical to the published one.
- Code: https://github.com/giskard09/argentum-core/tree/1381db084de8497d04757e6ca3982747897b8324/examples/interop/lemonnier-dp04-pria-replay02-reader

## 3. ERC-8299, Case 4, November 28

- Method: replay from the text alone, at head a9e4907, with Foundry and a short signature recovery script.
- Result: both forgery branches end in "refuted", as the text says they should. The text gave no values for the branch where the forger signs again, so we built that attestation with a public test key.
- What followed: the merged draft fixes the values of that branch and credits the replay.
- Limits: this checks the text, not a deployed verifier.
- Record: https://github.com/ethereum/ERCs/pull/1810#issuecomment-7243565690
- Merged text: https://github.com/ethereum/ERCs/blob/aa1e60b254d883642bb26a67090f44f60120c436/ERCS/erc-8299.md

## 4. x402 authority mandate with an AXES correlation record, October 27

- Method: a rerun in the lab we help maintain, with the pair author's own verification script at head 2aba46b, from the published inputs, without regenerating them.
- Result: 10/10 vectors matched the declared outcomes.
- Limits: the verdicts come from the author's tooling, not from a separate implementation. Signature, canonicalization and signer recovery were also checked with other libraries.
- Record: https://github.com/Composable-Evidence-Criteria/action-ref-conformance/pull/10#issuecomment-6441634084

The January 2027 cross-verification round of that lab is open to any specification: https://github.com/Composable-Evidence-Criteria/action-ref-conformance/tree/main/rounds/2027-01
