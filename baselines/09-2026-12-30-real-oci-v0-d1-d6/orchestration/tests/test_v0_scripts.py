# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline tests of the promotion and of the intent check: no Relay, no provider, no network."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "lib"))
sys.path.insert(0, os.path.join(ROOT, "bin"))
import v0_execute_intent  # noqa: E402
from v0lib import MARKER_TAG, Refusal, canon, commit_on_branch, git, sha  # noqa: E402


def snapshot(label="S2", drop=None, extra_tag=True):
    """A synthetic snapshot of the three objects, with provider identifiers, etags and the marker tag the promotion must not copy."""
    objs = [
        {"role": "prod-vcn", "kind": "vcn", "provider_id": "ocid1.vcn.OLD", "revision": "etag-old", "observed_digest": "sha256:" + "1" * 64,
         "interaction_digest": "sha256:" + "2" * 64, "relations": [],
         "projection": {"name": "prod-vcn", "cidr": ["10.0.0.0/16"], "compartment": "scope", "tags.env": "prod", "tags.team": "net-a"}},
        {"role": "prod-subnet", "kind": "subnet", "provider_id": "ocid1.subnet.OLD", "revision": "etag-old", "observed_digest": "sha256:" + "3" * 64,
         "interaction_digest": "sha256:" + "4" * 64, "relations": [{"to_role": "prod-vcn", "relation": "subnet-in-vcn", "proof": "observed", "evidence": "x"}],
         "projection": {"name": "prod-subnet", "cidr": "10.0.1.0/24", "compartment": "scope", "vcn": "ocid1.vcn.OLD", "tags.env": "prod"}},
        {"role": "prod-instance", "kind": "instance", "provider_id": "ocid1.instance.OLD", "revision": "etag-old", "observed_digest": "sha256:" + "5" * 64,
         "interaction_digest": "sha256:" + "6" * 64, "relations": [{"to_role": "prod-subnet", "relation": "instance-in-subnet", "proof": "adoption", "evidence": "y"}],
         "projection": {"name": "prod-instance", "shape": "VM.Standard.E4.Flex", "availability_domain": "AD-1", "compartment": "scope", "tags.env": "stage"}},
    ]
    if extra_tag:
        objs[0]["projection"]["tags." + MARKER_TAG] = "sha256:marker"
    if drop:
        kind, field = drop
        for o in objs:
            if o["kind"] == kind:
                del o["projection"][field]
    return {"schema": "cic-v0-state-snapshot/1", "label": label, "relay_commit": "x", "launch_parameters_digest": None, "objects": objs, "absent": []}


def repo():
    d = tempfile.mkdtemp(prefix="v0t-")
    subprocess.run(["git", "init", "-q", d], check=True)
    return d


def add_state(d, m):
    return commit_on_branch(d, "state", {"snapshots/%s.json" % m["label"]: json.dumps(m, indent=1, sort_keys=True).encode() + b"\n"}, "state: " + m["label"])


def promote(d, commit):
    r = subprocess.run([sys.executable, os.path.join(ROOT, "bin", "v0_promote.py"), "--iac", d, "--state-commit", commit], capture_output=True, text=True)
    return r


class Promotion(unittest.TestCase):
    def test_the_same_state_commit_gives_the_same_tree(self):
        d = repo()
        sc = add_state(d, snapshot())
        trees = []
        for _ in range(2):
            r = promote(d, sc)
            self.assertEqual(r.returncode, 0, r.stderr)
            trees.append(json.loads(r.stdout)["tree"])
        self.assertEqual(trees[0], trees[1])

    def test_the_intent_carries_no_provider_identity_and_no_marker(self):
        d = repo()
        r = promote(d, add_state(d, snapshot()))
        c = json.loads(r.stdout)["intent_commit"]
        text = "".join(git(d, "show", "%s:%s" % (c, p)) for p in git(d, "ls-tree", "-r", "--name-only", c).split())
        for forbidden in ("OLD", "etag", "marker", "observed_digest", "interaction", "revision", "ocid1"):
            self.assertNotIn(forbidden, text, forbidden)
        vcn = json.loads(git(d, "show", c + ":intent/vcn.json"))
        self.assertEqual(vcn["tags"], {"env": "prod", "team": "net-a"})
        self.assertEqual(json.loads(git(d, "show", c + ":intent/instance.json"))["parent_role"], "prod-subnet")

    def test_a_missing_field_is_named_and_nothing_is_written(self):
        for drop, name in ((("vcn", "cidr"), "cidr"), (("instance", "shape"), "shape"), (("subnet", "name"), "name")):
            d = repo()
            r = promote(d, add_state(d, snapshot(drop=drop)))
            self.assertNotEqual(r.returncode, 0)
            self.assertIn(name, r.stderr)
            self.assertEqual(git(d, "rev-parse", "--verify", "--quiet", "refs/heads/intent", check=False).strip(), "")

    def test_an_absence_record_cannot_be_promoted(self):
        d = repo()
        m = snapshot(label="S4")
        m["objects"], m["absent"] = [], [{"role": "prod-vcn", "kind": "vcn"}]
        r = promote(d, add_state(d, m))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("absence", r.stderr)

    def test_a_commit_off_the_state_branch_is_refused(self):
        d = repo()
        add_state(d, snapshot())
        other = commit_on_branch(d, "elsewhere", {"snapshots/S9.json": json.dumps(snapshot("S9")).encode()}, "x")
        self.assertNotEqual(promote(d, other).returncode, 0)

    def test_history_is_only_extended(self):
        d = repo()
        c1 = json.loads(promote(d, add_state(d, snapshot("S1"))).stdout)["intent_commit"]
        c2 = json.loads(promote(d, add_state(d, snapshot("S2"))).stdout)["intent_commit"]
        self.assertEqual(git(d, "rev-parse", c2 + "^").strip(), c1)


class IntentCheck(unittest.TestCase):
    def test_a_promoted_intent_loads_and_an_edited_one_does_not(self):
        d = repo()
        c = json.loads(promote(d, add_state(d, snapshot())).stdout)["intent_commit"]
        idx, items = v0_execute_intent.load(d, c)
        self.assertEqual([i["kind"] for i in items], ["vcn", "subnet", "instance"])
        self.assertEqual(idx["order"], ["prod-vcn", "prod-subnet", "prod-instance"])
        # an edit by hand, committed on the intent branch
        edited = json.loads(git(d, "show", c + ":intent/vcn.json"))
        edited["tags"]["team"] = "net-b"
        c2 = commit_on_branch(d, "intent", {"intent/vcn.json": json.dumps(edited, indent=1, sort_keys=True).encode() + b"\n"}, "hand edit")
        with self.assertRaises(Refusal) as cm:
            v0_execute_intent.load(d, c2)
        self.assertIn("by hand", str(cm.exception))

    def test_an_intent_whose_snapshot_was_not_the_recorded_one_is_refused(self):
        d = repo()
        c = json.loads(promote(d, add_state(d, snapshot())).stdout)["intent_commit"]
        idx = json.loads(git(d, "show", c + ":intent/INTENT.json"))
        idx["source_snapshot_digest"] = "sha256:" + "0" * 64
        c2 = commit_on_branch(d, "intent", {"intent/INTENT.json": json.dumps(idx, indent=1, sort_keys=True).encode() + b"\n"}, "tamper")
        with self.assertRaises(Refusal):
            v0_execute_intent.load(d, c2)

    def test_an_intent_changed_together_with_its_digests_is_refused(self):
        # the negative control of the finding: the intent file AND the index digest are changed together, so every digest check agrees
        d = repo()
        c = json.loads(promote(d, add_state(d, snapshot())).stdout)["intent_commit"]
        edited = json.loads(git(d, "show", c + ":intent/vcn.json"))
        self.assertEqual(edited["tags"]["team"], "net-a")
        edited["tags"]["team"] = "net-b"
        raw = json.dumps(edited, indent=1, sort_keys=True).encode() + b"\n"
        idx = json.loads(git(d, "show", c + ":intent/INTENT.json"))
        idx["files"]["intent/vcn.json"] = sha(raw)
        c2 = commit_on_branch(d, "intent", {"intent/vcn.json": raw, "intent/INTENT.json": json.dumps(idx, indent=1, sort_keys=True).encode() + b"\n"}, "edit together")
        with self.assertRaises(Refusal) as cm:
            v0_execute_intent.load(d, c2)
        self.assertIn("promotion of its source snapshot", str(cm.exception))
        # the same index edit alone (a recorded field changed) is refused too
        idx2 = json.loads(git(d, "show", c + ":intent/INTENT.json"))
        idx2["launch_parameters_digest"] = "sha256:" + "9" * 64
        c3 = commit_on_branch(d, "intent", {"intent/INTENT.json": json.dumps(idx2, indent=1, sort_keys=True).encode() + b"\n"}, "index field")
        with self.assertRaises(Refusal):
            v0_execute_intent.load(d, c3)

    def test_a_commit_off_the_intent_branch_is_refused(self):
        d = repo()
        s = add_state(d, snapshot())
        with self.assertRaises(Refusal):
            v0_execute_intent.load(d, s)


if __name__ == "__main__":
    unittest.main()
