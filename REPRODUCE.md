# Reproducing Baseline 01

## Requirements
- `git`, `docker`, and network access to `github.com` (dependencies and the pinned container images are downloaded; the run is **not** offline).
- Nothing else: no key, no token, no credential, and no access to the developers' infrastructure. Nothing is signed with a real key; the test keys used are public constants in the test sources.
- A Linux host with a Docker daemon the current user can use. The developers' run was on Linux 7.0.0-43-generic.

## Run
```
git clone https://github.com/CentralInfraCore/CIC_Relay.git
cd CIC_Relay
git checkout 2db0cbb2898ee07163f16094340eef0f3cba355e      # the commit tagged baseline-01-2026-11-30
scripts/poc_reproduce.sh <an empty work directory>
```
The script fetches the module (`6f59c5efa02f589cba5fb94655a4ab7352105d52`) and the evaluator (`1501043eb15921de6fdf9c7d9a15d493e5fb1531`) at their pinned commits, refuses to run if a fetched commit differs from its pin, builds and tests inside the digest-pinned Go image `golang@sha256:957952ae74dc010608717144399a59a2c6e82ea03d63be1c7ff6577c5a135f93`, and writes `REPORT.md` into the work directory.

## Expected result
- The last line is `REPRODUCTION: PASS`.
- `REPORT.md` lists the three commits above and three steps, all `PASS`: `relay-vet-and-unit-tests`, `o1-cross-repo-producer-to-admission`, `engine-cross-repo-evaluator-boundary`.
- The evaluator binary sha256 in your `REPORT.md` should be `ca18c5e0d1573286ceefba3fd960f50769d838a9d97c3d059131db1ccb79e5ba`. If it differs, **report that**: it is exactly the kind of result this repository exists to surface (a different toolchain or platform can change a binary; the verdict tests are what must hold).

## What the run does not cover
- The registry (policy-change check) and Forms commits appear in the report, but the script runs **no step** on them.
- The complete Forms → Engine → Relay semantic pipeline is not part of this baseline.
- No real OCI access, no real signing or countersigning, no release, no production.

Please report any divergence (a failing step, a different digest, a step that needs something not listed here) as an issue in this repository.
