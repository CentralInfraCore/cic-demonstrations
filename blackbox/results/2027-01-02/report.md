# OCI black-box run

WASM sha256 `sha256:b49fc1b7cb14fd3497500f2f2c4fbbbb2a8abdd4f47790290a3a62511b9390e5`, mock 0.1.0, catalog `0a558b928d358cc247008475a65e167ddcf40446364ef7c494c48f00827176d0`, duration 720s, runner git `37cd176a40256662093ee9a3aac71a255013bad1`

PASS 15 | FAIL 1 | SKIP 1 | INCOMPLETE 0

| id | status | checks | finding | title |
|---|---|---|---|---|
| T0 | PASS | - |  | mock tests, pin check, SDK contract check |
| BB-01a | PASS | 26/26 |  | observation of VCN, Subnet, Instance (integer numbers), run a |
| BB-01b | PASS | 26/26 |  | observation, independent second run |
| BB-01= | PASS | 1/1 |  | two independent runs give the same semantic result |
| BB-01f | FAIL | 21/26 | BB-F4 | observation with whole numbers written as 2.0 (sensitivity) |
| BB-02/03/04 | PASS | 42/42 |  | external drift, authorized execute, unauthorized execute |
| BB-05/06 | PASS | 25/25 |  | dependency protection; external delete, binding end, re-creation |
| BB-05s | PASS | 10/10 | BB-F5 | terminated Subnet kept listed by the provider (sensitivity) |
| BB-07 | PASS | 10/10 |  | history reconstruction D1-D6 on VCN and Subnet (baseline 09 orchestration) |
| BB-07i | SKIP | - | BB-F3 | history reconstruction with the Instance - the demonstration driver's synthetic create-instance body is rejected by an API-conformant provider (finding BB-F3) |
| BB-08/read | PASS | 27/27 |  | provider faults: reads and listing |
| BB-08/w1 | PASS | 8/8 |  | provider faults: write fault w1 |
| BB-08/w2 | PASS | 8/8 |  | provider faults: write fault w2 |
| BB-08/w3 | PASS | 8/8 |  | provider faults: write fault w3 |
| BB-08/w4 | PASS | 8/8 |  | provider faults: write fault w4 |
| BB-08/w5 | PASS | 8/8 |  | provider faults: write fault w5 |
| BB-09 | PASS | 59/59 |  | offline verification of the kept evidence with the existing verifiers |

- BB-01f FAIL: BB-01 instance effective configuration members equal the mock's actual members | expected {} | seen null
- BB-01f FAIL: BB-01 instance verdict | expected "INCOMPLETE" | seen null
- BB-01f FAIL: BB-01 instance existing verifier: evidence VERIFIED and acceptance ACCEPTED | expected "VERIFIED / ACCEPTED" | seen "ain 7fb095a46a83 | verdict: [] | evidence: VERIFIED | acceptance: NOT_ACCEPTED | full_acceptance: NOT_ACCEPTED"
- BB-01f FAIL: BB-01 measurement: the instance's subnet is derived from the VNIC attachment over a single page | expected "equals, single page, instance read has no subnetId" | seen {"cic_effective_config_subnetId": "absent", "equals_subnet_of_mock": false, "instance_read_carries_subnetId": false, "relay_list_reads": ["/20160918/vnicAttachments?compartmentId=ocid1.compartment.oc1..demoscope0001&instanceId=ocid1.instanc
- BB-01f FAIL: BB-01 measurement: the boot volume (id, size) derives from the attached boot volume attachment | expected true | seen "absent"
