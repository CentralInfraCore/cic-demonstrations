#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verify the chained signatures of the state and intent branches of a run, offline.

  v0_verify_chain.py --iac <repo> [--branch state --branch intent] [--trusted-key <base64-DER-pubkey-file>] [--expect-head state=<oid>]

Every commit back to the root must carry a v5-chain signature that verifies against the commit as it is (tree, parent, branch, message, key). With a
trusted key the signer must be that key. The intent branch is also linked to the state branch: each intent names a source state commit that must be on
the verified state branch. Exit 0 = all verify, 1 = a problem (named), 2 = bad use.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
from v0chain import _git, public_key_of_certificate, verify_chain  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--iac", required=True)
    ap.add_argument("--branch", action="append")
    ap.add_argument("--trusted-key", help="file with one base64 DER public key per line")
    ap.add_argument("--trusted-cert", action="append", default=[], help="PEM certificate whose public key is trusted (the issuer's certificate)")
    ap.add_argument("--expect-head", action="append", default=[], help="branch=oid")
    a = ap.parse_args()
    branches = a.branch or ["state", "intent"]
    trusted = None
    if a.trusted_key:
        trusted = {ln.strip() for ln in open(a.trusted_key) if ln.strip()}
    for c in a.trusted_cert:
        trusted = (trusted or set()) | {public_key_of_certificate(open(c).read())}
    heads = dict(h.split("=", 1) for h in a.expect_head)
    out, ok = {}, True
    for b in branches:
        r = verify_chain(a.iac, b, trusted, heads.get(b))
        out[b] = r
        ok &= r["ok"]
    # the intent is bound to the state: every source state commit must be an ancestor-or-equal of the (verified) state head
    if "intent" in out and "state" in out and out["intent"]["count"] and out["state"]["head"]:
        try:
            on_state = set(_git(a.iac, "rev-list", out["state"]["head"]).decode().split())
            for oid in _git(a.iac, "rev-list", "refs/heads/intent").decode().split():
                src = json.loads(_git(a.iac, "show", "%s:intent/INTENT.json" % oid))["source_state_commit"]
                if src not in on_state:
                    out["intent"]["problems"].append("%s: its source state commit %s is not on the state branch" % (oid[:12], src[:12]))
                    out["intent"]["ok"] = ok = False
        except Exception as e:  # a missing or unreadable INTENT.json is a problem, not a crash
            out["intent"]["problems"].append("the intent link could not be read: %s" % e)
            out["intent"]["ok"] = ok = False
    print(json.dumps(out, indent=1))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
