# BB-01 per-object comparison (run a)

Six views of each object: the mock's actual state, the raw provider response the Relay kept, the CIC observed state, the effective configuration, the semantic projection by the registry's general schema correspondence, and the existing verifier's result.

## instance `ocid1.instance.oc1.eu-frankfurt-1.8f6bea29a0c296238fa03c163e5c050728d72ba455b5f94da2498518027c`

- adoption: [200, "ADOPTED"]
- mock actual lifecycle: RUNNING; raw response kept by the Relay equals the mock's actual state: **True**; provider audit digest of the answer equals the kept bytes: **True** (`sha256:9141bdd17bb792a8156603a3789e419b43069dd55dd34c8bfa9bc26e84687c98`)
- CIC observed state: `{"availability_domain": "AD-1", "compartment": "ocid1.compartment.oc1..demoscope0001", "name": "prod-instance", "shape": "VM.Standard.E2.1.Micro", "source_details": {"imageId": "ocid1.image.oc1.eu-frankfurt-1.demoimage00000001", "sourceType": "image"}, "tags.env": "prod"}`
- recorded vector (expected observed state): `{"availability_domain": "AD-1", "compartment": "ocid1.compartment.oc1..demoscope0001", "name": "prod-instance", "shape": "VM.Standard.E2.1.Micro", "source_details": {"imageId": "ocid1.image.oc1.eu-frankfurt-1.demoimage00000001", "sourceType": "image"}, "tags.env": "prod"}` -> equal: **True**
- effective configuration differs from the mock's actual members: `{}`; members only in the effective configuration: `["bootVolume", "subnetId"]`; actual members not in it: `["id", "launchMode", "lifecycleState", "region", "timeCreated"]`
- semantic projection (registry correspondence): config `{"availability_zone": "AD-1", "tags": [{"key": "env", "value": "prod"}]}`, state `{"power_state": "running", "provider_id": "ocid1.instance.oc1.eu-frankfurt-1.8f6bea29a0c296238fa03c163e5c050728d72ba455b5f94da2498518027c"}`, coverage `{"/availability_zone": "observed", "/os_image": "unobserved", "/tags/{key=env}/value": "observed"}`
- verdict object: **INCOMPLETE**; existing verifier: `chain 92723f934a72 | verdict: [] | evidence: VERIFIED | acceptance: ACCEPTED | full_acceptance: ACCEPTED`

## subnet `ocid1.subnet.oc1.eu-frankfurt-1.5cea8f5eae6804c5a71b5960f4e7e0cf2922721374cddc7e875e387443a0`

- adoption: [200, "ADOPTED"]
- mock actual lifecycle: AVAILABLE; raw response kept by the Relay equals the mock's actual state: **True**; provider audit digest of the answer equals the kept bytes: **True** (`sha256:312552ee2a31be00562c8b68f0fe3100f72f05dc8bed8bca0410d03fdc5c6ed7`)
- CIC observed state: `{"cidr": "10.0.1.0/24", "compartment": "ocid1.compartment.oc1..demoscope0001", "name": "prod-subnet", "tags.env": "prod", "vcn": "ocid1.vcn.oc1.eu-frankfurt-1.bd454f4b5da611462f73225516f0c293203958dbed2cbd2fa236f2561c69"}`
- recorded vector (expected observed state): `{"cidr": "10.0.1.0/24", "compartment": "ocid1.compartment.oc1..demoscope0001", "name": "prod-subnet", "tags.env": "prod", "vcn": "ocid1.vcn.oc1.eu-frankfurt-1.bd454f4b5da611462f73225516f0c293203958dbed2cbd2fa236f2561c69"}` -> equal: **True**
- effective configuration differs from the mock's actual members: `{}`; members only in the effective configuration: `[]`; actual members not in it: `["id", "lifecycleState", "timeCreated", "virtualRouterIp", "virtualRouterMac"]`
- semantic projection (registry correspondence): config `{"cidr_block": "10.0.1.0/24", "public_access": false, "tags": [{"key": "env", "value": "prod"}]}`, state `{"lifecycle_state": "available"}`, coverage `{"/availability_zone": "unobserved", "/cidr_block": "observed", "/dns_label": "unobserved", "/public_access": "observed", "/tags/{key=env}/value": "observed"}`
- verdict object: **CONFORMANT**; existing verifier: `chain d6f32ffa1ae5 | verdict: ['CONFORMANT'] | evidence: VERIFIED | acceptance: ACCEPTED | full_acceptance: ACCEPTED`

## vcn `ocid1.vcn.oc1.eu-frankfurt-1.bd454f4b5da611462f73225516f0c293203958dbed2cbd2fa236f2561c69`

- adoption: [200, "ADOPTED"]
- mock actual lifecycle: AVAILABLE; raw response kept by the Relay equals the mock's actual state: **True**; provider audit digest of the answer equals the kept bytes: **True** (`sha256:530b9e073d0e51210fd215a875f33d655c9d07766bbfe953c3578d756e5ccda9`)
- CIC observed state: `{"cidr": ["10.0.0.0/16", "10.1.0.0/16"], "compartment": "ocid1.compartment.oc1..demoscope0001", "name": "prod-vcn", "tags.env": "prod", "tags.team": "net"}`
- recorded vector (expected observed state): `{"cidr": ["10.0.0.0/16", "10.1.0.0/16"], "compartment": "ocid1.compartment.oc1..demoscope0001", "name": "prod-vcn", "tags.env": "prod", "tags.team": "net"}` -> equal: **True**
- effective configuration differs from the mock's actual members: `{}`; members only in the effective configuration: `[]`; actual members not in it: `["defaultDhcpOptionsId", "defaultRouteTableId", "defaultSecurityListId", "id", "lifecycleState", "timeCreated", "vcnDomainName"]`
- semantic projection (registry correspondence): config `{"cidr_block": "10.0.0.0/16", "dns_label": "prod", "secondary_cidr_blocks": ["10.1.0.0/16"], "tags": [{"key": "env", "value": "prod"}, {"key": "team", "value": "net"}]}`, state `{"lifecycle_state": "available"}`, coverage `{"/cidr_block": "observed", "/dns_label": "observed", "/ipv6_enabled": "unobserved", "/secondary_cidr_blocks": "observed", "/tags/{key=env}/value": "observed", "/tags/{key=team}/value": "observed"}`
- verdict object: **CONFORMANT**; existing verifier: `chain 5e02e105180c | verdict: ['CONFORMANT'] | evidence: VERIFIED | acceptance: ACCEPTED | full_acceptance: ACCEPTED`

## Semantic grading

- instance: NOT PROVEN: no 2027 general ComputeResource release; cpu_cores, memory_mb, disk_gb, os_image and spot are composition or gap in the registry correspondence
- subnet: general Subnet@v0.1.0 (src2027): claims graded by the registry correspondence on the fields covered observed
- vcn: general NetworkSpace@v0.1.0 (src2027): claims graded by the registry correspondence on the fields covered observed

## Separate measurements

```
{
 "boot_volume_derivation": {
  "cic_effective_config_bootVolume": {
   "id": "ocid1.bootvolume.oc1.eu-frankfurt-1.e67c1aa9b87884a01f51a931e8b33b79d5e509d222fe4cbd699bd0dccc8e",
   "sizeInGBs": 50
  },
  "equals_mock": true,
  "instance_sourceDetails_bootVolumeSizeInGBs": null,
  "mock_boot_volume": {
   "id": "ocid1.bootvolume.oc1.eu-frankfurt-1.e67c1aa9b87884a01f51a931e8b33b79d5e509d222fe4cbd699bd0dccc8e",
   "lifecycleState": "AVAILABLE",
   "sizeInGBs": 50
  },
  "mock_boot_volume_attachment": {
   "bootVolumeId": "ocid1.bootvolume.oc1.eu-frankfurt-1.e67c1aa9b87884a01f51a931e8b33b79d5e509d222fe4cbd699bd0dccc8e",
   "id": "ocid1.instancebootvolumeattachment.oc1.eu-frankfurt-1.f5ff2814e99cd4ce63b23eed12876deb84c602c694272d0754fe9996675e",
   "lifecycleState": "ATTACHED"
  },
  "relay_reads": [
   "/20160918/bootVolumeAttachments?availabilityDomain=AD-1&compartmentId=ocid1.compartment.oc1..demoscope0001&instanceId=ocid1.instance.oc1.eu-frankfurt-1.8f6bea29a0c296238fa03c163e5c050728d72ba455b5f94da2498518027c",
   "/20160918/bootVolumes/ocid1.bootvolume.oc1.eu-frankfurt-1.e67c1aa9b87884a01f51a931e8b33b79d5e509d222fe4cbd699bd0dccc8e"
  ]
 },
 "instance_subnet_relation": {
  "cic_effective_config_subnetId": "ocid1.subnet.oc1.eu-frankfurt-1.5cea8f5eae6804c5a71b5960f4e7e0cf2922721374cddc7e875e387443a0",
  "equals_subnet_of_mock": true,
  "instance_read_carries_subnetId": false,
  "relay_list_reads": [
   "/20160918/vnicAttachments?compartmentId=ocid1.compartment.oc1..demoscope0001&instanceId=ocid1.instance.oc1.eu-frankfurt-1.8f6bea29a0c296238fa03c163e5c050728d72ba455b5f94da2498518027c",
   "/20160918/vnicAttachments?compartmentId=ocid1.compartment.oc1..demoscope0001&instanceId=ocid1.instance.oc1.eu-frankfurt-1.8f6bea29a0c296238fa03c163e5c050728d72ba455b5f94da2498518027c"
  ],
  "single_page_proof_opc_next_page_absent": true,
  "vnic_attachments_in_mock": [
   {
    "id": "ocid1.vnicattachment.oc1.eu-frankfurt-1.d96f106a129bdcdef72fabfeeb23aca7561565292c3b16fabc779d1432e1",
    "lifecycleState": "ATTACHED",
    "subnetId": "ocid1.subnet.oc1.eu-frankfurt-1.5cea8f5eae6804c5a71b5960f4e7e0cf2922721374cddc7e875e387443a0"
   }
  ]
 },
 "subnet_prohibitPublicIpOnVnic": {
  "cic_effective_config": true,
  "cic_observed": "absent (no such member in the observed state)",
  "mock_actual": true,
  "raw_response": true,
  "registry_coverage": "observed",
  "registry_projection_public_access": false
 },
 "subnet_prohibitPublicIpOnVnic_layers": {
  "first_layer_without_it": "4 member contract of the subnet kind in the release (the Relay's host observation projects only its members)",
  "layers": [
   {
    "component": "provider",
    "layer": "1 provider state and answer (OCI API, SDK Subnet.ProhibitPublicIpOnVnic)",
    "present": true
   },
   {
    "component": "Relay (evidence)",
    "layer": "2 raw bytes the Relay kept of the provider's answer",
    "present": true
   },
   {
    "component": "Oracle module",
    "layer": "3 effective configuration of the Oracle module (module/correspondence/subnet.json projection)",
    "present": true
   },
   {
    "component": "release member contract (Relay demonstration kind contract)",
    "layer": "4 member contract of the subnet kind in the release (the Relay's host observation projects only its members)",
    "present": false
   },
   {
    "component": "Relay host observation",
    "layer": "5 CIC observed state (host projection)",
    "present": false
   },
   {
    "component": "registry correspondence (applied by this harness on provider state)",
    "layer": "6 general schema view (registry correspondence applied to the provider state: public_access = not prohibitPublicIpOnVnic)",
    "present": true
   }
  ],
  "member_contract_members": [
   "compartmentId",
   "vcnId",
   "displayName",
   "cidrBlock",
   "freeformTags"
  ]
 }
}
```

## Relay audit during observation (provider's own audit)

`{"fault_injected": 0, "reads": 13, "requests": 13, "write_applied": 0, "write_attempts": 0}`
