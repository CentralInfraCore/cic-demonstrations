# Digests

Three classes of file, kept apart.

## 1. The frozen artifact (do not change; verify bytes)
`baselines/01-2026-11-30/downloads/CIC-Baseline-01.tar.gz` — sha256 `a45e918d3c635fe986d0a6d1e7ec01799f88c4b3a88fe789915a55b44a2d4b74` (also in `CIC-Baseline-01.tar.gz.sha256`). It is published byte for byte as built. Inside it, `SHA256SUMS` covers the original baseline files under their original names, and `SHA256SUMS.additions` covers the two files added after the baseline's own checksums were made (`BASELINE-01.en.md`, `PUBLICATION-CHECK.md`).
An earlier local build of the tarball (`48cd8489…`, before the English translation was added) was superseded before anything was published and was never distributed.

## 2. The original documents of the baseline
In the tarball: `BASELINE-01.md` (the Hungarian original), `REPORT.md`, `poc_reproduce.sh`, `poc-baseline.env`, the three step logs. In this repository's tree they appear unchanged, with one rename: the Hungarian original `BASELINE-01.md` is `BASELINE-01.hu.md` here, and the logs are under `logs/`.

## 3. Translations and publication aids (separate digests)
`baselines/01-2026-11-30/BASELINE-01.md` here is the **English translation** (the same bytes as `BASELINE-01.en.md` in the tarball). It is not the original and is covered by the tree digest list below, not by the original `SHA256SUMS`.

## Tree digest list
`SHA256SUMS` (repository root) lists **every tracked file of this repository except `SHA256SUMS` itself** (a checksum list does not cover itself), as the files are laid out here: 17 of the 18 tracked files. A clone can be checked with `sha256sum -c SHA256SUMS`; any file added to the repository later is **not** covered until the list is regenerated. It does not replace the digests in section 1.
