#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Drive the Relay's Decision-Approval-Execute mechanism from an intent commit.

A Git commit is never a provider write by itself. This script reads an intent commit, checks that it is the unedited result of a promotion
(every intent file has the digest INTENT.json recorded, and the source snapshot is the one on the state branch), and, only with the explicit
--authorise of the owner, asks the Relay for a create of each object in dependency order through the existing demonstration driver: the
driver builds the Decision, has the run's approver key sign the Approval, and the Relay admits or refuses. A parent is named by its role
(never by a provider identifier). The first refusal or uncertain answer stops the run: no retry, no provider fallback.

  v0_execute_intent.py --iac DIR --intent-commit SHA [--authorise] --out results.json
"""
import argparse
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from v0_promote import derive  # noqa: E402
from v0lib import INTENT_SCHEMA, KINDS, Refusal, canon, die, drive, git, sha, show  # noqa: E402


def load(iac, commit):
    """The verified intent of a commit: the index and the intent of each object, in dependency order."""
    if "intent" not in git(iac, "branch", "--contains", commit, "--format=%(refname:short)").split():
        raise Refusal("the commit %s is not on the intent branch" % commit)
    idx = json.loads(show(iac, commit, "intent/INTENT.json"))
    if idx.get("schema") != INTENT_SCHEMA:
        raise Refusal("not a %s" % INTENT_SCHEMA)
    items = []
    for path, want in sorted(idx["files"].items()):
        raw = show(iac, commit, path)
        if sha(raw) != want:
            raise Refusal("%s differs from the digest the promotion recorded: an intent is not edited by hand" % path)
        items.append(json.loads(raw))
    items.sort(key=lambda i: KINDS.index(i["kind"]))
    if [i["role"] for i in items] != idx["order"]:
        raise Refusal("the order of the intent differs from the promotion's")
    src = idx["source_state_commit"]
    if "state" not in git(iac, "branch", "--contains", src, "--format=%(refname:short)").split():
        raise Refusal("the source state commit is not on the state branch")
    snap = json.loads(show(iac, src, idx["source_snapshot"]))
    if sha(canon(snap)) != idx["source_snapshot_digest"]:
        raise Refusal("the source snapshot is not the one the intent names")
    # the intent is the result of the promotion of that snapshot, not only a self-consistent set of files: derive it again from the snapshot
    # with the promotion's own logic and compare it with what the intent branch holds (an intent and its digests edited together fail here)
    path = idx["source_snapshot"]
    again, index = derive(snap, src, path, sha(canon(snap)))
    if index != idx or any(show(iac, commit, p) != raw for p, raw in again.items()):
        raise Refusal("the intent is not what the promotion of its source snapshot gives: it was changed together with its digests")
    return idx, items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iac", required=True)
    ap.add_argument("--intent-commit", required=True)
    ap.add_argument("--authorise", action="store_true", help="the owner's explicit order to ask the Relay for the creates; without it nothing is sent")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    try:
        commit = git(a.iac, "rev-parse", "--verify", a.intent_commit + "^{commit}").strip()
        idx, items = load(a.iac, commit)
        # the release of the real chain lives under CIC_REAL_RT (the real-chain runtime directory), the simulator's under XDG_RUNTIME_DIR/cic-demo
        base = os.environ.get("CIC_REAL_RT") or os.path.join(os.environ["XDG_RUNTIME_DIR"], "cic-demo")
        rel = json.load(open(os.path.join(base, "rel", os.environ["V0_RELEASE"], "release.json")))
        scope = rel["vcn_scope_id"]
        names = {i["role"]: i["name"] for i in items}
        plan = [{"step": "create:" + i["kind"], "role": i["role"], "parent": i.get("parent_role")} for i in items]
        if not a.authorise:
            print(json.dumps({"intent_commit": commit, "plan": plan, "sent": False}))
            return
        results = []
        for i in items:
            body = {k: i[k] for k in ("name", "cidr", "shape", "tags") if k in i}
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, dir=os.environ.get("V0_TMP", "/tmp")) as f:
                json.dump(body, f)
                os.chmod(f.name, 0o644)
                req = f.name
            env = {}
            if i.get("parent_role"):
                env["CIC_DEMO_PARENT"] = "cic-ref:%s:%s" % (scope, names[i["parent_role"]])
            res = drive("create:" + i["kind"], env=env, req=req)
            os.unlink(req)
            ans = res.get("answer") or {}
            ok = res.get("http") == 200 and (ans.get("bound") or {}).get("bound") is True
            results.append({"role": i["role"], "kind": i["kind"], "http": res.get("http"), "bound": ok, "approval_digest": ans.get("approval_digest"),
                            "object": (ans.get("bound") or {}).get("object"), "answer": ans if not ok else None})
            if not ok:
                json.dump({"intent_commit": commit, "results": results, "complete": False}, open(a.out, "w"), indent=1)
                raise Refusal("the Relay did not create and bind %s (http %s); the run stops here" % (i["role"], res.get("http")))
        json.dump({"intent_commit": commit, "source_state_commit": idx["source_state_commit"], "results": results, "complete": True}, open(a.out, "w"), indent=1)
        print(json.dumps({"intent_commit": commit, "created": [r["role"] for r in results], "complete": True}))
    except Refusal as e:
        die(str(e))


if __name__ == "__main__":
    main()
