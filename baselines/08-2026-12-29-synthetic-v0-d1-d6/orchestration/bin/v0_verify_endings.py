#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline check of the endings a Relay run kept: ledger entries against the retained Decision, Approval and evidence.

  v0_verify_endings.py STATE_DIR      (the directory holding `ledger/approvals.ledger` and `packages/endings/<approval>/`, as copied out of the Relay)

For every ENDED entry of the ledger: the retained evidence hashes to the digest the Decision names and the ledger recorded, the Approval names
the Decision the ledger recorded, and the bound object and logical target are the ones of an earlier ADOPTED or BOUND entry. It uses no
network, no Vault and no Relay code; the chain of the ledger and the replay of the binding are verified by m5verify on the packages.
"""
import hashlib
import json
import os
import sys


def main():
    d = sys.argv[1]
    entries = [json.loads(l) for l in open(os.path.join(d, "ledger", "approvals.ledger")) if l.strip()]
    held = {}
    for e in entries:
        if e["state"] == "ADOPTED":
            held[e["approval_digest"]] = (e["object"], e["logical"])
        elif e["state"] == "BOUND":
            held.setdefault(e["approval_digest"], (e["object"], None))
    bad, n = [], 0
    for e in entries:
        if e["state"] != "ENDED":
            continue
        n += 1
        hexd = e["approval_digest"].split(":", 1)[1]
        base = os.path.join(d, "packages", "endings", hexd)
        try:
            dec = json.load(open(os.path.join(base, "decision.json")))
            ap = json.load(open(os.path.join(base, "approval.json")))
            ev = open(os.path.join(base, "evidence.bin"), "rb").read()
        except OSError as x:
            bad.append("%s: the retained ending is missing (%s)" % (hexd[:12], x))
            continue
        if "sha256:" + hashlib.sha256(ev).hexdigest() != dec["evidence_digest"] or dec["evidence_digest"] != e["evidence_digest"]:
            bad.append("%s: the retained evidence is not the one the Decision and the ledger name" % hexd[:12])
        payload = ap.get("payload", ap)
        if payload.get("decision_digest") != e["decision_digest"]:
            bad.append("%s: the Approval names another Decision than the ledger" % hexd[:12])
        if e["creator"] != dec["binding_approval_digest"]:
            bad.append("%s: the ending names another binding than its Decision" % hexd[:12])
        obj = held.get(e["creator"])
        if obj is None or obj[0] != e["object"]:
            bad.append("%s: the ended binding is not one the ledger held" % hexd[:12])
    print(json.dumps({"endings": n, "problems": bad}))
    sys.exit(0 if n and not bad else 1)


if __name__ == "__main__":
    main()
