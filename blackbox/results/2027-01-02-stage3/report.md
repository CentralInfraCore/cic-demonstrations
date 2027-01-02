# OCI black-box run

WASM sha256 `sha256:3db995d2241355041df949e82b9338a5fd0aa9faef5a4f16935eafa70fc0a48d`, mock 0.1.0, catalog `c245261e23b739d09e9991758af8dd82112062db906d4104096b4f21a607e5d1`, duration 696s, runner git `1ddd7e13598e1816326af8810205facf3c9f5eda`

PASS 19 | FAIL 0 | SKIP 0 | INCOMPLETE 0

| id | status | checks | finding | title |
|---|---|---|---|---|
| T0 | PASS | - |  | mock tests, pin check, SDK contract check |
| BB-01a | PASS | 27/27 |  | observation of VCN, Subnet, Instance (integer numbers), run a |
| BB-01b | PASS | 27/27 |  | observation, independent second run |
| BB-01= | PASS | 1/1 |  | two independent runs give the same semantic result |
| BB-01x/flex | PASS | 7/7 | BB-F4 | numbers in the provider's answer, Flex launch profile: host projection and composed step input, 2 and 2.0 (expected refusals are negative controls) |
| BB-01x/micro | PASS | 5/5 | BB-F4 | an integer in a projected member (sourceDetails.bootVolumeSizeInGBs): read without and with it |
| BB-02/03/04 | PASS | 42/42 |  | external drift, authorized execute, unauthorized execute |
| BB-05/06 | PASS | 25/25 |  | dependency protection; external delete, binding end, re-creation |
| BB-05s | PASS | 10/10 | BB-F5 | a terminated Subnet the provider keeps listed: the Relay refuses the VCN delete (the other listing behaviour; the default is BB-05) |
| BB-07 | PASS | 12/12 |  | history reconstruction D1-D6 on VCN, Subnet and Instance (baseline 09 orchestration, provider-generated identifiers, chained signatures) |
| BB-07b | PASS | 12/12 |  | history reconstruction D1-D6 on VCN and Subnet only |
| BB-07u | PASS | 4/4 |  | negative control: the launch of the instance on a subnet that is still PROVISIONING is refused by the provider |
| BB-08/read | PASS | 27/27 |  | provider faults: reads and listing |
| BB-08/w1 | PASS | 8/8 |  | provider faults: write fault w1 |
| BB-08/w2 | PASS | 8/8 |  | provider faults: write fault w2 |
| BB-08/w3 | PASS | 8/8 |  | provider faults: write fault w3 |
| BB-08/w4 | PASS | 8/8 |  | provider faults: write fault w4 |
| BB-08/w5 | PASS | 8/8 |  | provider faults: write fault w5 |
| BB-09 | PASS | 75/75 |  | offline verification of the kept evidence with the existing verifiers |

