# CentralInfraCore — Reproducible Technology Demonstrations

This repository provides independently reproducible technology demonstration baselines for the CentralInfraCore (CIC) ecosystem.

Each baseline identifies exact source revisions, build environments, execution procedures, verification results, and known limitations.

The purpose is not merely to demonstrate that a system works, but to enable external engineers to reproduce and challenge its technical claims.

**This is not a CIC release repository.** Nothing here is an official CIC release, a production acceptance or a statement that a complete infrastructure-management proof of concept exists.

## Baselines

| Baseline | Demonstration | Status |
|---|---|---|
| [01 — 2026-11-30](baselines/01-2026-11-30/) | Authenticated execution and the Engine evaluator boundary | Frozen. Developer reproduction: PASS. **External reproduction: pending.** |

## A later measurement, published elsewhere

On 2026-12-05 the developers measured a wider scope (two published network schemas, four evidence packages,
`full_acceptance = ACCEPTED`) in synthetic trust against a stubbed cloud provider. It is **not** a baseline of this
repository: nothing of it is copied or frozen here. Its description, pinned commits, packages and limits are in
[cic-factory](https://github.com/CentralInfraCore/cic-factory/tree/b5617c054f6da456aedfc67cd0c39fdd96b1772d/docs/poc-baseline-2026-12-05) at commit `b5617c0` (Hungarian). The developers re-ran it on their own machine
([record](https://github.com/CentralInfraCore/cic-factory/blob/b5617c054f6da456aedfc67cd0c39fdd96b1772d/docs/poc-baseline-2026-12-05/evidence/reproduction-local.txt)); **independent external reproduction is pending** there as well.
It is a technological proof-of-concept measurement, not a production acceptance.

## Baseline 01 — November 30, 2026

Authenticated WASM execution, cryptographic artifact admission, controlled execution boundaries, and deterministic semantic evaluation.

- Three pinned repositories
- Reproducible build and execution procedure
- Positive and negative acceptance tests
- No production credentials required
- Documented evidence and limitations

| Repository | Pinned commit | Tag |
|---|---|---|
| [CentralInfraCore/CIC_Relay](https://github.com/CentralInfraCore/CIC_Relay) | `2db0cbb2898ee07163f16094340eef0f3cba355e` | `baseline-01-2026-11-30` |
| [CentralInfraCore/cic-module-oracle-cloud](https://github.com/CentralInfraCore/cic-module-oracle-cloud) | `6f59c5efa02f589cba5fb94655a4ab7352105d52` | `baseline-01-2026-11-30` |
| [CentralInfraCore/cic-primitive-engine](https://github.com/CentralInfraCore/cic-primitive-engine) | `1501043eb15921de6fdf9c7d9a15d493e5fb1531` | `baseline-01-2026-11-30` |

What the baseline demonstrates, in the documented test environment: the authenticated execution infrastructure, the producer-to-consumer integration (the module's real release producer feeding the Relay's real admission, two releases accepted and ten refused with their named codes) and the Engine evaluator boundary (the real evaluator binary, driven by the Relay's client, returns the pinned verdict for every untampered differential vector and refuses malformed requests with named codes).

**Status:** technology demonstration baseline. Not a production release or a complete infrastructure management proof of concept.

External independent reproduction is pending. See [VALIDATION-STATUS.md](VALIDATION-STATUS.md).

## Where to start

1. [`baselines/01-2026-11-30/BASELINE-01.md`](baselines/01-2026-11-30/BASELINE-01.md) — the baseline, in English (a translation; the Hungarian original is [`BASELINE-01.hu.md`](baselines/01-2026-11-30/BASELINE-01.hu.md) and is authoritative).
2. [REPRODUCE.md](REPRODUCE.md) — how to run it, and what you need.
3. [`baselines/01-2026-11-30/REPORT.md`](baselines/01-2026-11-30/REPORT.md) — the developers' own run, for comparison with yours.
4. [DIGESTS.md](DIGESTS.md) — which digests cover which artifact (originals and translations are kept apart).
5. [LICENSING.md](LICENSING.md).

## How this repository is organised

- **`main` is the collection.** Each demonstration appears on `main` as its own directory, `baselines/<NN>-<date>-<short-name>/`, in the state in which it was recorded. Its own `BASELINE-<NN>.md` states the pins, what was measured, the explicit limits and the status. `main` receives a demonstration only when it is recorded; it is not a development line.
- **The branches are the development lines.** Work on a demonstration continues on a branch named `baseline/<NN>-<date>-<short-name>`, with its own isolated history. A branch can be ahead of what `main` shows; `main` does not follow it commit by commit, and the branches are deliberately not listed here, so this file does not go stale. List them with:
  ```
  git ls-remote --heads https://github.com/CentralInfraCore/cic-demonstrations.git 'baseline/*'
  ```
- **A directory contains no source code.** Pins name exact revisions of the other repositories; a `SHA256SUMS` covers the directory.
- **Each demonstration is authoritative for itself.** Its status (developer run, independent reproduction), its limits and its date are in its own document. Read the limits before the results.
- **Nothing here is a release, a production acceptance, or a statement that a complete infrastructure-management proof of concept exists.** A demonstration that touches a real cloud says so in its own document and states what was and was not measured.
- A recorded directory on `main` is not rewritten; a correction is a new commit that says what it corrects.

## What is deliberately not here

Internal review material and security finding material is not published in this repository.
