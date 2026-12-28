# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Offline tests of the runner preflight and log comparison."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
F04 = HERE / "expected" / "f04"


class ReproductionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def test_missing_reference_stops_before_docker(self):
        shutil.copy(HERE / "reproduce.sh", self.work)
        shutil.copytree(HERE / "baselines", self.work / "baselines")
        expected = self.work / "expected" / "f04"
        shutil.copytree(F04, expected)
        (expected / "07-lifecycle.log").unlink()
        result = subprocess.run(
            ["bash", "-c", "docker() { return 1; }; source ./reproduce.sh", "reproduce.sh", "f04"],
            cwd=self.work, capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("REPRODUCTION: INCOMPLETE", result.stderr)
        self.assertIn("07-lifecycle.log", result.stderr)

    def compare(self, name, change, status):
        recorded = F04 / name
        lines = recorded.read_text().splitlines()
        change(lines)
        actual = self.work / "actual.log"
        actual.write_text("\n".join(lines) + "\n")
        result = subprocess.run(
            [sys.executable, "-I", str(HERE / "compare.py"), str(recorded), str(actual)],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)

    def test_lifecycle_order(self):
        def swap_deletes(lines):
            i, j = [next(k for k, line in enumerate(lines) if action in line)
                    for action in ("delete-instance-ok", "delete-subnet-ok")]
            lines[i], lines[j] = lines[j], lines[i]

        for name in ("07-lifecycle.log", "08-adoption-lifecycle.log"):
            with self.subTest(name=name):
                self.compare(name, swap_deletes, 1)

    def test_hash_sorted_packages(self):
        def swap_packages(lines):
            lines[1], lines[2] = lines[2], lines[1]

        self.compare("09-packages-verify.log", swap_packages, 0)

    def test_duplicate_package(self):
        self.compare("09-packages-verify.log", lambda lines: lines.insert(1, lines[1]), 1)


if __name__ == "__main__":
    unittest.main()
