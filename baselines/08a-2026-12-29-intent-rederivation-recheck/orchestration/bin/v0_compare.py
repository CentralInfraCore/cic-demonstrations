#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Selected-versus-restored comparison over the contracted, provable fields.

  v0_compare.py --iac DIR --selected SHA --restored SHA [--not SHA]

The restored snapshot must match the selected one in name, address range, shape and tags of every role (the marker tag of a create is the
Relay's evidence, not a desired value), must show the same relations between the same roles, and must NOT carry the old provider identity.
With --not it also shows that the restored state differs from another snapshot (the decisive test: S2, not S3). A field the contracts do not
cover is reported as not claimed. Exit 0 only if nothing mismatches.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
from v0lib import KINDS, MARKER_TAG, Refusal, die, git, show  # noqa: E402

CLAIMED = ("name", "cidr", "shape", "availability_domain")


def load(iac, commit):
    """The manifest a state commit added."""
    paths = [p for p in git(iac, "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", commit).split() if p.startswith("snapshots/")]
    if len(paths) != 1:
        raise Refusal("%s adds no single snapshot" % commit)
    return json.loads(show(iac, commit, paths[0]))


def view(m):
    """role -> (kind, claimed fields, tags, relations)."""
    out = {}
    for o in m["objects"]:
        pr = o["projection"]
        out[o["role"]] = {"kind": o["kind"], "fields": {f: pr[f] for f in CLAIMED if f in pr},
                          "tags": {k[5:]: v for k, v in pr.items() if k.startswith("tags.") and k != "tags." + MARKER_TAG},
                          "relations": [r["to_role"] for r in o.get("relations", [])], "id": o["provider_id"], "subnet_vcn": pr.get("vcn")}
    return out


def diff(a, b):
    """Differences of the claimed content of two views (identities and evidence excluded)."""
    d = []
    for role in sorted(set(a) | set(b)):
        if role not in a or role not in b:
            d.append("%s is in only one of the two" % role)
            continue
        for f in sorted(set(a[role]["fields"]) | set(b[role]["fields"])):
            if a[role]["fields"].get(f) != b[role]["fields"].get(f):
                d.append("%s %s: %r != %r" % (role, f, a[role]["fields"].get(f), b[role]["fields"].get(f)))
        if a[role]["tags"] != b[role]["tags"]:
            d.append("%s tags: %r != %r" % (role, a[role]["tags"], b[role]["tags"]))
        if a[role]["relations"] != b[role]["relations"]:
            d.append("%s relations: %r != %r" % (role, a[role]["relations"], b[role]["relations"]))
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iac", required=True)
    ap.add_argument("--selected", required=True)
    ap.add_argument("--restored", required=True)
    ap.add_argument("--not", dest="other")
    a = ap.parse_args()
    try:
        sel, res = load(a.iac, a.selected), load(a.iac, a.restored)
        vs, vr = view(sel), view(res)
        mismatches = diff(vs, vr)
        new_identity = all(vs[r]["id"] != vr[r]["id"] for r in vs if r in vr)
        # the restored subnet sits in the restored VCN: the relation is the restored read's own
        vcn_role = next(r for r in vr if vr[r]["kind"] == "vcn")
        sub_role = next(r for r in vr if vr[r]["kind"] == "subnet")
        placed = vr[sub_role]["subnet_vcn"] == vr[vcn_role]["id"]
        verdict = {"selected": sel["label"], "restored": res["label"], "claimed_fields": list(CLAIMED) + ["tags"], "mismatches": mismatches,
                   "new_provider_identities": new_identity, "restored_subnet_in_restored_vcn": placed,
                   "not_claimed": ["compartment (the release's scope)", "image / boot volume contents", "workload data", "instance public-address absence (not shown by the read)"]}
        if a.other:
            ot = load(a.iac, a.other)
            d = diff(view(ot), vr)
            verdict["differs_from"] = {"label": ot["label"], "differences": d}
            if not d:
                mismatches.append("the restored state equals %s: the selection is not shown" % ot["label"])
        verdict["verdict"] = "MATCH" if not mismatches and new_identity and placed else "MISMATCH"
    except Refusal as e:
        die(str(e))
    print(json.dumps(verdict, indent=1, sort_keys=True))
    sys.exit(0 if verdict["verdict"] == "MATCH" else 1)


if __name__ == "__main__":
    main()
