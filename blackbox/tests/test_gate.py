# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Regression tests of the run's gate (the exit status of the report group, the report's grading, the secret scan).

Each negative control was found by a reviewer of the pull request on the first version of the gate: a failed run that still exited 0, an archive that
failed the secret scan and was still checksummed, and 19 PASS out of empty results. The positive control shows that the gate can pass: a gate that only
ever fails would prove nothing. No container and no network are needed: the evidence is written by this test.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BB = os.path.abspath(os.path.join(HERE, ".."))
RUN_ALL = os.path.join(BB, "bin", "run_all.sh")
# the marker is assembled here so that this file itself does not contain the pattern the secret scan looks for
MARKER = "-----BEGIN " + "EC PRIVATE KEY-----"

STAGES = ["00-mock-tests", "01-observation-a", "01-observation-b", "01x-numeric-flex", "01x-numeric-micro", "02-04-03-drift-and-execute", "05-06-lifecycle",
          "05s-terminated-listed", "07-history-three", "07-history-two", "07-history-unsettled", "08-faults", "09a-build-verifiers", "09-offline-verification"]
RESULTS = ["bb01-a", "bb01-b", "bb01x-flex", "bb01x-micro", "bb02-04-03", "bb05-06", "bb05s", "bb07-three", "bb07-two", "bb07-unsettled"] + ["bb08/" + c for c in ("read", "w1", "w2", "w3", "w4", "w5")]


def wj(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(doc, f)


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.work, self.ev = os.path.join(t, "work"), os.path.join(t, "ev")
        os.makedirs(os.path.join(self.work, "artifacts"))
        open(os.path.join(self.work, "PINS.bb.env"), "w").write("X=1\n")
        open(os.path.join(self.work, "artifacts", "oracle-module.wasm"), "wb").write(b"\0asm")
        wj(os.path.join(self.work, "artifacts", "wasm-build.json"), {})
        os.makedirs(os.path.join(self.ev, "status"))
        open(os.path.join(self.ev, "status", "start-epoch"), "w").write("1800000000")

    def tearDown(self):
        self.tmp.cleanup()

    def stages(self, exits=None, skip=()):
        exits = exits or {}
        for s in STAGES:
            if s in skip:
                continue
            wj(os.path.join(self.ev, "status", s + ".json"), {"stage": s, "exit": exits.get(s, 1 if s == "07-history-unsettled" else 0), "seconds": 1})
        open(os.path.join(self.ev, "status", "00-mock-tests.log"), "w").write("OVERALL PASS (1 unit tests)\n")

    def results(self, checks):
        for r in RESULTS:
            doc = {"checks": checks}
            if r == "bb01-a":
                doc.update({"semantic": {"k": 1}, "objects": {}, "measurements": {}, "relay_audit": []})
            if r == "bb01-b":
                doc.update({"semantic": {"k": 1}})
            wj(os.path.join(self.ev, r, "result.json"), doc)
        wj(os.path.join(self.ev, "bb07-three", "result.json"), {"checks": checks})
        wj(os.path.join(self.ev, "bb09-offline.json"), {"checks": checks})

    def report_group(self):
        p = subprocess.run(["bash", RUN_ALL, self.work, self.ev, "report"], capture_output=True, text=True)
        rep = json.load(open(os.path.join(self.ev, "report.json")))
        return p.returncode, rep["counts"], p

    GOOD = [{"check": "a check", "result": "PASS", "expected": 1, "seen": 1}]

    def test_positive_control_all_pass(self):
        self.stages()
        self.results(self.GOOD)
        rc, counts, p = self.report_group()
        self.assertEqual((rc, counts["PASS"], counts["INCOMPLETE"], counts["FAIL"]), (0, 19, 0, 0), p.stdout + p.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.ev, "SHA256SUMS")))

    def publishable(self):
        return subprocess.run(["bash", os.path.join(BB, "bin", "publishable.sh"), self.ev], capture_output=True, text=True).returncode

    def test_publishable_is_proven_positively(self):
        self.stages()
        self.results(self.GOOD)
        self.report_group()
        self.assertEqual(self.publishable(), 0)
        # a file changed after the checksums were written
        with open(os.path.join(self.ev, "bb01-a", "result.json"), "a") as f:
            f.write(" ")
        self.assertNotEqual(self.publishable(), 0)

    def test_a_run_that_stopped_before_the_scan_is_not_publishable(self):
        # the runner died early (for example exit 2): no scan record, no checksums; the absence of exit status 3 must not make it publishable
        self.stages()
        self.results(self.GOOD)
        self.assertNotEqual(self.publishable(), 0)

    def test_a_refused_archive_is_not_publishable(self):
        self.stages()
        self.results(self.GOOD)
        with open(os.path.join(self.ev, "bb01-a", "leftover.txt"), "w") as f:
            f.write(MARKER + "\n")
        self.report_group()
        self.assertNotEqual(self.publishable(), 0)

    def test_nothing_was_run_is_not_a_pass(self):
        # no stage records, no results: every scenario INCOMPLETE and the run's exit status is not 0 (the first version lost the report's exit status)
        rc, counts, p = self.report_group()
        self.assertEqual((counts["INCOMPLETE"], counts["PASS"]), (19, 0))
        self.assertNotEqual(rc, 0)

    def test_secret_pattern_blocks_the_archive(self):
        self.stages()
        self.results(self.GOOD)
        with open(os.path.join(self.ev, "bb01-a", "leftover.txt"), "w") as f:
            f.write(MARKER + "\nnot a real key\n")
        rc, counts, p = self.report_group()
        self.assertEqual(rc, 3, p.stdout + p.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.ev, "SHA256SUMS")), "a refused archive must not be checksummed")

    def test_empty_results_are_not_19_pass(self):
        self.stages()
        self.results([])
        rc, counts, p = self.report_group()
        # T0 is graded from its stage and its log, not from a result file: it is the one scenario that legitimately passes here
        self.assertEqual((counts["PASS"], counts["INCOMPLETE"]), (1, 18))
        self.assertNotEqual(rc, 0)

    def test_nameless_or_unresolved_checks_are_not_pass(self):
        self.stages()
        self.results([{"result": "PASS"}, {"check": "x", "result": "MAYBE"}])
        rc, counts, p = self.report_group()
        self.assertEqual(counts["PASS"], 1)
        self.assertNotEqual(rc, 0)

    def test_a_missing_stage_record_is_incomplete_even_with_results(self):
        self.stages(skip=("05-06-lifecycle",))
        self.results(self.GOOD)
        rc, counts, p = self.report_group()
        self.assertEqual(counts["INCOMPLETE"], 1)
        self.assertNotEqual(rc, 0)

    def test_a_crashed_stage_with_passing_checks_is_incomplete(self):
        self.stages(exits={"02-04-03-drift-and-execute": 1})
        self.results(self.GOOD)
        rc, counts, p = self.report_group()
        self.assertEqual(counts["INCOMPLETE"], 1)
        self.assertNotEqual(rc, 0)

    def test_the_negative_control_stage_must_actually_refuse(self):
        # the unsettled-subnet control is expected to end with exit 1; a 0 there means the run did not do what the control says
        self.stages(exits={"07-history-unsettled": 0})
        self.results(self.GOOD)
        rc, counts, p = self.report_group()
        self.assertEqual(counts["INCOMPLETE"], 1)
        self.assertNotEqual(rc, 0)

    def test_a_failed_check_fails_the_run(self):
        self.stages()
        self.results(self.GOOD)
        wj(os.path.join(self.ev, "bb05s", "result.json"), {"checks": [{"check": "c", "result": "FAIL", "expected": 1, "seen": 2}]})
        rc, counts, p = self.report_group()
        self.assertEqual(counts["FAIL"], 1)
        self.assertNotEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
