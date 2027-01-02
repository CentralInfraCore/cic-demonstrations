#!/usr/bin/env python3
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Check the mock's technical API contract against the pinned OCI Go SDK source (the SDK is the contract, not the semantic model).

  check_sdk_contract.py <oci-go-sdk/core directory>

For every catalog operation: the HTTP method and path the SDK client uses; the mandatory fields of the create details; that each
writable field of the catalog exists in the SDK's create/update details; the mandatory and allowed query parameters of each list
call. Then a scenario is run against the mock in process, and every field of every object the mock returned must exist in the SDK
model of that object. Exit status 0 only when nothing differs.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tests"))

STRUCT_RE = re.compile(r"^type (\w+) struct \{$")
FIELD_RE = re.compile(r"^\t(\w+)\s+\S+\s+`([^`]*)`")
CALL_RE = re.compile(r"^func \(client \w+\) (\w+)\(ctx ")
HTTP_RE = re.compile(r'HTTPRequest\(http\.Method(\w+), "([^"]+)"')


def load_sdk(core):
    structs, calls = {}, {}
    for fn in sorted(os.listdir(core)):
        if not fn.endswith(".go"):
            continue
        cur, fname = None, None
        for line in open(os.path.join(core, fn), encoding="utf-8"):
            line = line.rstrip("\n")
            m = CALL_RE.match(line)
            if m:
                fname = m.group(1)
            m = HTTP_RE.search(line)
            if m and fname:
                calls[fname] = (m.group(1).upper(), re.sub(r"\{\w+\}", "{id}", m.group(2)))
                fname = None
            m = STRUCT_RE.match(line)
            if m:
                cur = structs.setdefault(m.group(1), {})
                continue
            if line == "}":
                cur = None
            if cur is not None:
                m = FIELD_RE.match(line)
                if m:
                    tags = dict(re.findall(r'(\w+):"([^"]*)"', m.group(2)))
                    name = tags.get("json", "").split(",")[0] or tags.get("name", "")
                    cur[m.group(1)] = {"json": name, "mandatory": tags.get("mandatory") == "true", "contributesTo": tags.get("contributesTo"), "name": tags.get("name")}
    return structs, calls


def lower_first(s):
    return s[0].lower() + s[1:]


def main():
    core = sys.argv[1]
    structs, calls = load_sdk(core)
    from support import CATALOG
    cat = json.load(open(CATALOG))
    problems, checked = [], 0

    def bad(msg):
        problems.append(msg)

    for rname, r in cat["resources"].items():
        for key, op in r["api"].items():
            opname = op["operation"].split(".")[1]
            fn = lower_first(opname)
            checked += 1
            if fn not in calls:
                bad("%s: SDK has no client call %s" % (op["operation"], fn))
                continue
            sm, sp = calls[fn]
            if sm != op["method"] or sp != op["path"]:
                bad("%s: SDK %s %s, catalog %s %s" % (op["operation"], sm, sp, op["method"], op["path"]))
            req = structs.get(opname + "Request", {})
            q = {f["name"]: f["mandatory"] for f in req.values() if f["contributesTo"] == "query"}
            for fl in op.get("filters", []):
                if fl not in q:
                    bad("%s: filter %s is not a query parameter in the SDK" % (op["operation"], fl))
            for fl in op.get("query", []):
                if fl not in q:
                    bad("%s: query %s is not a query parameter in the SDK" % (op["operation"], fl))
            sdk_mand = {n for n, m in q.items() if m}
            cat_mand = set(op.get("required_filters", []))
            if sdk_mand != cat_mand:
                bad("%s: mandatory query parameters differ: SDK %s, catalog %s" % (op["operation"], sorted(sdk_mand), sorted(cat_mand)))
        if r.get("read_only"):
            continue
        f = r["fields"]
        cd = structs.get({"vcn": "CreateVcnDetails", "subnet": "CreateSubnetDetails", "instance": "LaunchInstanceDetails"}[rname], {})
        ud = structs.get({"vcn": "UpdateVcnDetails", "subnet": "UpdateSubnetDetails", "instance": "UpdateInstanceDetails"}[rname], {})
        cj = {v["json"]: v for v in cd.values()}
        uj = {v["json"] for v in ud.values()}
        sdk_mand = {n for n, v in cj.items() if v["mandatory"]}
        cat_req = set(f["create_required"])
        if sdk_mand - cat_req:
            bad("%s: SDK create details mandate %s, the catalog does not require them" % (rname, sorted(sdk_mand - cat_req)))
        if cat_req - sdk_mand:
            bad("%s: the catalog requires %s, the SDK create details do not mandate them" % (rname, sorted(cat_req - sdk_mand)))
        for fld in f["create_only"]:
            if fld not in cj:
                bad("%s: create field %s does not exist in the SDK create details" % (rname, fld))
        for fld in f["mutable"]:
            if fld not in uj:
                bad("%s: mutable field %s does not exist in the SDK update details" % (rname, fld))
        for grp in f.get("create_one_of", []):
            for fld in grp:
                if fld not in cj:
                    bad("%s: one-of field %s does not exist in the SDK create details" % (rname, fld))

    # the mock's actual output, checked against the SDK models
    from support import World, COMP
    w = World()
    try:
        w.settled()
        _, v, _ = w.vcn(dnsLabel="vcn1", freeformTags={"a": "b"})
        _, s, _ = w.subnet(v["id"], dnsLabel="sub1", availabilityDomain="AD-1")
        _, i, _ = w.instance(s["id"], shapeConfig={"ocpus": 1.0, "memoryInGBs": 8.0})
        w.mock.provider.seed_volume_attachment(i["id"])
        seen = {}
        for path, q, model in (("/vcns/" + v["id"], None, "Vcn"), ("/subnets/" + s["id"], None, "Subnet"), ("/instances/" + i["id"], None, "Instance"),
                               ("/vnicAttachments", {"compartmentId": COMP, "instanceId": i["id"]}, "VnicAttachment"),
                               ("/privateIps", {"subnetId": s["id"]}, "PrivateIp"),
                               ("/bootVolumeAttachments", {"compartmentId": COMP, "availabilityDomain": "AD-1", "instanceId": i["id"]}, "BootVolumeAttachment")):
            st, body, _ = w.op.call("GET", path, query=q)
            assert st == 200, (path, st, body)
            for o in (body if isinstance(body, list) else [body]):
                seen.setdefault(model, []).append(o)
        bvid = seen["BootVolumeAttachment"][0]["bootVolumeId"]
        seen.setdefault("BootVolume", []).append(w.op.call("GET", "/bootVolumes/" + bvid)[1])
        for model, objs in seen.items():
            sdk_fields = {v["json"] for v in structs[model].values()}
            for o in objs:
                for k in o:
                    checked += 1
                    if k not in sdk_fields:
                        bad("the mock returns %s.%s, which the SDK model does not have" % (model, k))
    finally:
        w.close()
    for p in problems:
        print("DIFF", p)
    print("checked %d items, %d differences" % (checked, len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
