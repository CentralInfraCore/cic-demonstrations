# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Recorded expectations and the comparison of the layers for BB-01.

The expected CIC-side observed state of each object is a test vector written from the general schemas' field meaning (name, cidr,
compartment, tags, relation), applied to the mock's own actual state. It does not read the Oracle module's correspondence or code.
"""
import hashlib
import json
import os

import bbcollect as c
import bbworld as w


def expected_observed(kind, obj):
    """The observed state a correct CIC observation of this provider object must show (field names as the CIC observed state uses them)."""
    tags = {"tags." + k: v for k, v in sorted((obj.get("freeformTags") or {}).items())}
    if kind == "vcn":
        d = {"cidr": obj["cidrBlocks"], "compartment": obj["compartmentId"], "name": obj["displayName"]}
    elif kind == "subnet":
        d = {"cidr": obj["cidrBlock"], "compartment": obj["compartmentId"], "name": obj["displayName"], "vcn": obj["vcnId"]}
    else:
        d = {"availability_domain": obj["availabilityDomain"], "compartment": obj["compartmentId"], "name": obj["displayName"], "shape": obj["shape"]}
        if "sourceDetails" in obj:  # the launch profile makes source_details an observed member of the instance contract (API-conformant launch, BB-F3)
            d["source_details"] = {k: v for k, v in sorted(obj["sourceDetails"].items())}
    d.update(tags)
    return d


RELEASE_CONFIG = None  # the release directory's config/ of this run, set by the scenario
SOURCE_SIZE_IN_READ = False  # the mock's default: a read of an instance does not repeat the boot volume size (the size stays in the provider's own state)


def _read_view(o):
    """The object as a read shows it: the same rule the mock applies to its answers."""
    if o and not SOURCE_SIZE_IN_READ and isinstance(o.get("sourceDetails"), dict) and "bootVolumeSizeInGBs" in o["sourceDetails"]:
        return dict(o, sourceDetails={k: v for k, v in o["sourceDetails"].items() if k != "bootVolumeSizeInGBs"})
    return o


def _by_id(final, kind, oid):
    for o in final["final"]["objects"][kind]:
        if o["id"] == oid:
            return _read_view(o)
    return None


def compare(args, world, steps, final, audit, audit_after_setup, state, registry, pkg_rows):
    recs = c.host_records(state)
    rows = {}
    for kind in ("vcn", "subnet", "instance"):
        oid = world[kind]["id"]
        s = steps.get(kind, {})
        row = {"id": oid, "adopt": [s.get("adopt_http"), s.get("adopt_state"), s.get("adopt_error")]}
        actual = _by_id(final, kind, oid)
        row["mock_actual_lifecycle"] = actual and actual.get("lifecycleState")
        # the raw response the Relay kept for the observe read of this object, and the provider's own digest of what it sent
        rd = [r for r in recs if r["intent"]["operation"] == "observe" and r["intent"].get("resource_id") == oid and r.get("response_body_sha256")]
        raw = None
        if rd:
            rawb = c.observation_object(state, rd[-1]["response_body_sha256"])
            raw = json.loads(rawb)
            row["raw_sha256"] = c.sha(rawb)
            mine = [a for a in audit if a.get("principal") == "relay" and a.get("path", "").endswith("/" + oid) and a.get("method") == "GET"]
            row["provider_audit_response_digest_matches_raw"] = bool(mine) and any(a.get("response_digest") == row["raw_sha256"] for a in mine)
            row["raw_equals_mock_actual"] = raw == actual
        else:
            row["raw_sha256"] = None
        obs = s.get("observed")
        row["cic_observed"] = obs
        row["expected_observed"] = expected_observed(kind, actual) if actual else None
        row["cic_observed_equals_expected"] = obs == row["expected_observed"] if obs is not None else None
        ans = s.get("set_answer")
        row["set_http"] = s.get("set_http")
        row["verifier_line"] = s.get("verifier_line")
        row["registry_projection"] = w.general_projection(registry, kind, actual) if actual else None
        ec = ((ans or {}).get("Results", {}).get("observed", {}).get("result", {}) or {}).get("effective_config")
        st_ = ((ans or {}).get("Results", {}).get("observed", {}).get("result", {}) or {}).get("state")
        row["effective_config"] = ec
        row["verdict_object"] = ((ans or {}).get("Results", {}).get("result", {}) or {}).get("verdict_object")
        if ec is not None and actual is not None:
            diff = {k: [ec[k], actual.get(k)] for k in ec if k in actual and ec[k] != actual[k]}
            row["effective_config_differs_from_actual"] = diff
            row["effective_config_members_not_in_actual"] = sorted(k for k in ec if k not in actual)
            row["actual_members_not_in_effective_config"] = sorted(k for k in actual if k not in ec)
        rows[kind] = row
    objs = final["final"]["objects"]
    meas = {}
    sub = _by_id(final, "subnet", world["subnet"]["id"])
    sec = (rows["subnet"].get("effective_config") or {})
    meas["subnet_prohibitPublicIpOnVnic"] = {
        "mock_actual": sub.get("prohibitPublicIpOnVnic") if sub else None,
        "raw_response": (json.loads(c.observation_object(state, [r for r in recs if r["intent"]["operation"] == "observe" and r["intent"].get("resource_id") == world["subnet"]["id"]][-1]["response_body_sha256"])).get("prohibitPublicIpOnVnic") if sub else None),
        "cic_observed": rows["subnet"].get("cic_observed", {}).get("public_access", "absent (no such member in the observed state)"),
        "cic_effective_config": sec.get("prohibitPublicIpOnVnic", "absent"),
        "registry_projection_public_access": (rows["subnet"]["registry_projection"] or {}).get("config", {}).get("public_access", "absent"),
        "registry_coverage": (rows["subnet"]["registry_projection"] or {}).get("coverage", {}).get("/public_access")}
    # the layer analysis: where the property is present, in the order the information travels; the first layer without it is where it is lost
    mc_members = None
    if RELEASE_CONFIG and os.path.exists(os.path.join(RELEASE_CONFIG, "subnet-contract.json")):
        mc_members = [m["body_member"] for m in json.load(open(os.path.join(RELEASE_CONFIG, "subnet-contract.json")))["members"]]
    m0 = meas["subnet_prohibitPublicIpOnVnic"]
    layers = [
        ("1 provider state and answer (OCI API, SDK Subnet.ProhibitPublicIpOnVnic)", m0["mock_actual"] is not None, "provider"),
        ("2 raw bytes the Relay kept of the provider's answer", m0["raw_response"] is not None, "Relay (evidence)"),
        ("3 effective configuration of the Oracle module (module/correspondence/subnet.json projection)", m0["cic_effective_config"] != "absent", "Oracle module"),
        ("4 member contract of the subnet kind in the release (the Relay's host observation projects only its members)", None if mc_members is None else "prohibitPublicIpOnVnic" in mc_members, "release member contract (Relay demonstration kind contract)"),
        ("5 CIC observed state (host projection)", "public_access" in (rows["subnet"].get("cic_observed") or {}) or "prohibitPublicIpOnVnic" in (rows["subnet"].get("cic_observed") or {}), "Relay host observation"),
        ("6 general schema view (registry correspondence applied to the provider state: public_access = not prohibitPublicIpOnVnic)", m0["registry_projection_public_access"] != "absent", "registry correspondence (applied by this harness on provider state)")]
    lost = next((l[0] for l in layers if l[1] is False), None)
    meas["subnet_prohibitPublicIpOnVnic_layers"] = {"layers": [{"layer": l[0], "present": l[1], "component": l[2]} for l in layers], "first_layer_without_it": lost,
                                                     "member_contract_members": mc_members}
    ins = _by_id(final, "instance", world["instance"]["id"])
    iec = rows["instance"].get("effective_config") or {}
    vnics = [v for v in objs["vnicAttachment"] if v["instanceId"] == world["instance"]["id"]]
    meas["instance_subnet_relation"] = {
        "vnic_attachments_in_mock": [{"id": v["id"], "subnetId": v.get("subnetId"), "lifecycleState": v.get("lifecycleState")} for v in vnics],
        "cic_effective_config_subnetId": iec.get("subnetId", "absent"),
        "equals_subnet_of_mock": bool(vnics) and iec.get("subnetId") == vnics[0].get("subnetId") == world["subnet"]["id"],
        "instance_read_carries_subnetId": bool(ins) and "subnetId" in ins,
        "relay_list_reads": [x["path"] for x in audit[audit_after_setup:] if x.get("principal") == "relay" and "vnicAttachments" in x.get("path", "")],
        "single_page_proof_opc_next_page_absent": all(not x.get("next_page") for x in audit[audit_after_setup:] if x.get("principal") == "relay" and "vnicAttachments" in x.get("path", ""))}
    bvs = [v for v in objs["bootVolume"]]
    bva = [v for v in objs["bootVolumeAttachment"] if v["instanceId"] == world["instance"]["id"]]
    bv = next((v for v in bvs if bva and v["id"] == bva[0]["bootVolumeId"]), None)
    meas["boot_volume_derivation"] = {
        "mock_boot_volume_attachment": bva and {"id": bva[0]["id"], "bootVolumeId": bva[0]["bootVolumeId"], "lifecycleState": bva[0].get("lifecycleState")},
        "mock_boot_volume": bv and {"id": bv["id"], "sizeInGBs": bv.get("sizeInGBs"), "lifecycleState": bv.get("lifecycleState")},
        "cic_effective_config_bootVolume": iec.get("bootVolume", "absent"),
        "equals_mock": bool(bv) and iec.get("bootVolume") == {"id": bv["id"], "sizeInGBs": bv.get("sizeInGBs")},
        "instance_sourceDetails_bootVolumeSizeInGBs": (ins or {}).get("sourceDetails", {}).get("bootVolumeSizeInGBs"),
        "relay_reads": [x["path"] for x in audit[audit_after_setup:] if x.get("principal") == "relay" and "ootVolume" in x.get("path", "")]}
    grade = {"vcn": "general NetworkSpace@v0.1.0 (src2027): claims graded by the registry correspondence on the fields covered observed",
             "subnet": "general Subnet@v0.1.0 (src2027): claims graded by the registry correspondence on the fields covered observed",
             "instance": "NOT PROVEN: no 2027 general ComputeResource release; cpu_cores, memory_mb, disk_gb, os_image and spot are composition or gap in the registry correspondence"}
    rel = [x for x in audit[audit_after_setup:] if x.get("principal") == "relay"]
    summary = final["audit_summary"].get("relay", {})
    return {"objects": rows, "measurements": meas, "semantic_grading": grade,
            "relay_audit": {"requests": len(rel), "reads": sum(1 for x in rel if x.get("method") == "GET"), "write_attempts": summary.get("write_attempts"),
                            "write_applied": summary.get("write_applied"), "fault_injected": summary.get("fault_injected")},
            "summary": {"args": vars(args), "relay_audit_summary": summary}}


EXPECTED_VERDICT = {"vcn": "CONFORMANT", "subnet": "CONFORMANT", "instance": "INCOMPLETE"}  # the instance's best verdict: spot and the network interfaces are named gaps


def grade(result, steps, pkg_rows):
    """PASS/FAIL rows: each layer against the recorded expectation. Nothing here is a verdict of its own."""
    rows = []

    def chk(name, ok, expected, seen):
        rows.append({"check": name, "result": "PASS" if ok else "FAIL", "expected": expected, "seen": seen})

    for kind, o in result["objects"].items():
        chk("BB-01 %s adoption" % kind, o["adopt"][:2] == [200, "ADOPTED"], "200 ADOPTED", o["adopt"])
        chk("BB-01 %s raw provider response kept by the Relay equals the mock's actual state" % kind, o.get("raw_equals_mock_actual") is True, True, o.get("raw_equals_mock_actual"))
        chk("BB-01 %s the provider's audit digest of the answer equals the digest of the bytes the Relay kept" % kind, o.get("provider_audit_response_digest_matches_raw") is True, True, o.get("provider_audit_response_digest_matches_raw"))
        chk("BB-01 %s CIC observed state equals the recorded vector" % kind, o.get("cic_observed_equals_expected") is True, o["expected_observed"], o["cic_observed"])
        chk("BB-01 %s effective configuration members equal the mock's actual members" % kind, o.get("effective_config_differs_from_actual") == {}, {}, o.get("effective_config_differs_from_actual"))
        chk("BB-01 %s verdict" % kind, o.get("verdict_object") == EXPECTED_VERDICT[kind], EXPECTED_VERDICT[kind], o.get("verdict_object"))
        vl = o.get("verifier_line") or ""
        chk("BB-01 %s existing verifier: evidence VERIFIED, acceptance ACCEPTED and full acceptance ACCEPTED" % kind, "evidence: VERIFIED" in vl and "| acceptance: ACCEPTED" in vl and "full_acceptance: ACCEPTED" in vl, "VERIFIED / ACCEPTED / ACCEPTED", vl[-110:])
    chk("BB-01 the Relay made no provider write during adoption and observation (provider audit)", result["relay_audit"]["write_attempts"] == 0 and result["relay_audit"]["write_applied"] == 0 and result["relay_audit"]["reads"] > 0, "0 writes, reads > 0", result["relay_audit"])
    m = result["measurements"]
    chk("BB-01 measurement: Subnet prohibitPublicIpOnVnic is true at the provider and in the raw answer and in the effective configuration", m["subnet_prohibitPublicIpOnVnic"]["mock_actual"] is True and m["subnet_prohibitPublicIpOnVnic"]["raw_response"] is True and m["subnet_prohibitPublicIpOnVnic"]["cic_effective_config"] is True, "true at all three", m["subnet_prohibitPublicIpOnVnic"])
    lay = m["subnet_prohibitPublicIpOnVnic_layers"]
    chk("BB-01 measurement: the layer where Subnet prohibitPublicIpOnVnic is lost is determined (every layer judged)", all(x["present"] in (True, False) for x in lay["layers"]) and lay["first_layer_without_it"] is not None, "every layer judged, one first layer without it", lay)
    chk("BB-01 measurement: the instance's subnet is derived from the VNIC attachment over a single page", m["instance_subnet_relation"]["equals_subnet_of_mock"] and m["instance_subnet_relation"]["single_page_proof_opc_next_page_absent"] and not m["instance_subnet_relation"]["instance_read_carries_subnetId"], "equals, single page, instance read has no subnetId", m["instance_subnet_relation"])
    chk("BB-01 measurement: the boot volume (id, size) derives from the attached boot volume attachment", m["boot_volume_derivation"]["equals_mock"], True, m["boot_volume_derivation"]["cic_effective_config_bootVolume"])
    chk("BB-01 offline package verifier accepts every adoption package", bool(pkg_rows) and all(r["verdict"] == "ACCEPTED" for r in pkg_rows), "all ACCEPTED", [r["verdict"] for r in pkg_rows])
    return rows


def semantic(result):
    """The part of a run that must be identical in two independent runs (no timestamps, no run-local digests)."""
    out = {}
    for k, o in result["objects"].items():
        out[k] = {"adopt": o["adopt"][:2], "cic_observed": o["cic_observed"], "verdict": o.get("verdict_object"), "raw_equals_actual": o.get("raw_equals_mock_actual"),
                  "effective_config": o.get("effective_config"), "registry_config": (o.get("registry_projection") or {}).get("config"), "registry_coverage": (o.get("registry_projection") or {}).get("coverage")}
    out["measurements"] = result["measurements"]
    out["relay_audit"] = {k: v for k, v in result["relay_audit"].items()}
    return out
