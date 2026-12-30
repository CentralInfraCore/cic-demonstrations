#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Deterministic promotion of a selected state snapshot to an intent commit on the `intent` branch.

It has one responsibility: select a snapshot of the `state` branch and translate it into an admissible intent. It calls no provider and
no Relay, copies no provider identifier, etag, timestamp or runtime identifier as desired identity, invents no field (a missing one stops it,
named), and approves nothing. The same snapshot always gives the same intent tree. History is appended, never rewritten.

  v0_promote.py --iac DIR --state-commit SHA

The snapshot is found at snapshots/*.json of that commit (the one the commit added). The intent commit holds intent/<kind>.json for each
object and intent/INTENT.json, which names the source state commit, the snapshot digest and the digest of every intent file, so that an
edit by hand is recognised by the execution script.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
from v0lib import INTENT_SCHEMA, KINDS, MARKER_TAG, SNAPSHOT_SCHEMA, Refusal, canon, commit_on_branch, die, git, sha, show  # noqa: E402

# what each kind must show in its contracted projection before it can be promoted (the scope is the release's, not the object's)
REQUIRED = {"vcn": ("name", "cidr"), "subnet": ("name", "cidr"), "instance": ("name", "shape")}


def snapshot_of(iac, commit):
    """The one snapshot a state commit added: its path, parsed manifest and the digest of its canonical form."""
    out = git(iac, "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", commit).split()
    paths = [p for p in out if p.startswith("snapshots/") and p.endswith(".json")]
    if len(paths) != 1:
        raise Refusal("the commit %s does not add exactly one snapshot" % commit)
    m = json.loads(show(iac, commit, paths[0]))
    if m.get("schema") != SNAPSHOT_SCHEMA:
        raise Refusal("the snapshot is not a %s" % SNAPSHOT_SCHEMA)
    return paths[0], m, sha(canon(m))


def intent_of(obj, roles_by_kind):
    """The intent of one object, from its projection only."""
    kind, pr = obj["kind"], obj.get("projection") or {}
    for f in REQUIRED[kind]:
        if pr.get(f) in (None, "", []):
            raise Refusal("the snapshot lacks %s of %s (%s): a missing field is named, not invented" % (f, obj["role"], kind))
    tags = {k[len("tags."):]: v for k, v in pr.items() if k.startswith("tags.") and k != "tags." + MARKER_TAG}
    it = {"kind": kind, "role": obj["role"], "name": pr["name"], "tags": tags}
    if "cidr" in pr:
        it["cidr"] = pr["cidr"]
    if "shape" in pr:
        it["shape"] = pr["shape"]
    rels = obj.get("relations") or []
    want = {"vcn": None, "subnet": "vcn", "instance": "subnet"}[kind]
    if want:
        tgt = [r["to_role"] for r in rels]
        if tgt != [roles_by_kind[want]]:
            raise Refusal("the snapshot does not show the relation of %s to its %s" % (obj["role"], want))
        it["parent_role"] = tgt[0]
    return it


def derive(m, commit, path, digest):
    """The whole promotion of a snapshot: the files of the intent branch and the index that records them. A pure function of the snapshot and
    its place on the state branch, so that the executor can derive it again and compare it with what the intent branch holds."""
    objs = sorted(m["objects"], key=lambda o: KINDS.index(o["kind"]))
    if [o["kind"] for o in objs] != list(KINDS):
        raise Refusal("the snapshot does not hold exactly one object of each kind of the scenario %s" % list(KINDS))
    roles = {o["kind"]: o["role"] for o in objs}
    intents = [intent_of(o, roles) for o in objs]
    files, table = {}, {}
    for it in intents:
        raw = json.dumps(it, indent=1, sort_keys=True).encode() + b"\n"
        files["intent/%s.json" % it["kind"]] = raw
        table["intent/%s.json" % it["kind"]] = sha(raw)
    index = {"schema": INTENT_SCHEMA, "source_state_commit": commit, "source_snapshot": path, "source_snapshot_label": m["label"],
             "source_snapshot_digest": digest, "launch_parameters_digest": m.get("launch_parameters_digest"),
             "order": [it["role"] for it in intents], "files": table}
    files["intent/INTENT.json"] = json.dumps(index, indent=1, sort_keys=True).encode() + b"\n"
    return files, index


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iac", required=True)
    ap.add_argument("--state-commit", required=True)
    a = ap.parse_args()
    try:
        commit = git(a.iac, "rev-parse", "--verify", a.state_commit + "^{commit}").strip()
        if "state" not in git(a.iac, "branch", "--contains", commit, "--format=%(refname:short)").split():
            raise Refusal("the commit %s is not on the state branch" % commit)
        path, m, digest = snapshot_of(a.iac, commit)
        if m.get("absent") or not m.get("objects"):
            raise Refusal("the snapshot %s is an absence record, not a non-empty state" % m.get("label"))
        files, index = derive(m, commit, path, digest)
        out = commit_on_branch(a.iac, "intent", files, "intent: promote %s (state %s, snapshot %s)" % (m["label"], commit[:12], digest))
    except Refusal as e:
        die(str(e))
    print(json.dumps({"intent_commit": out, "source_state_commit": commit, "source_snapshot_digest": digest,
                      "tree": git(a.iac, "rev-parse", out + "^{tree}").strip()}))


if __name__ == "__main__":
    main()
