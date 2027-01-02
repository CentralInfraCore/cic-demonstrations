#!/usr/bin/env python3
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Grades a BB-07 run directory from what the existing orchestration recorded (its log and its offline verification). Judges nothing itself.

usage: bb07_status.py <run-dir> <kinds: two|three>  -> prints a JSON result with checks, exit 0 when every check passes
"""
import json
import os
import re
import sys

run, kinds = sys.argv[1], sys.argv[2]
log = open(os.path.join(run, "log.txt")).read() if os.path.exists(os.path.join(run, "log.txt")) else ""
rows = []


def chk(name, ok, expected, seen):
    rows.append({"check": name, "result": "PASS" if ok else "FAIL", "expected": expected, "seen": seen})


if kinds == "unsettled":
    # negative control: the provider keeps its own settle rule, so the launch on a subnet that is still PROVISIONING is refused by the provider
    aud = [json.loads(x) for x in open(os.path.join(run, "out", "provider-relay-audit.jsonl")) if x.startswith("{")] if os.path.exists(os.path.join(run, "out", "provider-relay-audit.jsonl")) else []
    posts = [a for a in aud if a.get("method") == "POST"]
    inst = [a for a in posts if a.get("operation") == "core.LaunchInstance"]
    ex = json.load(open(os.path.join(run, "out", "execute.json"))) if os.path.exists(os.path.join(run, "out", "execute.json")) else {"results": []}
    res = {r["kind"]: r for r in ex.get("results", [])}
    chk("BB-07u the run stopped at the instance (the scenario's own refusal of the execution)", "FAILED: execution" in log, "FAILED: execution", log.rstrip().splitlines()[-1:] if log else None)
    chk("BB-07u the provider refused the launch on the unsettled subnet (409 IncorrectState) and changed nothing", len(inst) == 1 and inst[0]["status"] == 409 and (inst[0].get("error") or {}).get("code") == "IncorrectState" and not inst[0]["write_applied"], "one POST LaunchInstance, 409 IncorrectState, not applied", [{"status": a["status"], "error": a.get("error"), "applied": a["write_applied"]} for a in inst])
    chk("BB-07u the VCN and the Subnet were created and bound before it", res.get("vcn", {}).get("bound") is True and res.get("subnet", {}).get("bound") is True, "vcn and subnet bound", {k: v.get("bound") for k, v in res.items()})
    chk("BB-07u the Relay did not bind an instance (CREATE_NOT_BINDABLE, HTTP 422)", res.get("instance", {}).get("bound") is False and res.get("instance", {}).get("http") == 422 and "CREATE_NOT_BINDABLE" in json.dumps(res.get("instance", {}).get("answer")), "unbound, 422 CREATE_NOT_BINDABLE", {"http": res.get("instance", {}).get("http"), "bound": res.get("instance", {}).get("bound")})
    print(json.dumps({"checks": rows, "check_summary": {"pass": sum(r["result"] == "PASS" for r in rows), "fail": sum(r["result"] == "FAIL" for r in rows)}}, indent=1))
    sys.exit(0 if all(r["result"] == "PASS" for r in rows) else 1)
chk("BB-07 the run reached its end", log.rstrip().endswith("done"), "done", log.rstrip().splitlines()[-1:] if log else None)
chk("BB-07 no provider write by the Relay through D3", "provider writes by the Relay through D3: 0" in log, "0", re.findall(r"through D3: (\d+)", log))
chk("BB-07 no provider write by the Relay through D4 (the bindings ended without a write)", "provider writes by the Relay through D4: 0" in log, "0", re.findall(r"through D4: (\d+)", log))
chk("BB-07 no provider write after the dry run", "provider writes after the dry run: 0" in log, "0", re.findall(r"dry run: (\d+)", log))
n = 2 if kinds == "two" else 3
m = re.findall(r"in total: (\d+)", log)
chk("BB-07 D6: the Relay's provider writes in total equal the creates (provider audit)", m == [str(n)], str(n), m)
chk("BB-07 ending the VCN before its dependents is refused", "ending the VCN before its dependents: http=422 code=HAS_DEPENDENTS" in log, "422 HAS_DEPENDENTS", re.findall(r"before its dependents: (.*)", log))
chk("BB-07 the restored state equals the selected state (MATCH, no mismatches)", "selected-versus-restored: MATCH []" in log, "MATCH []", re.findall(r"selected-versus-restored: (.*)", log))
pk = re.findall(r"packages:\s+(\d+) ACCEPTED\s*$", log, re.M)
chk("BB-07 the existing offline package verifier accepts every package", bool(pk) and "REFUSED" not in log.split("== Offline verification")[-1].split("\n", 2)[1], "all ACCEPTED", re.findall(r"packages: (.*)", log))
chk("BB-07 every ending is verified (no problems)", '"problems": []' in log, '"problems": []', re.findall(r'\{"endings".*', log))
if os.path.exists(os.path.join(run, "out", "chain-verify.json")):
    chk("BB-07 chained signatures: valid chain verifies, tampered copy is refused", "verification exit 1 (it must be 1)" in log and "ok= True" in log, "valid ok, tampered exit 1", re.findall(r"chain verification.*|tampered copy.*", log))
ids_p, fin_p = os.path.join(run, "out", "world-ids.json"), os.path.join(run, "out", "final-ids.json")
if os.path.exists(ids_p) and os.path.exists(fin_p) and os.path.getsize(fin_p) > 0:
    old, new = json.load(open(ids_p)), json.load(open(fin_p))
    fixed = {"vcn": "ocid1.vcn.oc1.eu-frankfurt-1.demovcn00000001", "subnet": "ocid1.subnet.oc1.eu-frankfurt-1.demosubnet0000001", "instance": "ocid1.instance.oc1.eu-frankfurt-1.demoinstance000001"}
    kinds_run = [k for k in ("vcn", "subnet", "instance") if k in old]
    chk("BB-07 the objects stood under provider-generated identifiers, not the demonstration's fixed ones", all(old[k] != fixed[k] for k in kinds_run), "none equals the fixed identifier", {k: old[k][-12:] for k in kinds_run})
    chk("BB-07 after D6 exactly one live object of each kind stands, under a NEW identifier (not the deleted one)", all(len(new.get(k, [])) == 1 and new[k][0] != old[k] for k in kinds_run), "one live object per kind, new id", {k: [x[-12:] for x in new.get(k, [])] for k in kinds_run})
print(json.dumps({"checks": rows, "check_summary": {"pass": sum(r["result"] == "PASS" for r in rows), "fail": sum(r["result"] == "FAIL" for r in rows)}}, indent=1))
sys.exit(0 if all(r["result"] == "PASS" for r in rows) else 1)
