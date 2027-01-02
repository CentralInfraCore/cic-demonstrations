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
    d.update(tags)
    return d


def _by_id(final, kind, oid):
    for o in final["final"]["objects"][kind]:
        if o["id"] == oid:
            return o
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
