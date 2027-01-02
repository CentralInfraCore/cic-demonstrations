<!-- SPDX-License-Identifier: CC-BY-NC-SA-4.0 -->
# Publication plan of the black-box environment (nothing here has been done; every step needs its own owner decision)

State: branch `feat/oci-blackbox-mock` in the worktree `_wt/oci-blackbox` (from cic-demonstrations `main` `93e34ba`), signed local commits only; not pushed,
no pull request, the workflow has never run on GitHub. Baseline 09 and the harness under `harness/` are unchanged by the branch (`git diff main -- harness baselines` is empty).

1. **Freeze the feature HEAD.** The commit the evidence names (`meta/run.json`: `runner.git_head`, `git_dirty: false`) is the commit to publish. Any later
   change means a new run on the new HEAD.
2. **Review the diff** as two parts: `blackbox/` (new, all of it) and `.github/workflows/oci-blackbox.yml` (new). Nothing else changes.
3. **Push the branch** (owner's word), open **one pull request** to `main` of cic-demonstrations, base `main`. The body names the findings and keeps them
   apart: harness and mock changes (this branch) versus production findings (Relay: BB-F2 line 192, BB-F4 decoder, BB-F8 subnet contract; none edited).
   Production findings go to their own repositories as issues, in English.
4. **CI**: the workflow is `workflow_dispatch` only, `permissions: contents: read`, no secrets, pinned action SHAs. It cannot be started by a push or a pull
   request. The repository's own gates that run on pull requests are not touched by this branch.
5. **First manual run** (owner's word, from the PR's head commit): `gh workflow run oci-blackbox.yml --ref feat/oci-blackbox-mock -f label=first`. Read `report.md` of the
   artifact against the local evidence of the same HEAD: the PASS/FAIL/SKIP/INCOMPLETE table must be the same; a difference is a finding (runner, Docker, clock).
6. **Merge** only after the owner's explicit word, HEAD-bound (`--match-head-commit`), after the first manual run has been read.
7. **After the merge**: the evidence archive of the accepted local run is kept outside git (71 MB; its `SHA256SUMS` hash is recorded in `blackbox/results/`); a
   new baseline candidate records the merge commit, the pins (`env/pins.env`), the WASM sha256 and the report hash.
