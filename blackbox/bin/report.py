#!/usr/bin/env python3
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""The report of a black-box run: PASS, FAIL, SKIP and INCOMPLETE are kept apart, and a finding is named next to the check that measured it.

usage: report.py <evidence-dir>   -> writes report.json and report.md
"""
import json
import os
import sys

ev = sys.argv[1]
FINDINGS_OF = {  # a check (by prefix) that is a measurement of a named finding: it keeps its PASS/FAIL, the finding is named next to it
    "01-observation-float": "BB-F4",
    "05s-terminated-listed": "BB-F5",
    "02-04-03-drift-and-execute": None,
}
scen = []


def load(rel):
    p = os.path.join(ev, rel)
    return json.load(open(p)) if os.path.exists(p) else None


def add(sid, title, checks, finding=None, skip=None, note=None):
    if skip:
        scen.append({"id": sid, "title": title, "status": "SKIP", "reason": skip, "checks": [], "finding": finding})
        return
    if checks is None:
        scen.append({"id": sid, "title": title, "status": "INCOMPLETE", "reason": "no result was produced", "checks": [], "finding": finding})
        return
    fails = [c for c in checks if c["result"] != "PASS"]
    scen.append({"id": sid, "title": title, "status": "FAIL" if fails else "PASS", "pass": len(checks) - len(fails), "fail": len(fails), "failed_checks": fails, "finding": finding, "note": note, "checks": checks})


# stage exit codes: a scenario whose stage crashed is INCOMPLETE even when it left a partial result
stages = {}
sd = os.path.join(ev, "status")
for f in sorted(os.listdir(sd)) if os.path.isdir(sd) else []:
    if f.endswith(".json"):
        d = json.load(open(os.path.join(sd, f)))
        stages[d["stage"]] = d


def checks_of(rel):
    d = load(rel)
    return d["checks"] if d and "checks" in d else None


mt = stages.get("00-mock-tests")
tlog = open(os.path.join(sd, "00-mock-tests.log")).read() if os.path.exists(os.path.join(sd, "00-mock-tests.log")) else ""
scen.append({"id": "T0", "title": "mock tests, pin check, SDK contract check", "status": "PASS" if mt and mt["exit"] == 0 and "OVERALL PASS" in tlog else ("INCOMPLETE" if "INCOMPLETE" in tlog or not mt else "FAIL"),
             "checks": [], "note": tlog.strip().splitlines()[-1] if tlog.strip() else ""})
add("BB-01a", "observation of VCN, Subnet, Instance (integer numbers), run a", checks_of("bb01-a/result.json"))
add("BB-01b", "observation, independent second run", checks_of("bb01-b/result.json"))
a, b = load("bb01-a/result.json"), load("bb01-b/result.json")
same = a and b and json.dumps(a["semantic"], sort_keys=True) == json.dumps(b["semantic"], sort_keys=True)
add("BB-01=", "two independent runs give the same semantic result", None if not (a and b) else [{"check": "semantic equality of run a and run b (observed state, verdicts, effective configuration, registry projection, measurements, Relay audit counts)", "result": "PASS" if same else "FAIL", "expected": "equal", "seen": "equal" if same else "different"}])
add("BB-01f", "observation with whole numbers written as 2.0 (sensitivity)", checks_of("bb01-float/result.json"), finding="BB-F4")
add("BB-02/03/04", "external drift, authorized execute, unauthorized execute", checks_of("bb02-04-03/result.json"))
add("BB-05/06", "dependency protection; external delete, binding end, re-creation", checks_of("bb05-06/result.json"))
add("BB-05s", "terminated Subnet kept listed by the provider (sensitivity)", checks_of("bb05s/result.json"), finding="BB-F5")
add("BB-07", "history reconstruction D1-D6 on VCN and Subnet (baseline 09 orchestration)", (load("bb07-two/result.json") or {}).get("checks"))
add("BB-07i", "history reconstruction with the Instance", None, skip="the demonstration driver's synthetic create-instance body is rejected by an API-conformant provider (finding BB-F3)", finding="BB-F3")
for c in ("read", "w1", "w2", "w3", "w4", "w5"):
    add("BB-08/" + c, "provider faults: " + ("reads and listing" if c == "read" else "write fault " + c), checks_of("bb08/%s/result.json" % c))
add("BB-09", "offline verification of the kept evidence with the existing verifiers", (load("bb09-offline.json") or {}).get("checks"))
for s in scen:
    sid = s["id"]
    st = {"BB-01a": "01-observation-a", "BB-01b": "01-observation-b", "BB-01f": "01-observation-float", "BB-02/03/04": "02-04-03-drift-and-execute", "BB-05/06": "05-06-lifecycle", "BB-05s": "05s-terminated-listed", "BB-07": "07-history", "BB-09": "09-offline-verification"}.get(sid)
    if st and st in stages and stages[st]["exit"] not in (0, 1) and s["status"] in ("PASS", "FAIL"):
        s["status"] = "INCOMPLETE"
        s["reason"] = "the stage ended with exit %s" % stages[st]["exit"]
counts = {k: sum(1 for s in scen if s["status"] == k) for k in ("PASS", "FAIL", "SKIP", "INCOMPLETE")}
run = load("meta/run.json") or {}
rep = {"counts": counts, "scenarios": scen, "run": run}
json.dump(rep, open(os.path.join(ev, "report.json"), "w"), indent=1, sort_keys=True)
md = ["# OCI black-box run", "", "WASM sha256 `%s`, mock %s, catalog `%s`, duration %ss, runner git `%s`" % (run.get("oracle_module_wasm_sha256"), run.get("mock_version"), run.get("catalog_digest"), run.get("duration_seconds"), run.get("runner", {}).get("git_head")), "",
      "PASS %d | FAIL %d | SKIP %d | INCOMPLETE %d" % (counts["PASS"], counts["FAIL"], counts["SKIP"], counts["INCOMPLETE"]), "", "| id | status | checks | finding | title |", "|---|---|---|---|---|"]
for s in scen:
    md.append("| %s | %s | %s | %s | %s |" % (s["id"], s["status"], ("%d/%d" % (s.get("pass", 0), s.get("pass", 0) + s.get("fail", 0))) if "pass" in s else "-", s.get("finding") or "", s["title"] + ((" - " + s["reason"]) if s.get("reason") else "")))
md.append("")
for s in scen:
    for c in s.get("failed_checks", []):
        md.append("- %s FAIL: %s | expected %s | seen %s" % (s["id"], c["check"], json.dumps(c["expected"])[:160], json.dumps(c["seen"])[:240]))
open(os.path.join(ev, "report.md"), "w").write("\n".join(md) + "\n")
print("\n".join(md[:14 + len(scen)]))
sys.exit(0 if counts["FAIL"] == 0 and counts["INCOMPLETE"] == 0 else 1)
