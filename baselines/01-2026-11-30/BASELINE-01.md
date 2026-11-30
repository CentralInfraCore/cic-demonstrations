# CIC Technology Demonstration Baseline 01

*English translation of `BASELINE-01.md` (the Hungarian original is authoritative and unchanged).*

Frozen: 2026-11-30 (the reproduction run was at 14:38 UTC). By the owner's decision this is a demonstration baseline that is preserved unchanged.

**What it is:** the fixture-based technology PoC in a state that can be reproduced with one command, from a clean directory, without any merge and without any credential.
**What it is NOT:** it is not a complete infrastructure-management PoC, not a release, and not a production acceptance.

| Repository | Commit | Branch |
|---|---|---|
| CentralInfraCore/CIC_Relay | `2db0cbb2898ee07163f16094340eef0f3cba355e` | integration/o1 |
| CentralInfraCore/cic-module-oracle-cloud | `6f59c5efa02f589cba5fb94655a4ab7352105d52` | integration/o1 |
| CentralInfraCore/cic-primitive-engine | `1501043eb15921de6fdf9c7d9a15d493e5fb1531` | feature/eval-cli (PR #67, draft) |

Go image: `golang@sha256:957952ae74dc010608717144399a59a2c6e82ea03d63be1c7ff6577c5a135f93`. Evaluator binary sha256: `ca18c5e0d1573286ceefba3fd960f50769d838a9d97c3d059131db1ccb79e5ba`.
CI result on Relay `2db0cbb`: 22 success, 1 skipped, 0 failure; on Engine `1501043`: 3/3 success.

## How to run (for an external expert)
Needed: git, docker, network access to github.com. No key, no token and no access to the developers' infrastructure is needed.
```
git clone https://github.com/CentralInfraCore/CIC_Relay.git && cd CIC_Relay
git checkout 2db0cbb2898ee07163f16094340eef0f3cba355e
scripts/poc_reproduce.sh <empty work directory>
```
Expected: `REPRODUCTION: PASS`; the `REPORT.md` names the three commits and the evaluator digest above. `REPORT.md` in this package is the developers' own run, for comparison.

## Explicit gaps (not hidden)
- **No reproduction by an external expert has happened yet.**
- **The registry (A1 policy-change check, `0f1b913`) and Forms (`c183e76`) are listed in the REPORT, but the script runs no step on them.**
- **The complete Forms → Engine → Relay semantic pipeline is not included** (Forms materialization is blocked on the real schemas; see the capability-gap matrix).
- Real OCI, production signing, countersigning, release, production: none, ON HOLD.
- The Engine commit is on the branch of a **draft PR**, not on `main`; the Relay and the module are on the `integration/o1` branch.
- The run depends on the docker image and on the network (dependencies are downloaded; it is not offline).
- A known, unfixed finding exists in the baseline: the `tools/canonicalize` CLI decodes through float64 (it is not on the baseline's path, but it exists).

## Immutability
The sha256 of the files is in `SHA256SUMS` in this directory. The baseline commits are marked in the three repositories by the annotated tag `baseline-01-2026-11-30` (published).
