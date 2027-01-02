# Stage 3 run of 2027-01-02 (local, not CI)

Run on the clean work directory built from the pinned sources (`env/setup.sh`), on the feature commit named in `run.json` (`runner.git_head`
`1ddd7e1`, `git_dirty: false`). Result: **PASS 19, FAIL 0, SKIP 0, INCOMPLETE 0** (`report.md`), duration 696 s.
The full archive (10819 files, SHA256SUMS over every file, sha256 of SHA256SUMS `b8b7342c58623baa8afdf1081cee3d1546945d4190cf77c6a38e4443ed435f38`) stays in `~/.cache/cic-blackbox/evidence/run4`
on the machine that ran it; it was not pushed. The HEAD of the branch is this commit, which follows the run and changes documents only.
`comparison-bb01.md` is the per-object comparison of BB-01. The first run (`../2027-01-02`) and its findings are kept. A first attempt of this stage
(`run3`, same HEAD minus one fix) ended with BB-05/06 INCOMPLETE (a syntax slip in a scenario) and was refused at archiving because a throw-away chain key
stayed on the failure path of BB-07u; both were fixed and the run repeated; run3 is kept outside git, not graded.

## Repeat on the gate fix (run5)
After the review of the pull request the gate was fixed (commit `1989c34`: exit status of the report, secret scan blocks the checksums, strict grading, workflow input through the
environment). The run was repeated on that commit: **PASS 19, FAIL 0, SKIP 0, INCOMPLETE 0**, `git_dirty: false`, report group exit status 0, SHA256SUMS ok.
`report.md`, `run.json` and `comparison-bb01.md` here are those of run5 (the files of run4 are superseded; the results did not differ). Archive:
`~/.cache/cic-blackbox/evidence/run5` on the machine that ran it, sha256 of SHA256SUMS `a670381f2e35f4dd664936f3ccd980e5f68c27eca1f20c845bc34fa950bbbab8`.
