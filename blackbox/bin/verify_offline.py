#!/usr/bin/env python3
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""BB-09: the existing offline verifiers over the archived evidence, with no Relay, no Vault and no provider running.

It runs the SAME verifiers as the scenarios (m5verify for the write, adoption, update and delete packages, o1verify through the pinned
scripts/wp4_verify_packages.py for the chains) over bytes read from the archive, and compares each outcome with what the scenario recorded online. It has no
verification logic of its own: a package is accepted or refused by those binaries only.

usage: verify_offline.py <evidence-root> <work-dir> [out.json]
"""
import hashlib
import json
import os
import subprocess
import sys
import pathlib

root = pathlib.Path(sys.argv[1]).resolve()
work = pathlib.Path(sys.argv[2]).resolve()
out_path = sys.argv[3] if len(sys.argv) > 3 else None
rt = work / "xdg" / "cic-demo"
M5 = rt / "bin" / "m5verify"
O1 = rt / "bin" / "o1verify"
relay_scripts = work / "src" / "relay" / "scripts"
sys.path.insert(0, str(relay_scripts))
sys.dont_write_bytecode = True
import wp4_verify_packages as wp4  # noqa: E402

rows = []


def chk(name, ok, expected, seen):
    rows.append({"check": name, "result": "PASS" if ok else "FAIL", "expected": expected, "seen": seen})


def strip(o):
    if isinstance(o, dict):
        return {k: strip(v) for k, v in o.items() if k not in ("checked_at",)}
    if isinstance(o, list):
        return [strip(x) for x in o]
    return o


def policy_for(cfg, obj):
    return cfg / ("package-policy.json" if obj == "vcn" else "%s-package-policy.json" % obj)


def m5(kind, pkg, pol):
    r = subprocess.run([str(M5), "--kind", kind, "--package", str(pkg), "--policy", str(pol)], capture_output=True, text=True)
    return r.returncode == 0


def kind_of(base):
    for pre, k in (("adoption-", "adoption"), ("binding-", "binding"), ("create-", "create")):
        if base.startswith(pre):
            return k
    if base.startswith("update-attempt-"):
        return None
    if base.startswith("update-"):
        return "update"
    if base.startswith("delete-attempt-") or base.startswith("resolution-"):
        return None
    if base.startswith("delete-"):
        return "delete"
    return None


scen = sorted(p.parent.parent for p in root.rglob("release/config") if (p.parent.parent / "relay" / "state" / "packages").is_dir())
chk("BB-09 the archive holds evidence to verify", bool(scen), "at least one scenario directory", [str(s.relative_to(root)) for s in scen])
for sd in scen:
    name = str(sd.relative_to(root))
    cfg = sd / "release" / "config"
    # (a) every package the Relay wrote, under the policy of its kind, as the online packages-verify did
    tsv = sd / "packages" / "packages.tsv"
    online = {}
    if tsv.exists():
        for line in tsv.read_text().splitlines():
            f = line.split("\t")
            online[f[0]] = f[3]
    for pkg in sorted((sd / "relay" / "state" / "packages").iterdir()):
        k = kind_of(pkg.name)
        if k is None or not (pkg / "manifest.json").exists():
            continue
        verdict = "REFUSED"
        for obj in ("vcn", "subnet", "instance"):
            if m5(k, pkg, policy_for(cfg, obj)):
                verdict = "ACCEPTED"
                break
        was = online.get(pkg.name)
        chk("BB-09 %s: %s package %s" % (name, k, pkg.name[:22]), verdict == was if was else verdict == "ACCEPTED", "same as online (%s)" % was, verdict)
    # (b) every chain the scenario verified online, verified again from the archived package directory
    for vd in sorted(sd.glob("verify-*")):
        vj, pk = vd / "verification.json", vd / "package"
        if not (vj.exists() and pk.is_dir()):
            continue
        recorded = json.loads(vj.read_text())
        base = vd.name[len("verify-"):]
        kind = next((t for t in base.split("-") if t in ("vcn", "subnet", "instance")), "vcn")
        extra = []
        for d in sorted((vd / "state" / "packages").glob("*")) if (vd / "state" / "packages").is_dir() else []:
            pkk = kind_of(d.name)
            if pkk is None or not (d / "manifest.json").exists():
                continue
            for obj in ("vcn", "subnet", "instance"):
                if m5(pkk, d, policy_for(cfg, obj)):
                    extra += ["--write-package", "%s:%s:%s" % (pkk, d, policy_for(cfg, obj))]
                    break
        prof = cfg / ("%s-profile.json" % kind)
        if kind != "vcn" and prof.exists():
            extra += ["--accept-effective-config-profile", "sha256:" + hashlib.sha256(prof.read_bytes()).hexdigest()]
        code, res = wp4.verify(pk.resolve(), O1, None, extra)
        a, b = strip(recorded["result"]), strip(res["result"])
        chk("BB-09 %s: chain %s verified again offline gives the recorded result" % (name, vd.name), a == b, "identical result (without checked_at)",
            {"evidence": b.get("evidence_verdict"), "acceptance": b.get("acceptance"), "full_acceptance": b.get("full_acceptance"), "same": a == b})
doc = {"checks": rows, "check_summary": {"pass": sum(r["result"] == "PASS" for r in rows), "fail": sum(r["result"] == "FAIL" for r in rows)}}
text = json.dumps(doc, indent=1, sort_keys=True)
if out_path:
    open(out_path, "w").write(text + "\n")
print(json.dumps(doc["check_summary"]))
for r in rows:
    if r["result"] != "PASS":
        print("FAIL", r["check"], json.dumps(r["seen"])[:300])
sys.exit(0 if doc["check_summary"]["fail"] == 0 else 1)
