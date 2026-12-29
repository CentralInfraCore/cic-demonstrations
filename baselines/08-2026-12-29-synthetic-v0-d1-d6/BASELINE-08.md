# CIC Technology Demonstration Baseline 08 - v0 D1-D6 - the full six-phase lifecycle, S2 reconstructed

Recorded: 2026-12-29. Measurement scope: **synthetic provider only** (a local provider simulator and a throw-away dev Vault). This is a demonstration baseline, **not a release, not a production acceptance, not a real-cloud result**. The real-cloud run is not part of it and has not been made.

**What it is.** The first complete synthetic run of the six v0 phases (D1 Bootstrap, D2 Observe, D3 Evolve, D4 Delete, D5 Select and promote, D6 Reconstruct) with the three orchestration scripts: state snapshot export, deterministic promotion of a state commit to the intent branch, and execution of an intent commit through the existing Decision - Approval - Execute mechanism. The state selected for reconstruction is **S2, not the last state S3**.

## Pins
| Element | Value |
|---|---|
| CentralInfraCore/CIC_Relay, branch `feature/external-absence-release` | `17845870e6a61b2d72b16c49f079d39708f053ed` (base `4d49851`). On GitHub as branch `feature/external-absence-release` (CIC_Relay PR #348), **not merged**; the pinned commit is not an ancestor of `main`. |
| Production code of that branch | identical to `671a124`; later commits change test code only (driver steps, a stub fix) |
| Oracle module, WASM, evaluator | the f04 set of Baseline 07: module commit `5644888`, `harness/artifacts/oracle-module-e135.wasm` sha256 `3b8bd8f9a9b1cbac...` (full value in Baseline 07), evaluator sha256 `16089aba...` |
| Orchestration scripts | `orchestration/` in this baseline (local repository commit `0625e6b`, `git archive` tree sha256 `30d475528af31a417e9e07b77d04eb66617ffad62e1bbb06ecf17d6af68c22a4`) |
| Go image | `golang@sha256:18ca4da30c300da23df0aa5a8e4c2bd2d1bffdebdd157069347b9460a121273a` |

## Result (see `evidence/`)
| Item | Measured |
|---|---|
| Phases | D1-D6 ran to the end (`evidence/run-log.txt`, final line `done`) |
| Provider writes by the Relay through D5 (including the dry run of the execution) | 0 |
| Provider writes in D6 | 3, the three creates, after the authorisation |
| External changes in D3 | 3 (VCN tag `team` net -> net-a -> net-b, Instance tag `env` prod -> stage); each changes the digest of the next snapshot |
| D4 | the VCN ending before its dependents is refused (`HAS_DEPENDENTS`); instance, subnet, VCN then ended on evidence, in that order |
| D5/D6 | S2 promoted to the intent branch; reconstruction from that intent commit |
| Selected versus restored (S2 vs S5) | `MATCH`, no mismatches; new provider identities; restored subnet lies in the restored VCN |
| Restored versus S3 | differs in one field (the VCN tag `team`), so the reconstruction followed the selected state, not the last one |
| Offline package verification | 9 of 9 `ACCEPTED` (3 adoption, 3 create, 3 binding), `evidence/packages.tsv` |
| Endings | 3 ended bindings checked offline against the ledger: 0 problems (`evidence/endings.json`) |

## Reproduce
`orchestration/demo/run_d1_d6.sh <run-dir>` with `V0_PINS` naming a harness pins file for the Relay tree and commit above, `V0_HARNESS` the `harness/` of this repository and `CIC_V0_CACHE` a module cache. It needs the Relay commit above, now fetchable from GitHub (PR #348). **No reproduction from a clean GitHub checkout has been made yet:** `harness/reproduce.sh` has no v0 mode, and the runner takes a local Relay tree through the pins file. The numbers above are the developer's own run of 2026-12-29. Offline tests of the scripts: `python3 -I -B orchestration/tests/test_v0_scripts.py`.

## Gates of the Relay change at this commit
| Gate | Result |
|---|---|
| Full `cmd/relay` suite with the f04 module | passes (the earlier 15 failures were a test-stub fault: the subnet list read was answered as the dependents read of a VCN) |
| docgate (Go, Rust, Python, pinned tools) | 0 undocumented declarations |
| Mutation `cmd/relay` | 100 % (1459 killed, 0 lived) |
| Mutation `pkg/controlledwrite` | 96.77 % (13 lived, none in code of this branch) |
| Mutation `pkg/m5evidence` | 98.03 % (21 lived, none in code of this branch) |
| Mutation `pkg/approval`, `pkg/resolutionjudge`, `pkg/approvalledger` | 94.22 %, 99.01 %, 91.53 % |

## What this baseline does not measure
- **No real cloud.** The simulator's Instance read does not show the absence of a public address; the snapshot records it as not shown. This needs measuring on the real provider.
- The ending of a binding has no package kind of its own; it is checked offline by the ledger replay and by `v0_verify_endings.py`.
- The launch-parameter file of the run is a placeholder; a real run needs the owner's file.
- **Oracle module pinned by the Relay CI (`a59e0fc`)** has a committed WASM that predates the v0 operations (`unknown op: create_vcn`): with it 92 tests of `cmd/relay` fail. The v0 checks are bound to the f04 module; no gate was weakened.
- Mutation gates were run with the repository's tooling on the developer's host, not in the pull-request CI. The Relay branch has had no CI run and no review.
- Signing keys of the run are run-time synthetic keys, not a CIC trust anchor. No independent external reproduction.
