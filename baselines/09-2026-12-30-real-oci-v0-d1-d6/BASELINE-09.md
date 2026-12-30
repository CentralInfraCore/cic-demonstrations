# CIC Technology Demonstration Baseline 09 - v0 D1-D6 on a real cloud (VCN + Subnet), and a chained, signed history (synthetic)

Recorded: 2026-12-30. **DRAFT for the owner's review: not frozen, not pushed.** This is a demonstration baseline, **not a release, not a production acceptance**. Two measurements are kept apart and must not be read as one: (1) the six v0 phases on a **real Oracle Cloud Infrastructure** tenancy with two objects, and (2) a chained, Vault-signed history of the state and intent branches on a **synthetic** run. The real run's own history was chained but **not signed**.

**What it is.** The six v0 phases (D1 Bootstrap, D2 Observe, D3 Evolve, D4 Delete, D5 Select and promote, D6 Reconstruct) ran on a real provider with a VCN and a Subnet. The owner created, changed and deleted the objects with the owner's own provider profile; the Relay observed and versioned them and wrote to the provider only after the owner's authorisation, in D6. An Instance was planned and dropped (see "Why two objects").

## Pins
| Element | Value |
|---|---|
| CentralInfraCore/CIC_Relay `main`, merge of PR #349 | `8c1c565a368b81693e8520b33733c1f6a8cbcf3f` (on GitHub; contains the earlier PR #348 commit `c6fe78b`; #349 makes the release builder take the adopted Instance and Subnet identifiers from environment variables, with strict shape checks) |
| Oracle module | commit `88f8f105c8b5a9096ae608f657f154d67f58a145`, WASM sha256 `479fa6520802d6818c921be88e27f18955526b5bdd4417eae7851405809d98aa` |
| Primitive evaluator | sha256 `16089aba96fd69741b93f014008d6bc97d4646e239fba8c75b3def47f81c9eef` |
| Primitives release | `primitives/@v0.2.2`, release commit `534d8f20a05222456d1d4598ee89f6ad39e6e72a`, record sha256 `b41dd25bec1c03eb7073fc0dd2c2fa889c3e4180957a6b99089e72f29c74ef03` |
| Registry trust policy | sha256 `5de8a19953f37ac80143f6f3c2d66d75d8186412629a110d267167e500f778d0` |
| Go image | `golang@sha256:18ca4da30c300da23df0aa5a8e4c2bd2d1bffdebdd157069347b9460a121273a` |
| Orchestration scripts | `orchestration/` in this baseline: local repository commit `aba7174`, `git archive` tar sha256 `28df770431a8fc89d8af20e0d38d06427e0bafdcce3655b8cc4e79a1212cfd5c`. **The real run executed at `dbed1a9` plus three edits made during the run and committed afterwards as `ee63795`** (the executor reads the release from the real runtime path, a failed dry run stops the run, a resume script). The chain-signing commits (`df2a720`, `aba7174`) came after the real run and were **not** used in it. These commits are local and not pushed. |
| Provider | OCI, region eu-frankfurt-1, a dedicated test compartment |

## Result of the real run (see `evidence/`)
| Phase | Measured |
|---|---|
| D1 (owner) | VCN and Subnet created by the owner, 12:03 UTC |
| D2 | two adoptions; snapshot S0 `sha256:d9f5ef54...` |
| D3 (owner) | S1 VCN tag `team=net-a` (`c6f042ae...`), S2 Subnet tag `env=stage` (`7bee3d13...`), S3 VCN tag `team=net-b` (`95af886c...`); every change gives a different digest; the Relay read the real Subnet tag |
| D4 (owner) | ending the VCN before its dependent was refused (`HAS_DEPENDENTS`, HTTP 422); Subnet and VCN then ended; S4, confirmed absence, `bae215ab...` |
| D5 | the owner selected snapshot S2 (not the last one); intent commit `fa52e5e` derived from it; the dry run sent nothing; the provider audit showed no write by the Relay identity before the owner's confirmation |
| D6 | two creates, both HTTP 200 and bound; S5 `cfc7e4bc...` |
| Selected versus restored (S2 vs S5) | `MATCH` on the compared properties, no mismatches, new provider identities, restored Subnet in the restored VCN (`evidence/compare.json`) |
| Restored versus S3 | differs in one field (the VCN tag `team`): the reconstruction followed the selected state, not the last one |
| Offline package verification | 6 of 6 `ACCEPTED` (2 adoption, 2 create, 2 binding), `evidence/packages.tsv` |
| Endings | 2 ended bindings checked offline against the ledger: 0 problems (`evidence/endings.json`) |
| Independent check: the provider's own audit log | the Relay's writer identity made exactly **2** write (non-GET) calls: `CreateVcn` 12:47:07 and `CreateSubnet` 12:47:08 UTC, both after the owner's confirmation. The owner's seven writes (D1, D3, D4) are separate. The raw audit log is **not published**: it contains an account e-mail. |
| Evidence integrity | 417 files, `sha256sum -c` all OK (`evidence/run-evidence-SHA256SUMS` lists the digests; the files themselves are not in this repository) |
| End state | the owner's `cleanup` removed the Relay's two objects; the run's token was revoked with the admin token and checked (`invalid token`) |

## Chained, signed history (synthetic run, a different run)
The IaC repository of a run holds a `state` and an `intent` branch, written by plumbing commits. A new manifest `cic-tree-manifest/v5-chain` binds the v4 fields (tree, author, committer, message, signer public key) **plus the parent commit and the branch name**. These branches only grow, so the parent is known when a commit is made; the developer commit hook (v4) deliberately does not bind parents because of `--amend` and `rebase`, and is not changed. The tip's signature covers the history it names. The intent commit records its source state commit and snapshot digest; the verifier checks that link.

| Item | Measured |
|---|---|
| Signer | the Vault transit key used for developer commits; each signature is checked against the key's stored certificate before use |
| Synthetic two-object D1-D6 run, signed with the Vault key | `state` 6 commits and `intent` 1 commit verify (`chain-signing/chain-verify.json`); `MATCH`, 6 `ACCEPTED`, 2 endings |
| Negative control, a copy with the tip's message changed and the signature kept | verification fails, exit 1 (`chain-signing/chain-verify-tampered.json`) |
| A chain signed by another key | refused by the trust anchor (live check on a scratch repository; also in the tests) |
| Offline tests | 14, covering a changed message, changed content of the tip, a dropped commit, an unsigned commit, another key, a cut-back tip, another branch name, an intent whose source state is not on the state branch |
| Mutation check | 10 bindings and checks weakened one at a time; all are caught except the tree id versus its listing, which imply each other (removing both is caught) |

**The exact claim:** unauthorized rewriting of the history is cryptographically detectable, given the trusted key and the recorded head. It is not impossible: a chain rewritten and re-signed with another key is self-consistent, and a chain cut back to an older tip is still a valid chain; only the trust anchor and the recorded head catch those.

## What this baseline does not measure
- **`MATCH` is not full semantic identity.** It covers the compared properties only. The Subnet the Relay created has `prohibit-public-ip-on-vnic = False`; the owner-created original had `True`. The field is not in the S2/S5 projections, so `MATCH` does not see it. **Owner decision 2026-12-30: this stays a known limit; the v0 scope is not widened.**
- **Two objects, not three.** An Instance was planned. The provider answered `Out of host capacity` for the Always Free micro shape in its only permitted availability domain and for the A1.Flex shape in all three (provider side, not a CIC fault); the owner changed the scenario to VCN + Subnet. The three-object real run is open, and the Instance operation and its host reads (attachments, boot volume) were not measured on the provider in this run (documented by the #349 controls at policy level only).
- **The real run's history is chained but not signed.** The Vault-signed history is a synthetic run. They are not one integrated experiment.
- **The trust anchor is the public key of the signing key's certificate.** The certificate chain to the CIC source CA (the countersignature) is not verified by the chain verifier.
- **Findings of the real run that the simulator hid** (all in this baseline's history): the Instance adoption was refused by the host policy because the release builder bound only demo identifiers (fixed by #349); our audit check queried the tenancy root, not the run's compartment, so an earlier "0 writes" was not a measurement (fixed and re-measured, the figure above is the re-measured one); the executor read the release from the simulator's path and failed before any provider call (fixed; the failed first attempt is in `evidence/run-log.txt`); a run token cannot revoke itself by design, so the admin token revokes it.
- The audit log lags by minutes; the last check was about 20 minutes after the run.
- The tenancy's older observation VCN of an earlier baseline was not touched and remains.
- No independent external reproduction. The run cannot be reproduced without the owner's tenancy, identity and Vault. No reproduction from a clean checkout of the pins has been made.

## Redactions in the published evidence
Provider identifiers (OCIDs) are replaced by `ocid1.<kind>.<redacted>`; the raw audit log, the run's token and key files, and the run's IaC repository are not published; local home paths in the run log are replaced by `~`. The digest list covers all 417 evidence files, including the unpublished ones.

## Status
Developer run: done and cleaned up on the provider side. Independent external reproduction: pending. Baseline: draft.
