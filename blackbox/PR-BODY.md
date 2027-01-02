## What this adds

`blackbox/`: a stateful, API-conformant mock of the OCI core services (VCN, Subnet, Instance), a harness that runs the existing CIC v0 flow against it, and a
manual-only workflow. No production component, no `harness/` file and no baseline is changed.

## Proven (synthetic, measured in the archived local run: 19 PASS, 0 FAIL, 0 SKIP, 0 INCOMPLETE)
Run on clean pinned sources, feature commit `1ddd7e1`, clean tree, SHA256SUMS verified, no secret pattern; summary in `blackbox/results/2027-01-02-stage3/`.
- Observation, drift, authorized and unauthorized execution, dependency protection, external delete, binding end and re-creation against the mock.
- Full D1-D6 of VCN, Subnet and Instance with chained signatures, under provider-generated identifiers; `full_acceptance: ACCEPTED`; independent audit by the provider's own log; offline verification of the evidence (75 checks); two independent runs semantically equal.
- Provider faults (reads, listing, five write faults) graded, expected refusals graded as passing negative controls.

## Not proven (open, concerns real OCI)
- Every mock behaviour is built from the SDK contract, not measured at a real provider; the catalog marks per rule whether it is documented, measured or assumed.
- The wire form of whole numbers in a real answer, whether a real read repeats the boot volume size, listing of terminated VCN/Subnet, timing of a launch after a subnet create.
- Resolution of an uncertain write (assessed only: `RESOLUTION-FEASIBILITY.md`).
- Acceptance under a real trust anchor: the runs use the synthetic PKI of the Relay's vector writers.

## Harness limit
The adoption identifiers are predicted from the mock's seed, not discovered; this is not a discovery capability (see `FINDINGS.md`).

## Production findings (not fixed here, assigned in `FINDINGS.md`)
BB-F2 (CIC_Relay `scripts/demo_kind_vectors.py:192`), BB-F4 (CIC_Relay numeric rules), BB-F8 (CIC_Relay demonstration subnet contract), BB-F13 (cic-module-oracle-cloud build reproducibility).

## Untouched
`git diff origin/main...HEAD -- harness baselines` is empty. The only file outside `blackbox/` is `.github/workflows/oci-blackbox.yml`: `workflow_dispatch` only, `permissions: contents: read`, no secrets, pinned action SHAs. Not run.

## Not in this PR
Mock resource set is not extended. Merge and the first manual workflow run are separate decisions.
