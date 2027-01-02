# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Collects and reads what a run left: the Relay's packages, the provider's audit, the provider's state. Judges nothing."""
import hashlib
import json
import os
import subprocess

from bbclient import Ctl, HARNESS


def sha(b):
    return "sha256:" + hashlib.sha256(b).hexdigest()


def copy_relay_state(env, out, suffix="relay"):
    """Copy /run-demo/state (packages, ledger) out of the running Relay into <out>/state."""
    os.makedirs(out, exist_ok=True)
    p = subprocess.run(["docker", "exec", "cic-demo-" + suffix, "tar", "-C", "/run-demo", "-cf", "-", "state"], capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", out], input=p.stdout, check=True)
    return os.path.join(out, "state")


def host_records(state):
    d = os.path.join(state, "packages", "host-log")
    recs = []
    for f in sorted(os.listdir(d)):
        if f.endswith(".record.json"):
            recs.append(json.load(open(os.path.join(d, f))))
    return sorted(recs, key=lambda r: r["seq"])


def observation_object(state, digest):
    h = digest.split(":")[1]
    with open(os.path.join(state, "packages", "observation-objects", h), "rb") as f:
        return f.read()


def audit_records(env):
    st, body = Ctl(env).call("GET", "/ctl/audit")
    return [json.loads(x) for x in body["lines"]]


def export(env):
    return Ctl(env).call("GET", "/ctl/export")[1]


def packages_verify(env, out):
    """The existing offline package verifier of the harness (m5verify, under the policy of each kind)."""
    r = subprocess.run([os.path.join(HARNESS, "measure", "packages-verify.sh"), env.release, "relay", out], env=env.proc_env(), capture_output=True, text=True, timeout=900)
    rows = []
    tsv = os.path.join(out, "packages.tsv")
    if os.path.exists(tsv):
        for line in open(tsv):
            f = line.rstrip("\n").split("\t")
            rows.append({"package": f[0], "kind": f[1], "owner": f[2], "verdict": f[3], "roles": f[4]})
    return rows, r.stdout + r.stderr


def ledger_snapshot(suffix="relay"):
    """What a refused step must leave unchanged on the Relay side: the digest of the ledger files and the number of packages."""
    r = subprocess.run(["docker", "exec", "cic-demo-" + suffix, "sh", "-c", "cat /run-demo/state/ledger/approvals.* 2>/dev/null | sha256sum | cut -c1-16; ls /run-demo/state/packages 2>/dev/null"],
                       capture_output=True, text=True, check=True)
    lines = r.stdout.split()
    return {"ledger": lines[0], "packages": sorted(lines[1:])}
