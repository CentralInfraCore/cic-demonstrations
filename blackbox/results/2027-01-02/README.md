# Run of 2027-01-02 (local, not CI)

The full evidence archive (71 MB, 10k files, SHA256SUMS over every archived file) is in `~/.cache/cic-blackbox/evidence/run2` on the machine that ran it
and was not pushed. Its SHA256SUMS file has sha256 `2433ffcf245797db13db3671055cd154f052147565b14802cb284eee4ae2b9d2`.
`report.md` is the result, `comparison-bb01.md` the per-object comparison of BB-01, `run.json` the pins, digests and runner. The findings are in
`../../FINDINGS.md`. BB-01f FAILS by design of the measurement: it is the sensitivity to whole numbers written as 2.0 (finding BB-F4).
