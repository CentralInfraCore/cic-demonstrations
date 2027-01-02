# CIC black-box test environment: a stateful OCI provider mock

This directory holds a stand-alone, stateful, OCI-REST-compatible provider mock and the checks around it. The mock replaces only the
external cloud provider. The components under test (CIC Relay, the Oracle WASM guest, the ABI and admission, hostsign, a throw-away
Vault, Decision and Approval, controlled write, observation, evidence and the offline verifier) are the real ones and are not
replaced here. Nothing in this directory calls a real cloud: there is no OCI credential, no production Vault token and no
runtime network access to an OCI endpoint.

Status of the first stage: the mock, its catalog, its audit log, its signature check, its fault injection and its control interface
are implemented and tested on their own. The scenarios that drive the real Relay through it (BB-01 to BB-09) and the
GitHub Actions workflow are not part of this stage. See `PLAN.md`.

`harness/` and `baselines/` of this repository are not touched. The older synthetic provider (`harness/provider-sim/stub.py`) stays as it
was run for baselines 04 to 09.

## Layout
| Path | What it is |
|---|---|
| `mock/ociprov/` | the mock: `provider.py` (state and behaviour), `catalog.py`, `auth.py` (OpenSSL signature check), `audit.py`, `faults.py`, `mock.py`, `server.py` |
| `mock/run.py` | launcher (`python3 -I mock/run.py ...`) |
| `catalog/resources.json` | the resource catalog: semantic references, API contract, behaviour rules with their basis |
| `tests/` | unit and process tests (`python3 -B tests/test_*.py`) |
| `bin/run_tests.py` | runs everything; reports PASS, FAIL, SKIP or INCOMPLETE |
| `bin/check_pins.py` | checks the catalog's schema and correspondence pins against a `cic-schema-registry` checkout |
| `bin/check_sdk_contract.py` | checks the catalog and the mock's output against the pinned OCI Go SDK source |

## What the mock is
- **Stateful.** Every operation starts from the provider's own state. Provider identifiers come from a seeded counter, so a delete and
  a re-create with the same request gives a new identifier, and the same seed gives the same identifiers on every run.
- **Three resources and their reads.** VCN, Subnet and Instance (create, read, list, update, delete) and, for observation and for
  dependency handling, VNIC attachment, private IP, boot volume, boot volume attachment and volume attachment (reads only).
- **Lifecycle, references, dependencies.** PROVISIONING to AVAILABLE or RUNNING after a number of reads, TERMINATING to TERMINATED;
  a subnet needs a live VCN; a VCN with a live subnet and a subnet with a private IP cannot be deleted (409); ETag with `If-Match`
  (412); list paging with `limit`, `page` and `opc-next-page`; a terminated instance stays listed (measured on a real account).
- **No wall-clock dependence.** Transitions are counted in reads, or completed at once by the control interface. Time in responses
  is a logical clock.
- **Authenticated.** Each request's OCI signature (draft-cavage, rsa-sha256) is verified with the `openssl` command against the
  public key registered for the keyId. The keyId is a claim, not an identity. A wrong key, a changed request or body, a stale date, an
  unsigned required header or an unknown key is refused with 401 and recorded.
- **Audited independently.** The provider writes its own hash-chained audit log: sequence, identity, operation, method and path,
  request and response digests, status, whether a write was attempted, whether state changed, the state change, the fault that fired.
  A rejected write and an applied change are counted separately per identity. The log is not derived from any CIC record.
- **Fault injection by script.** Rules on a principal, operation, method, path or resource type, firing on a fixed ordinal: an HTTP
  status (403, 404, 409, 412, 429 with `retry-after`, 500, a capacity failure), a dropped connection, a delay, a truncated answer,
  a missing field, a forced page size; before the request takes effect or after it (the caller then does not know the outcome).
- **Two surfaces.** The OCI API is used by the operator and by the Relay with different keys, for normal infrastructure operations.
  The control interface (reset, principals, faults, time, export, audit) is a separate listener on a separate address with a token; the
  Relay is given no route to it.

## What the mock is not
- It does not read the CIC ledger, the Relay's observation or any function of the Oracle module to decide its state.
- It is not the whole of OCI. Prepared, not implemented: volume, internet gateway, route table, security list, DHCP options, NAT and
  service gateway, load balancer.
- Limits of the first stage are named in the catalog (`mock_requires`, `mock_unsupported`, `assumptions`). Examples: a subnet is
  created by `cidrBlock` only; the image OCID is checked for form only; launch needs a shape; the shape list is a small allow-list.
- Every behaviour rule carries its basis: `measured` (a recorded real run), `documented` (OCI documentation) or `assumption`. An
  assumption is a simulation assumption, not a fact about OCI.

## Semantic model and technical contract are kept apart
The semantic model of a resource is the general CIC schema (a signed 2027 release of `cic-schema-registry`, by file and sha256), its
Oracle realization and the provider correspondence. The OCI SDK (`oci-go-sdk/v65` v65.121.0) fixes only the technical API contract:
operations, methods, paths, request and response fields, types, mandatory fields. An SDK field structure does not override the
general model. The catalog records both per resource, and the provider correspondences of the registry are documentation
conventions, not signed releases (the catalog says so).

The mock must not confirm a wrong correspondence by sharing it with the implementation under test: it reads nothing from
`cic-module-oracle-cloud/module/correspondence/*.json` (the module-side completion) and nothing from the module's Go code. Expected
results of a test come from the general schema and recorded test vectors, not from the module's own observation.

## Run
```
python3 -B bin/run_tests.py --registry <cic-schema-registry checkout> --sdk-core <oci-go-sdk/v65@v65.121.0/core> --out report.json
```
Needs `python3` (standard library only), the `openssl` command, and for the two pin checks a registry checkout at the catalog's commit
and the SDK module source (`go mod download github.com/oracle/oci-go-sdk/v65@v65.121.0`). Without the two directories the run is
INCOMPLETE, not PASS.

Start the mock by hand (plain HTTP, for development only; a TLS certificate and key give TLS):
```
python3 -I mock/run.py --catalog catalog/resources.json --state-dir <dir> --ctl-token-file <file> --api 127.0.0.1:0 --ctl 127.0.0.1:0
```
It prints one JSON line with the ports it bound.

## The whole black-box run (stage 2)
```
bash env/setup.sh <work-dir>                      # pinned sources and images, the engine, the WASM built from the pinned Oracle-module source, the SDK source
bash bin/run_all.sh <work-dir> <evidence-dir>     # mock tests, BB-01..BB-09 each in a fresh isolated environment, offline verification, report, SHA256SUMS
```
`env/up.sh` brings up the throw-away Vault, the Relay and the mock on isolated Docker networks (the control interface is on a network the Relay is
not on); `env/down.sh` stops only what the run started. Scenarios are in `scenarios/`, shared code in `lib/`, the offline verification (BB-09) in
`bin/verify_offline.py`, the report in `bin/report.py` (PASS, FAIL, SKIP and INCOMPLETE apart), the findings in `FINDINGS.md`. The manual-only
GitHub Actions workflow is `.github/workflows/oci-blackbox.yml` (`workflow_dispatch` only; it has not been run: push and dispatch are held).

## Harness versus production (stage 3)
The black-box run wraps, and never edits, the scripts of `harness/` (`release.sh`, `drive.sh`) that the baselines use: `env/release.sh` and `env/drive.sh`
are their derivatives with three differences (provider-generated identifiers bound by the release builder's own mechanism, an API-conformant launch
profile in `profiles/`, the signers' authorisation window of the synthetic certificates). Findings about the Relay, the Oracle module or the registry are
in `FINDINGS.md` with file and line; none of those repositories is edited. `RESOLUTION-FEASIBILITY.md` assesses the Relay's resolution mechanism;
`PUBLICATION-PLAN.md` is the plan for publishing this branch (not started).

## Licence
CC BY-NC-SA 4.0, as the rest of this repository (`LICENSING.md`).
