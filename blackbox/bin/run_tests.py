#!/usr/bin/env python3
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Run every check of the mock and report PASS, FAIL, SKIP or INCOMPLETE per check and overall.

  run_tests.py [--registry DIR] [--sdk-core DIR] [--out FILE]

The unit suites need nothing. The pin check needs a cic-schema-registry checkout and the contract check needs the pinned SDK's core
directory; when one is not given that check is INCOMPLETE, and an INCOMPLETE check means the run is not a PASS. A skipped test is also
not a PASS. Exit status 0 only for PASS.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")


def run(cmd):
    t = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr, round(time.time() - t, 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--registry")
    ap.add_argument("--sdk-core")
    ap.add_argument("--out")
    a = ap.parse_args()
    results = []
    for f in sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py"))):
        rc, out, secs = run([sys.executable, "-B", f])
        m = re.search(r"Ran (\d+) tests?", out)
        n = int(m.group(1)) if m else 0
        skipped = re.search(r"skipped=(\d+)", out)
        if rc != 0 or not m:
            state = "FAIL"
        elif skipped:
            state = "SKIP"
        else:
            state = "PASS"
        results.append({"check": "tests/" + os.path.basename(f), "state": state, "tests": n, "seconds": secs})
        if state != "PASS":
            print(out[-3000:])
    for name, script, arg in (("bin/check_pins.py", "check_pins.py", a.registry), ("bin/check_sdk_contract.py", "check_sdk_contract.py", a.sdk_core)):
        if not arg:
            results.append({"check": name, "state": "INCOMPLETE", "reason": "input directory not given"})
            continue
        rc, out, secs = run([sys.executable, "-B", os.path.join(HERE, script), arg] + ([a.sdk_core] if script == "check_pins.py" and a.sdk_core else []))
        m = re.search(r"checked (\d+) \S+, (\d+) differences", out)
        results.append({"check": name, "state": "PASS" if rc == 0 and m and m.group(2) == "0" else "FAIL", "items": int(m.group(1)) if m else 0, "seconds": secs})
        if results[-1]["state"] != "PASS":
            print(out[-3000:])
    # every script of the black-box environment parses (a scenario that does not parse would only show up as a missing result in the long run)
    bad = []
    for root, _d, files in os.walk(ROOT):
        if os.sep + "results" in root or "__pycache__" in root:
            continue
        for fn in files:
            path = os.path.join(root, fn)
            if fn.endswith(".py"):
                try:
                    compile(open(path).read(), path, "exec")
                except SyntaxError as e:
                    bad.append("%s: %s" % (os.path.relpath(path, ROOT), e))
            elif fn.endswith(".sh"):
                if subprocess.run(["bash", "-n", path], capture_output=True).returncode != 0:
                    bad.append(os.path.relpath(path, ROOT))
    results.append({"check": "syntax of every .py and .sh", "state": "FAIL" if bad else "PASS", "items": len(bad)})
    if bad:
        print("\n".join(bad))
    states = [r["state"] for r in results]
    overall = "FAIL" if "FAIL" in states else "INCOMPLETE" if "INCOMPLETE" in states else "SKIP" if "SKIP" in states else "PASS"
    report = {"overall": overall, "results": results, "tests": sum(r.get("tests", 0) for r in results)}
    for r in results:
        print("%-11s %-32s %s" % (r["state"], r["check"], r.get("tests", r.get("items", ""))))
    print("OVERALL", overall, "(%d unit tests)" % report["tests"])
    if a.out:
        with open(a.out, "w") as f:
            json.dump(report, f, indent=1, sort_keys=True)
    return 0 if overall == "PASS" else 1


sys.exit(main())
