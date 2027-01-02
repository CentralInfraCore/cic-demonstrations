# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""The operator's world for the scenarios (test vectors) and the general-schema projection of a provider state.

The expected semantic projection is computed by the registry's own correspondence applier (tools/registrylib/correspondence.py of the
pinned cic-schema-registry commit) on the provider's own state. It uses nothing of the Oracle module or of the Relay.
"""
import importlib.util
import os
import time

COMP = "ocid1.compartment.oc1..demoscope0001"
AD = "AD-1"
IMAGE = "ocid1.image.oc1.eu-frankfurt-1.demoimage00000001"
VCN_BODY = {"compartmentId": COMP, "cidrBlocks": ["10.0.0.0/16", "10.1.0.0/16"], "displayName": "prod-vcn", "dnsLabel": "prod", "freeformTags": {"env": "prod", "team": "net"}}
SUBNET_BODY = {"compartmentId": COMP, "cidrBlock": "10.0.1.0/24", "displayName": "prod-subnet", "freeformTags": {"env": "prod"}, "prohibitPublicIpOnVnic": True}
# the fixed shape of the real launches of the baseline 09 run: no shapeConfig (the Flex shape with a shapeConfig is measured apart, scenario bb01x)
INSTANCE_BODY = {"compartmentId": COMP, "availabilityDomain": AD, "shape": "VM.Standard.E2.1.Micro", "displayName": "prod-instance",
                 "freeformTags": {"env": "prod"}, "sourceDetails": {"sourceType": "image", "imageId": IMAGE, "bootVolumeSizeInGBs": 50}}


def settle(op, path, want, tries=10):
    """Read the object until it reaches the wanted state (the provider's transitions are counted in reads)."""
    for _ in range(tries):
        st, body, _, _ = op.call("GET", path)
        if st == 200 and body.get("lifecycleState") in want:
            return body
        time.sleep(0.05)
    raise AssertionError("%s did not reach %s" % (path, want))


def create_world(op, vcn=None, subnet=None, instance=None):
    """Create VCN, Subnet and Instance through the provider API as the operator; returns the settled objects (each create is answered
    200 in PROVISIONING and settles after reads)."""
    body = dict(VCN_BODY, **(vcn or {}))
    st, v, _, _ = op.call("POST", "/vcns", body)
    assert st == 200, (st, v)
    v = settle(op, "/vcns/" + v["id"], ("AVAILABLE",))
    sb = dict(SUBNET_BODY, vcnId=v["id"], **(subnet or {}))
    st, s, _, _ = op.call("POST", "/subnets", sb)
    assert st == 200, (st, s)
    s = settle(op, "/subnets/" + s["id"], ("AVAILABLE",))
    ib = dict(INSTANCE_BODY, createVnicDetails={"subnetId": s["id"]}, **(instance or {}))
    st, i, _, _ = op.call("POST", "/instances", ib)
    assert st == 200, (st, i)
    i = settle(op, "/instances/" + i["id"], ("RUNNING",))
    return {"vcn": v, "subnet": s, "instance": i}


_REG = {}


def correspondence(registry_tree):
    if "mod" not in _REG:
        spec = importlib.util.spec_from_file_location("regcor", os.path.join(registry_tree, "tools", "registrylib", "correspondence.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _REG["mod"] = m
    return _REG["mod"]


CORR_FILES = {"vcn": "providers/oracle-cloud/network/network-space/network-space.correspondence.yaml",
              "subnet": "providers/oracle-cloud/network/subnet/subnet.correspondence.yaml",
              "instance": "providers/oracle-cloud/compute/compute-resource/compute-resource.correspondence.yaml"}


def general_projection(registry_tree, kind, provider_obj, extra=None):
    """The registry-side observed state of a provider object: {"config", "state", "coverage"} by the registry's correspondence.
    `extra` adds provider facts that are not fields of the object (for an instance, the reads of its VNIC and boot volume)."""
    cor = correspondence(registry_tree)
    doc = cor.load(os.path.join(registry_tree, CORR_FILES[kind]))
    obj = dict(provider_obj)
    obj.update(extra or {})
    coverage, emit, intent = {}, set(), {}
    for m in doc["spec"]["mappings"]:
        if m.get("rule") is None:
            continue
        surface, _, name = m["target"].partition(".")
        if surface == "config_surface":
            emit.add(name)
            path = m["coverage_from"]
            field = path.lstrip("/").split("/")[0]
            coverage[path] = "observed" if field in obj else "unobserved"
            els = m.get("coverage_elements")
            if els and isinstance(obj.get(m["source"]["field"]), dict):
                intent[els["intent_field"]] = [{els["intent_key"]: k} for k in obj[m["source"]["field"]]]
    out = cor.apply(doc, {"effective_config": obj, "state": obj, "coverage": coverage}, intent, emit)
    out["unmapped_provider_fields"] = list(doc["spec"].get("unmapped_provider_fields", []))
    out["unmapped_schema_fields"] = list(doc["spec"].get("unmapped_schema_fields", []))
    return out
