# Baseline 08a — addendum: the intent is derived again from its source snapshot, and the demonstration repeated

This is an addendum to Baseline 08 (`../08-2026-12-29-synthetic-v0-d1-d6/`). **Nothing under the 08 directory is changed**: its measurement, pins, evidence and digest list stay as recorded. This directory has its own digest list (`SHA256SUMS`).

## The finding (an external review of PR #13)
In Baseline 08 the executor (`v0_execute_intent.py`) checked the digest of every intent file against the index and the digest of the source snapshot, but did not derive the expected intent from the snapshot again. An intent file and its recorded digest changed together passed the check: the claim that the intent comes from the selected historical state was checked less than it was stated. The review reproduced it locally: source S2 `team=net-a`, accepted intent `team=net-b`, exit 0.

## The change (orchestration repository commit `c8ff25f`; four files differ from the 08 copy)
- `bin/v0_promote.py`: the promotion of a snapshot is a pure function `derive(snapshot, state_commit, path, digest)`; `main` uses it.
- `bin/v0_execute_intent.py`: `load` derives the whole intent branch content (files and index) from the source snapshot with the promotion's own logic and refuses on any difference.
- `tests/test_v0_scripts.py`: the negative control `test_an_intent_changed_together_with_its_digests_is_refused` (intent file and index digest changed together; and an index field changed alone). It FAILS on the 08 executor and passes on the changed one; 10/10 tests pass.
- `demo/run_d1_d6.sh`: on failure it saves the container logs and one unfiltered driver output (diagnostics only; no change to what is measured).
No new Relay function and no new signing mechanism.

## The repeated synthetic run (`evidence/`)
Run `synth-4-f04o-recheck`; Relay tree `982c4c2f636e1b74baf3a1a4665747f3dab61876` (the content merged as PR #348, merge commit `c6fe78b0cab9`), Oracle f04o module `88f8f105…` with the f04o wasm; the synthetic provider simulator; nothing real called.
| result | value |
|---|---|
| provider writes by the Relay, D1–D5 / D6 | 0 / 3 |
| VCN ending before its dependents | refused, `HAS_DEPENDENTS` |
| promoted | S2 (not S3) |
| selected versus restored | `MATCH`, differs from S3 in 1 field (VCN `team`) |
| packages | 9 ACCEPTED |
| endings | 3, 0 problems |
These are the same results as the original measurement; the original run directories (`synth-2`, `synth-3-f04o`) are kept.

## What this does and does not show
It shows that the executor now refuses an intent that is not the promotion of its named source snapshot, and that the full synthetic lifecycle still gives the recorded results. It is still a synthetic run against the provider simulator; real OCI is not covered. Two earlier attempts of this recheck failed at D4 because of the author's own relative run path in a docker mount; they were not kept.

## Integrity
`SHA256SUMS` lists every file of this directory. Check: `cd baselines/08a-2026-12-29-intent-rederivation-recheck && sha256sum -c SHA256SUMS`. The 08 digest list is checked the same way in its own directory.
