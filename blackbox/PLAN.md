# Plan of the black-box provider test environment

Owner approval of the plan: basically approved, with the clarifications in section 2 (recorded here as given). Scope of the first
implementation stage, and what stays on hold, in sections 3 and 4.

## 1. Pins of the survey (2027-01-02, fresh shallow clones)
| Repository | Branch | Commit |
|---|---|---|
| `cic-module-oracle-cloud` | main | `b8b503a6df575ddc09accec81f12078d9841bc0d` |
| `CIC_Relay` | main | `500da2b4e6af07844ae45bd0c99ca3b0c1354326` |
| `cic-demonstrations` | main | `93e34ba2509604dee46b16d7857f1b5720bdfe06` (this branch starts here) |
| `cic-schema-registry` | main | `c24399d4a67847588b35514d1675e0eac697a2c2` (2027 chain re-issues of the general network schemas) |

Historical v0 regression inputs (`harness/baselines/f04.env`): module `5644888d`, Relay `78ed788a`, WASM `oracle-module-e135.wasm`
(`3b8bd8f9...`), engine `91c412d3`. They stay as the historical regression reference. OCI SDK `v65.121.0`, commit `c46dec5c`.

## 2. Clarifications of the owner, and how they are carried out
1. **Semantic source.** CIC Primitives, the general provider-independent registry schemas, versioned and pinned schema releases and the
   explicit provider correspondence are the source of the semantics; the OCI resource descriptions realise them. The OCI SDK only fixes
   and checks the technical API contract. *Carried out:* the catalog keeps the general schema (id, file, sha256), the OCI realization
   and the correspondence apart from the API contract; `bin/check_pins.py` and `bin/check_sdk_contract.py` check the two sides
   separately.
2. **Catalog per resource:** general schema id and digest; OCI correspondence; OCI API contract; provider behaviour rules; properties
   provable from an observation; properties not provable or not readable back. Reuse of the 2027 schema releases and the OCI
   correspondences is examined; no parallel general infrastructure schema system is created; the old OCI-specific schemas are a
   compatibility and regression reference only. *Carried out:* `catalog/resources.json`. Finding: the general network schemas
   (NetworkSpace, Subnet) and the Oracle realizations have 2027 releases and are reused; the general ComputeResource has no 2027
   release, only its Oracle realization has: declared in the catalog, not hidden, open item.
3. **Independence.** The mock implements REST behaviour and does not call the Oracle module's Go functions or use its observation;
   the expected semantic result of a test comes from the general schema and recorded test vectors; provider behaviour and the module's
   interpretation are compared separately; a shared wrong correspondence must not let the mock and the module confirm each other.
   *Carried out:* nothing of the module is imported or read; the module-side `correspondence/*.json` files are not used; the mock's
   output is checked against the SDK models, not against the module. The recorded test vectors of the scenarios come next stage.
4. **Authentication.** A keyId alone does not prove the caller. OpenSSL verifies the OCI request signature with throw-away keys;
   positive and negative controls for the operator and the Relay identity, a wrong signature and a modified request; no new PKI.
   *Carried out:* `mock/ociprov/auth.py`, `tests/test_auth.py` (9 tests).
5. **Scope approved:** `cic-demonstrations/blackbox/`; branch `feat/oci-blackbox-mock`; a new stateful mock; three v0 resources and the
   reads they need; an independent audit log; isolated operator and control surfaces; local development and tests; local commits. The
   WASM built from the current Oracle module source is the target of the new development tests, with exact source and artifact pins;
   the f04 inputs stay as a historical reference. Existing baselines and the old harness stay untouched.
6. **CI.** The workflow stays manual (`workflow_dispatch`) only. Push, PR, merge and a real GitHub Actions run are on hold until a
   separate decision. No real OCI operation, no IAM change.

## 3. Stage 1 (this stage): done
- The mock: state, identifiers, lifecycle, references, dependency protection, ETag, paging, audit, signature check, fault injection,
  operator and control surfaces, TLS.
- Checks: 58 unit and process tests (auth 9, catalog 9, determinism 2, faults 13, http 4, provider 21); 8 schema and correspondence
  pins; 103 SDK contract items. Each check was shown to be able to fail (see the mutation list below).
- The SDK check found six real differences in the first version of the catalog (three mandatory list filters, two create fields the SDK
  does not mandate, a private-IP state field); all were fixed by the SDK's contract, none by weakening the check.

## 3b. Stage 2: done in local commits (no push)
The WASM is built from the pinned Oracle-module source (`b8b503a`, TinyGo image by digest); the Relay admitted it. BB-01 (observation of VCN, Subnet,
Instance, per-object comparison, the three separate measurements, the Relay's provider writes from the provider's own audit), BB-02/03/04
(drift, authorized and unauthorized update), BB-05/06 (dependency protection judged separately at the Relay and at the provider; external
delete, binding end, re-creation), BB-07 (baseline 09 D1-D6 orchestration on VCN and Subnet with chained signatures), BB-08 (read faults, listing
faults, five write faults each in its own environment), BB-09 (the existing offline verifiers over the kept evidence, with no stack running).
Findings BB-F1..BB-F10 are in `FINDINGS.md`. The Instance is not run through D1-D6 (BB-F3); general ComputeResource claims are not graded as proven.

## 3c. Stage 3: stabilisation (local commits, no push)
BB-F1/F2/F3 are handled in the harness (provider-generated identifiers, the signers' window of the synthetic certificates, an API-conformant launch
profile); BB-F8 is traced to its layer, BB-F4 to its two rules, BB-F5 has both listing behaviours as separate cases, BB-F6 is assessed. BB-07 runs the
complete D1-D6 on VCN, Subnet and Instance under new identifiers. See `FINDINGS.md`, `RESOLUTION-FEASIBILITY.md`, `PUBLICATION-PLAN.md`.

## 4. Not in this stage
- BB-01 to BB-09 driven through the real Relay and the WASM guest; the recorded semantic test vectors.
- The WASM build from the current module source (the builder image of the module is a local TinyGo image; it has to be built and the
  artifact pinned by digest).
- The isolated container network with a separate control network, the digest pin of the Python image, the TLS identity of the
  provider in the Relay's trust setup.
- The workflow `oci-blackbox.yml` (manual only), the artifact set and `SHA256SUMS`, the second independent run.
- Adapting the D1-D6 orchestration copy so that it discovers the provider-generated identifiers (the older scripts assume fixed ones).

## 5. Open items
- A general ComputeResource 2027 release does not exist; the Instance's general schema reference is empty in the catalog.
- Behaviour with no real measurement is an assumption, listed in the catalog (`assumptions`): the create status (200), the number of
  reads before a transition settles, the conflict code and text, the capacity error, the image catalogue, and TERMINATED visibility of
  a VCN and a subnet.
- The root `SHA256SUMS` and `DIGESTS.md` of this repository do not cover the new directory; the list is regenerated at publication, not in this stage.
- Only `cidrBlock` creation of a subnet, a shape allow-list and image OCID form checking are supported (named limits).

## 6. Mutation list (the checks can fail)
A copy of the code with one deliberate error must fail the suite. Done for: signature not verified; body digest not checked; a claimed
keyId trusted without the signature; dependents not checked; identifier independent of the counter; the audit never marking an applied
write; the ETag ignored; a corrupted pin digest; a corrupted path in the catalog. Every one was caught.
