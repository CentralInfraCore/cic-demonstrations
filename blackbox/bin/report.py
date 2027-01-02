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
    if not isinstance(checks, list) or not checks or not all(isinstance(c, dict) and c.get("result") in ("PASS", "FAIL") and c.get("check") for c in checks):
        scen.append({"id": sid, "title": title, "status": "INCOMPLETE", "reason": "the result has no checks, or a check without a name and a PASS/FAIL result", "checks": [], "finding": finding})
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
add("BB-01x/flex", "numbers in the provider's answer, Flex launch profile: host projection and composed step input, 2 and 2.0 (expected refusals are negative controls)", checks_of("bb01x-flex/result.json"), finding="BB-F4")
add("BB-01x/micro", "an integer in a projected member (sourceDetails.bootVolumeSizeInGBs): read without and with it", checks_of("bb01x-micro/result.json"), finding="BB-F4")
add("BB-02/03/04", "external drift, authorized execute, unauthorized execute", checks_of("bb02-04-03/result.json"))
add("BB-05/06", "dependency protection; external delete, binding end, re-creation", checks_of("bb05-06/result.json"))
add("BB-05s", "a terminated Subnet the provider keeps listed: the Relay refuses the VCN delete (the other listing behaviour; the default is BB-05)", checks_of("bb05s/result.json"), finding="BB-F5")
add("BB-07", "history reconstruction D1-D6 on VCN, Subnet and Instance (baseline 09 orchestration, provider-generated identifiers, chained signatures)", (load("bb07-three/result.json") or {}).get("checks"))
add("BB-07b", "history reconstruction D1-D6 on VCN and Subnet only", (load("bb07-two/result.json") or {}).get("checks"))
add("BB-07u", "negative control: the launch of the instance on a subnet that is still PROVISIONING is refused by the provider", (load("bb07-unsettled/result.json") or {}).get("checks"))
for c in ("read", "w1", "w2", "w3", "w4", "w5"):
    add("BB-08/" + c, "provider faults: " + ("reads and listing" if c == "read" else "write fault " + c), checks_of("bb08/%s/result.json" % c))
add("BB-09", "offline verification of the kept evidence with the existing verifiers", (load("bb09-offline.json") or {}).get("checks"))
# the comparison of the two runs is only as good as the two runs it compares
_by = {s["id"]: s for s in scen}
if _by["BB-01="]["status"] == "PASS" and any(_by[i]["status"] not in ("PASS", "FAIL") for i in ("BB-01a", "BB-01b")):
    _by["BB-01="]["status"] = "INCOMPLETE"
    _by["BB-01="]["reason"] = "one of the two runs it compares has no graded result"

# The stage that produced each scenario, and the exit status it must have had. A scenario's result is not believed without its stage: a stage that is
# missing, that ended with a status other than expected, or that failed while every check passed makes the scenario INCOMPLETE. The one stage that is
# expected to refuse is the negative control of the unsettled subnet (the Relay's create is refused by the provider, the run stops there by design).
STAGES = {"T0": ["00-mock-tests"], "BB-01a": ["01-observation-a"], "BB-01b": ["01-observation-b"], "BB-01=": ["01-observation-a", "01-observation-b"],
          "BB-01x/flex": ["01x-numeric-flex"], "BB-01x/micro": ["01x-numeric-micro"], "BB-02/03/04": ["02-04-03-drift-and-execute"], "BB-05/06": ["05-06-lifecycle"],
          "BB-05s": ["05s-terminated-listed"], "BB-07": ["07-history-three"], "BB-07b": ["07-history-two"], "BB-07u": ["07-history-unsettled"],
          "BB-09": ["09a-build-verifiers", "09-offline-verification"]}
for c in ("read", "w1", "w2", "w3", "w4", "w5"):
    STAGES["BB-08/" + c] = ["08-faults"]
EXPECTED_EXIT = {"07-history-unsettled": (1,)}   # every other stage must end with 0
for s in scen:
    if s["status"] not in ("PASS", "FAIL"):
        continue
    why = None
    for st in STAGES.get(s["id"], ["<no stage is defined for this scenario>"]):
        if st not in stages:
            why = "the stage %s left no record" % st
            break
        ok = EXPECTED_EXIT.get(st, (0,))
        if stages[st]["exit"] not in ok and not (s["status"] == "FAIL" and stages[st]["exit"] == 1):
            why = "the stage %s ended with exit %s (expected %s)" % (st, stages[st]["exit"], "/".join(map(str, ok)))
            break
    if why:
        s["status"] = "INCOMPLETE"
        s["reason"] = why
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
a = load("bb01-a/result.json")
if a:
    def j(x):
        return json.dumps(x, sort_keys=True)
    cm = ["# BB-01 per-object comparison (run a)", "",
          "Six views of each object: the mock's actual state, the raw provider response the Relay kept, the CIC observed state, the effective configuration, the semantic projection by the registry's general schema correspondence, and the existing verifier's result.", ""]
    for kind, o in a["objects"].items():
        cm += ["## %s `%s`" % (kind, o["id"]), "",
               "- adoption: %s" % j(o["adopt"][:2]),
               "- mock actual lifecycle: %s; raw response kept by the Relay equals the mock's actual state: **%s**; provider audit digest of the answer equals the kept bytes: **%s** (`%s`)" % (o.get("mock_actual_lifecycle"), o.get("raw_equals_mock_actual"), o.get("provider_audit_response_digest_matches_raw"), o.get("raw_sha256")),
               "- CIC observed state: `%s`" % j(o.get("cic_observed")),
               "- recorded vector (expected observed state): `%s` -> equal: **%s**" % (j(o.get("expected_observed")), o.get("cic_observed_equals_expected")),
               "- effective configuration differs from the mock's actual members: `%s`; members only in the effective configuration: `%s`; actual members not in it: `%s`" % (j(o.get("effective_config_differs_from_actual")), j(o.get("effective_config_members_not_in_actual")), j(o.get("actual_members_not_in_effective_config"))),
               "- semantic projection (registry correspondence): config `%s`, state `%s`, coverage `%s`" % (j((o.get("registry_projection") or {}).get("config")), j((o.get("registry_projection") or {}).get("state")), j((o.get("registry_projection") or {}).get("coverage"))),
               "- verdict object: **%s**; existing verifier: `%s`" % (o.get("verdict_object"), o.get("verifier_line")), ""]
    cm += ["## Semantic grading", ""] + ["- %s: %s" % (k, v) for k, v in a.get("semantic_grading", {}).items()] + ["", "## Separate measurements", "", "```", json.dumps(a["measurements"], indent=1, sort_keys=True), "```", "", "## Relay audit during observation (provider's own audit)", "", "`%s`" % j(a["relay_audit"]), ""]
    open(os.path.join(ev, "comparison-bb01.md"), "w").write("\n".join(cm))
print("\n".join(md[:14 + len(scen)]))
# a scenario that is required cannot be skipped: only an all-PASS report is a pass
sys.exit(0 if counts["PASS"] == len(scen) and len(scen) == len(STAGES) else 1)
