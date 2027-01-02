<!-- SPDX-License-Identifier: CC-BY-NC-SA-4.0 -->
# Findings of the OCI black-box run

Two kinds of change are kept apart, in the text and in the commits:

- **Harness and mock changes** (this directory, and wrappers of `harness/` scripts that are called, never edited): fixed or worked around here.
- **Production components** (CIC_Relay, cic-module-oracle-cloud, cic-schema-registry): never edited by this work. A defect or a design limit found there is a
  finding for its own repository, with the file and line it rests on.

Classes: **mock defect**, **harness limit**, **Relay finding**, **Oracle-module finding**, **schema or correspondence gap**, **documented provider
uncertainty**. "Measured" means a check of the archived run shows it; "assumed" means the mock or the catalog takes it as a fact nobody has measured.
The findings of the first run stay in `results/2027-01-02/FINDINGS-run2.md` with its archive summary; they are referred to below as run2.

## Status of the findings of the first run

| id | what | class | now |
|---|---|---|---|
| BB-F1 | The demonstration release pinned fixed provider identifiers and names. | harness limit | **fixed in the harness.** `bin/predict_ids.py` learns the identifiers the provider generates for the run's seed (same seed and creation order give the same identifiers); `env/release.sh` binds them with the release builder's own mechanism (`CIC_DEMO_ADOPT_INSTANCE_ID`, `CIC_DEMO_ADOPT_SUBNET_ID`, and the `resource_id` of the three target files, the one field the real runs change); the scenarios assert that the mock handed out exactly those identifiers. BB-07 checks that no fixed identifier remains and that the objects re-created in D6 have new ones. |
| BB-F2 | From 2027-01-01 every demonstration chain had `full_acceptance: NOT_ACCEPTED` (`SIGNER_NOT_AUTHORIZED`). | **Relay finding** (test infrastructure) | **worked around in the harness, not fixed in the Relay.** Root cause: `scripts/demo_kind_vectors.py:192` writes `acceptance.r.policy()` with the default window of `make_release_vectors.entry()` (ends 2027-01-01) while `make_acceptance_vectors.build()` passes `WINDOW_END` (2046-01-01, the validity of the synthetic certificates); #351 changed only the second. `env/demo_kind_vectors_window.py` gives that default the value of `WINDOW_END` for one run, after asserting that the default is still the known one and `WINDOW_END` is 2046-01-01. Nothing is loosened: the verifier still judges window, certificate validity, roles and keys. Negative control (BB-09): the same archived chain with the window ended on 2027-01-01 is refused today as `SIGNER_NOT_AUTHORIZED`. Proposed Relay fix: line 192 uses the same window as `build()`. |
| BB-F3 | The demonstration driver's create-instance body was not API-conformant. | harness limit | **fixed in the harness.** `profiles/instance-launch-bb.json` is a launch profile in the form of the release builder's own `CIC_REAL_INSTANCE_PARAMS` (fixed shape `VM.Standard.E2.1.Micro` as in the real baseline 09 launches, AD, image and boot volume size, VNIC details); `env/release.sh` builds the release and `env/drive.sh` drives it with that profile. The mock's request validation is unchanged: the Relay's create reaches it with `sourceDetails` and `createVnicDetails` and is answered 200. |
| BB-F4 | `COMPOSE_NUMERIC_PROFILE` on `16.0`. | two Relay rules, none in the Oracle module | **investigated, not decided**; see below. |
| BB-F5 | A terminated Subnet the provider keeps listed blocks the VCN delete. | documented provider uncertainty; Relay sensitivity | **both behaviours are separate test cases**: BB-05 (default: terminated VCN and Subnet unlisted; the parent delete goes after the children are closed) and BB-05s (listed: the Relay refuses with `DEPENDENTS_PRESENT`, HTTP 422; an expected refusal, graded as the negative control passing). |
| BB-F6 | Uncertain write: no resolve step. | bridge | **assessed in `RESOLUTION-FEASIBILITY.md`**; nothing built. |
| BB-F7 | No 2027 general ComputeResource release. | schema gap | unchanged: the instance's semantic claims are not graded as proven. |
| BB-F8 | `prohibitPublicIpOnVnic` absent from the CIC observed state. | **Relay finding** (demonstration fixture) | **layer found**; see below. |
| BB-F9 | A 412 is `COMPLETED` with `succeeded: false`. | naming | unchanged; the checks grade `succeeded`. |
| BB-F10 | A refusal leaves directories in the package directory. | documented behaviour | unchanged. |

## Harness limit: the adoption identifiers are predicted, not discovered

The identifiers the release binds are **computed in advance** from the run's seed: the mock derives every identifier from `sha256(seed | type | counter)`, so an
in-process throw-away copy of the mock that replays the same creation order gives the same identifiers. This is a property of the mock, not a discovery
capability: nothing in the harness, the Relay or the module finds unknown objects at a provider. It would not work against a real provider (whose
identifiers cannot be predicted), where the operator names the object to adopt, as the real baseline 09 runs did. The scenarios assert the mock handed out
exactly the predicted identifiers, so a change of the creation order fails loudly instead of binding a wrong object.

## Where each production finding belongs (none is fixed in this PR)

| finding | repository | place | proposed direction (not started) |
|---|---|---|---|
| BB-F2 signer window of the demonstration chains | CIC_Relay | `scripts/demo_kind_vectors.py:192` | pass the same window as `make_acceptance_vectors.build()` (`WINDOW_END`) |
| BB-F4 numbers in projected members; `2.0` in composed input | CIC_Relay (decoder and numeric profile); module only as a design option | `cmd/relay/controlled_write_observed.go:152`, `pkg/realizationrel/values.go`, `pkg/stepinput/stepinput.go` | decide the rule for whole-valued numbers; measure real OCI's wire form first |
| BB-F8 `prohibitPublicIpOnVnic` not in the observed state | CIC_Relay (demonstration subnet contract); cic-schema-registry only if the contract is to be signed there | `cmd/relay/e2e_subnet_contract_test.go:24-31` | add the member to the contract, or record the limit |
| BB-F13 module build not byte-reproducible | cic-module-oracle-cloud | the build of `module/` (embedded schema file order) | sort the embedded files, or record the digest per build |

## New in this run

**BB-F11 (harness, provider timing).** A created Subnet is `PROVISIONING` for two reads in the mock (`settle_reads`, an assumption); the Relay's next step
reads it less often, so the launch of the instance on it was refused by the provider (409 `IncorrectState`). The harness gives the subnet and the VCN an
immediate settle before D6 (`mockctl settle`, a recorded provider-timing parameter). The mock's own rule is kept as the negative control BB-07u: the launch
on a subnet still `PROVISIONING` is refused by the provider, the Relay answers `CREATE_NOT_BINDABLE` (HTTP 422) and binds nothing. How real OCI treats a launch
right after a subnet create is not measured.

**BB-F12 (mock defects, fixed).** (1) An instance read repeated `sourceDetails.bootVolumeSizeInGBs` although the catalog says the size is derivable only from
the boot volume reads; the read view omits it by default (`/ctl/source-size-in-read` turns it on; whether a real read repeats it is not measured).
(2) The wire form of whole shape numbers was fixed at creation; it is now chosen when an answer is written (`/ctl/number-style`), so one run reads the same
object in both forms. (3) The audit said only that a call was refused; it keeps the provider's own error code and message now. (4) `VM.Standard.E2.1.Micro` was
added to the shape allow-list (basis: the real baseline 09 launches; a fixed shape carries no `shapeConfig` in the mock, real OCI may differ: not measured).

**BB-F13 (Oracle-module finding, reproducibility).** Two clean builds of the module from the same pinned source (`b8b503a`, the same TinyGo image by digest,
`tinygo build -target wasip1 -scheduler=none`) give WASM files of the same size that differ in 1155 bytes: the file names of the embedded schemas
(`schemas/core/instance.json`, `subnet.json`) appear in a different order. The first run's module hash was `b49fc1b7…`, the clean run's is `3db995d2…`. It does not
change behaviour (every run admits the module by the digest of the build it made, and the archive records that digest), but the module is not byte-reproducible,
so a digest cannot be compared between two builds. For the module's repository; not edited here.

### BB-F8: where `prohibitPublicIpOnVnic` is lost (measured, BB-01 `subnet_prohibitPublicIpOnVnic_layers`)

| layer | present | component |
|---|---|---|
| 1 provider state and answer (SDK `Subnet.ProhibitPublicIpOnVnic`) | yes | provider |
| 2 raw bytes the Relay kept of the answer | yes | Relay (evidence) |
| 3 effective configuration (`module/correspondence/subnet.json` projection) | yes | Oracle module |
| **4 member contract of the subnet kind in the release** | **no** (members: compartmentId, vcnId, displayName, cidrBlock, freeformTags) | **Relay demonstration kind contract, `cmd/relay/e2e_subnet_contract_test.go:24-31`, `measured: synthetic`** |
| 5 CIC observed state (host projection of the members) | no | follows from 4 |
| 6 general schema view (registry correspondence: `public_access = not prohibitPublicIpOnVnic`) | yes, computed by the harness on the provider state | registry correspondence |

The information is lost where the host projects the observed state: the demonstration's synthetic subnet contract has no member for it, so the general
schema's `public_access` cannot be observed through the member-contract route. The provider, the kept evidence and the module are not the cause. It is a gap of
the synthetic contract against the general schema, for the Relay's repository (or for a future signed subnet contract).

### BB-F4: the numeric rules (measured in BB-01x; the expectations were written in the scenario before the run, from reading the code)

| path | whole number written `2` | written `2.0` | rule and origin |
|---|---|---|---|
| host observation (`observed:`), a number in a projected member | refused `PROJECTION_FAILED NUMBER_NOT_SUPPORTED` | refused, the same | `cmd/relay/controlled_write_observed.go:152` decodes the provider body with `json.Unmarshal` into `map[string]any`, so every number is a `float64`; `pkg/realizationrel/values.go:121` refuses every float. **No number can be a projected member, in any spelling**, although the numeric profile allows integers. Measured also with `sourceDetails.bootVolumeSizeInGBs` (an `int64` in the SDK). Relay finding (decoder without `UseNumber`). |
| module observation workflow (`set`) | accepted | refused `COMPOSE_NUMERIC_PROFILE` ("the output of step 1") | `pkg/stepinput/stepinput.go:348,380`: the composed step input takes a number only as an integer in its one writing within ±(2^53−1) (`cic-poc-numeric/1`, documented in `docs/hu/concept/osszetett_lepesbemenet.md`). The module's output carries the provider's number token unchanged and the Relay refuses it. It is the Relay's design; whether the module should write whole numbers canonically is an open design question, **not shown to be an Oracle-module defect**. |

Pinned SDK types (v65.121.0): `ocpus` and `memoryInGBs` are `*float32`, `bootVolumeSizeInGBs` is `*int64`. **The wire form real OCI uses for `ocpus` is not
measured**: no earlier real response is stored in the repositories (the real baselines keep digests; the real launches used a fixed shape without
`shapeConfig`, so the question never arose). If real OCI writes `1.0`, every flexible-shape observation through the module path would fail closed; one real
read of a flexible instance decides it.

## Not measured (stays open)

- Any behaviour of real OCI: the mock is built from the SDK contract; the catalog's `basis` field says per rule whether it is documented, measured or assumed.
- The wire form of whole numbers in a real answer (BB-F4); whether a real instance read repeats the boot volume size (BB-F12); whether real OCI lists
  terminated VCNs and Subnets (BB-F5); the timing of a launch after a subnet create (BB-F11).
- The resolution of an uncertain write through the Relay's own mechanism (BB-F6, assessed only).
- Full acceptance under a real trust anchor: the runs use the synthetic PKI of the Relay's vector writers, named as such.
