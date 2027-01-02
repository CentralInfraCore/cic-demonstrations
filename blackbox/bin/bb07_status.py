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
print(json.dumps({"checks": rows, "check_summary": {"pass": sum(r["result"] == "PASS" for r in rows), "fail": sum(r["result"] == "FAIL" for r in rows)}}, indent=1))
sys.exit(0 if all(r["result"] == "PASS" for r in rows) else 1)
