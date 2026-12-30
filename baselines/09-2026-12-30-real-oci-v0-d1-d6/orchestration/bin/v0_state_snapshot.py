#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""State export: record one snapshot of the three objects on the `state` branch of the IaC repository.

A snapshot is a MANIFEST, not a copy of the Relay's observation directory. For each object it records the logical role, the digest of the
Relay's observation, the contracted projection the Relay derived, the logical relations with the evidence they rest on, the observed
properties the provider's read shows, and the references of the evidence the offline verification needs. It writes nothing to the provider
and decides nothing: an object whose observation the Relay refuses stops the export and nothing is committed.

  v0_state_snapshot.py --iac DIR --label S0 --objects objects.json [--launch-params FILE] [--relay-commit SHA]
  v0_state_snapshot.py --iac DIR --label S4 --absent absent.json     (the confirmed-deletion snapshot: no observation is made)

objects.json: [{"role": "prod-vcn", "kind": "vcn", "resource_id": "...", "parent_role": null, "binding_approval": "sha256:...", "relation_proof": "(instance only; default adoption-primary-attachment)"}, ...]
absent.json:  [{"role": "...", "kind": "...", "end_approval": "sha256:...", "evidence_digest": "sha256:..."}, ...]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
from v0lib import KINDS, SNAPSHOT_SCHEMA, Refusal, canon, commit_on_branch, die, drive, file_digest, git, sha  # noqa: E402


def observed_properties(kind, provider_state):
    """The properties of 5.3 that the provider's read shows; one it does not show is reported as not shown, never assumed."""
    if kind == "subnet":
        v = provider_state.get("prohibitPublicIpOnVnic")
        return {"prohibit_public_ip_on_vnic": v if isinstance(v, bool) else "not shown"}
    if kind == "instance":
        # the read of the instance itself carries no address: the public address is a fact of the VNIC, not shown here
        return {"public_address": "not shown by the instance read"}
    return {}


def observe_one(spec):
    """One object observed by the Relay (by identifier), reduced to what a snapshot records."""
    res = drive("observed:" + spec["kind"], env={"CIC_DEMO_RESOURCE": spec["resource_id"]})
    if res.get("http") != 200:
        raise Refusal("the Relay refused the observation of %s (%s): %s" % (spec["role"], res.get("http"), json.dumps(res.get("answer"))[:200]))
    rec = res["answer"]["record"]
    obj = {"role": spec["role"], "kind": spec["kind"], "provider_id": spec["resource_id"], "observed_digest": rec["observed_digest"],
           "projection": rec["observed"] if isinstance(rec["observed"], dict) else json.loads(rec["observed"]),
           "revision": rec["revision"], "interaction_digest": rec["interaction_digest"],
           "observed_properties": observed_properties(spec["kind"], res["answer"].get("provider_state") or {}),
           "evidence": {"binding_approval": spec.get("binding_approval"), "observation_interaction": rec["interaction_digest"]}}
    return obj


def build(args):
    """The manifest of the snapshot."""
    m = {"schema": SNAPSHOT_SCHEMA, "label": args.label, "relay_commit": args.relay_commit or os.environ.get("V0_RELAY_COMMIT", ""),
         "launch_parameters_digest": file_digest(args.launch_params)}
    if args.absent:
        absent = json.load(open(args.absent))
        if not absent:
            raise Refusal("an absence snapshot names no object")
        m["objects"], m["absent"] = [], sorted(absent, key=lambda a: KINDS.index(a["kind"]))
        return m
    specs = json.load(open(args.objects))
    kinds = [s["kind"] for s in specs]
    if sorted(kinds) != sorted(KINDS):
        raise Refusal("a snapshot holds exactly one object of each kind of the scenario %s; got %s" % (list(KINDS), kinds))
    specs.sort(key=lambda s: KINDS.index(s["kind"]))
    objs = [observe_one(s) for s in specs]
    by_kind = {o["kind"]: o for o in objs}
    spec_by_kind = {s["kind"]: s for s in specs}
    for o in objs:
        parent = spec_by_kind[o["kind"]].get("parent_role")
        rel = []
        if parent:
            p = next(x for x in objs if x["role"] == parent)
            if o["kind"] == "subnet":  # the subnet's own read names its VCN: the relation is observed, not declared
                if o["projection"].get("vcn") != p["provider_id"]:
                    raise Refusal("the subnet's read names another VCN than the one the snapshot holds")
                rel.append({"to_role": parent, "relation": "subnet-in-vcn", "proof": "observed", "evidence": o["interaction_digest"]})
            else:  # the instance's subnet is input-only in the contract: the proof is the adoption that required the primary attachment
                rel.append({"to_role": parent, "relation": "instance-in-subnet", "proof": spec_by_kind[o["kind"]].get("relation_proof", "adoption-primary-attachment"),
                            "evidence": spec_by_kind[o["kind"]].get("binding_approval")})
        o["relations"] = rel
    m["objects"] = objs
    m["absent"] = []
    del by_kind
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iac", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--objects")
    ap.add_argument("--absent")
    ap.add_argument("--launch-params")
    ap.add_argument("--relay-commit")
    args = ap.parse_args()
    if bool(args.objects) == bool(args.absent):
        die("give exactly one of --objects and --absent")
    try:
        m = build(args)
        body = canon(m)
        digest = sha(body)
        path = "snapshots/%s.json" % args.label
        existing = git(args.iac, "ls-tree", "-r", "--name-only", "refs/heads/state", check=False).split()
        if path in existing:
            raise Refusal("the snapshot %s exists: history is appended, never rewritten" % args.label)
        commit = commit_on_branch(args.iac, "state", {path: json.dumps(m, indent=1, sort_keys=True).encode() + b"\n"},
                                  "state: %s %s" % (args.label, digest))
    except Refusal as e:
        die(str(e))
    print(json.dumps({"label": args.label, "state_commit": commit, "snapshot_digest": digest, "path": path}))


if __name__ == "__main__":
    main()
