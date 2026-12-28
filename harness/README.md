# Reproduction harness for the synthetic v0 baselines

This directory is the runner that reproduces a synthetic v0 baseline from a clean directory. One command per baseline:

```
git clone https://github.com/CentralInfraCore/cic-demonstrations.git
cd cic-demonstrations/harness
./reproduce.sh <baseline> [<work-dir>]        # pinned4 | relation4 | relation5 | f04
```

Each baseline's own document (`baselines/<NN>-…/BASELINE-<NN>.md`) says which one to run, the pins, and what the result must be.

## What you need
`git`, `docker` (a daemon the current user can use), `python3`, `openssl`, `sha256sum`, network access to `github.com`, and to the registries of the images
(`golang`, `hashicorp/vault`, `python`). A Linux host; `XDG_RUNTIME_DIR` must exist (the run keeps its secrets there, in a 0700 directory, removed at the end).
No key, no token, no credential and no access to the developers' infrastructure is needed. The Vault is a throw-away in-memory dev instance on an isolated Docker network;
its keys are made for the run and are not a CIC trust anchor. The provider is a synthetic simulator.

## What `reproduce.sh` does (in this order)
Before setup, the runner checks that every required reference log is present and readable. A missing or unreadable reference gives `REPRODUCTION: INCOMPLETE` and a nonzero exit status. Losing a reference during the run also prevents a PASS.

1. Clones the pinned `CIC_Relay`, `cic-module-oracle-cloud`, `cic-schema-registry` and `cic-primitive-engine` commits (the commits are listed in `baselines/<name>.env`), each checked out and clean.
2. Rebuilds the evaluator `cic-primitive-eval` from the pinned engine commit in the digest-pinned Go image (`-trimpath`, `CGO_ENABLED=0`) and **refuses to go on unless its sha256 is the pinned one**.
3. Checks the sha256 of the executed WASM module artefact in `artifacts/` against the pin.
4. Pulls the pinned images and warms the Go module cache (the only step that needs the network besides the clones); every later Go step runs with no network.
5. Writes the pins file, starts the isolated network and the throw-away Vault, and writes this run's own release (PKI, module install, trust inputs, keys) with the Relay's own test-based release writer. It reports whether the relay binary it built has the recorded sha256.
6. Runs the recorded measurements in the recorded order, each with a 1300 s limit, and writes every log to `<work-dir>/out/`.
7. Compares every log with the recorded one in `expected/<baseline>/` (`compare.py`) and prints `REPRODUCTION: PASS` only if every step exited 0 **and** every comparison is EQUAL.

## What "equal" means here
Every run makes its own keys, so long hashes, chain identifiers, timestamps and paths differ between runs and are masked. **Numbers are not masked**: every count, every PASS tally
("PASS 17 of 17"), every HTTP code and every exit line is compared. Each normalised line must appear the same number of times.
For `07-lifecycle.log` and `08-adoption-lifecycle.log`, the recorded filename selects an additional order check. Other logs remain order-independent because offline package lists are hash-sorted.
The masking was checked on the recorded logs themselves: the `relation5` and `f04` logs (different Relay commits) compare EQUAL step for step.

Run `python3 -I test_reproduction.py` from this directory to test the preflight and comparison rules offline with Bash and Python, without Docker.

## What is not reproducible, and why
- **The WASM module.** The executed artefact is a local TinyGo build of the pinned Oracle module commit. TinyGo output is not byte-reproducible; its raw sha256 changes from build to build, while the
  executed (canonical) form is the same. The recorded artefacts are therefore shipped in `artifacts/` with their sha256, and they are **not** the module's committed, signed `module.wasm`
  (that file predates the v0 operations and was not replaced). The builder image used for the recorded builds was a local image that is not published, so the rebuild is not part of `reproduce.sh`.
- **Hashes of a run.** Keys are per run (see above).
- **Docker image content.** The Go image and the Vault image are pinned by digest/tag; `python:3.11` (the provider simulator) is a tag, not a digest.
- **Nothing here is evidence about a real cloud.** The provider is a simulator; see each baseline's limits.

## Files
| Path | What it is |
|---|---|
| `reproduce.sh`, `compare.py` | the runner and the log comparison |
| `baselines/<name>.env` | the pins of one baseline |
| `env/`, `measure/`, `provider-sim/`, `scenario/` | the demonstration's own scripts, simulator and scenario files, as they were run (only machine-specific paths were made configurable: the Go cache, and a temp directory) |
| `artifacts/` | the executed WASM artefacts with `SHA256SUMS` |
| `expected/<baseline>/` | the recorded measurement logs of the developers' own run |
