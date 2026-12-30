# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline tests of the chained signatures of the IaC branches: what verifies, and the negative controls that must fail.

The synthetic signer is a throwaway local key; the Vault signer is not exercised here (it is a separate step)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "lib"))
import v0chain  # noqa: E402
from v0chain import ChainRefusal, LocalTestSigner, verify_chain  # noqa: E402
from v0lib import commit_on_branch, git  # noqa: E402


class Repo:
    """A throwaway IaC repository with a state branch of four commits and an intent branch of two, all chained and signed."""

    def __init__(self, td, signed=True):
        self.td = td
        self.iac = os.path.join(td, "iac")
        subprocess.run(["git", "init", "-q", "-b", "main", self.iac], check=True)
        self.signer = LocalTestSigner.generate(os.path.join(td, "test.key"))
        self.pub = self.signer.public_key()
        os.environ["V0_CHAIN_SIGN"] = "test" if signed else ""
        os.environ["V0_CHAIN_SIGNER_KEY"] = os.path.join(td, "test.key")
        self.state = [commit_on_branch(self.iac, "state", {"snapshots/S%d.json" % i: b'{"n":%d}' % i}, "state: S%d" % i) for i in range(4)]
        self.intent = []
        for i, src in enumerate((self.state[1], self.state[1])):
            self.intent.append(commit_on_branch(self.iac, "intent", {"intent/INTENT.json": json.dumps({"source_state_commit": src, "n": i}).encode()}, "intent: promote %d" % i))

    def verify(self, branch="state", trusted=True, head=None):
        return verify_chain(self.iac, branch, {self.pub} if trusted else None, head)

    def replay(self, branch, start, mutate=None, drop=None, key=None):
        """The attacker's rewrite: rebuild the branch from `start` on with new parents, copying the old messages (signatures included)."""
        oids = git(self.iac, "rev-list", "--reverse", branch).split()
        out = list(oids[:start])
        for i in range(start, len(oids)):
            if drop is not None and i == drop:
                continue
            tree, msg = git(self.iac, "rev-parse", oids[i] + "^{tree}").strip(), git(self.iac, "log", "-1", "--format=%B", oids[i]).rstrip("\n")
            if mutate and i == start:
                tree, msg = mutate(tree, msg)
            args = ["commit-tree", tree, "-m", msg] + (["-p", out[-1]] if out else [])
            out.append(git(self.iac, *args).strip())
        git(self.iac, "update-ref", "refs/heads/" + branch, out[-1])
        return out


class ChainTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.r = Repo(self._td.name)

    def tearDown(self):
        self._td.cleanup()
        os.environ.pop("V0_CHAIN_SIGN", None)
        os.environ.pop("V0_CHAIN_SIGNER_KEY", None)

    # --- what verifies
    def test_a_signed_chain_verifies_with_and_without_a_trust_anchor(self):
        for trusted in (True, False):
            res = self.r.verify(trusted=trusted)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["count"], 4)
            self.assertEqual(res["head"], self.r.state[-1])
        self.assertTrue(self.r.verify("intent")["ok"])

    def test_the_cli_verifies_both_branches_and_the_link_of_the_intent_to_the_state(self):
        kf = os.path.join(self.r.td, "trusted.txt"); open(kf, "w").write(self.r.pub + "\n")
        cp = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "bin", "v0_verify_chain.py"), "--iac", self.r.iac, "--trusted-key", kf,
                             "--expect-head", "state=" + self.r.state[-1]], capture_output=True, text=True)
        self.assertEqual(cp.returncode, 0, cp.stdout + cp.stderr)

    def test_the_signature_binds_the_parent_so_the_tip_covers_the_history(self):
        # the manifest of the second commit contains the first one's id: the same tree and message over another parent is another digest
        tree, _, _, _, _ = v0chain._commit(self.r.iac, self.r.state[1])
        a, c, body = "v0-orchestration <v0@localhost>", "v0-orchestration <v0@localhost>", "state: S1"
        d1 = v0chain.manifest_digest(self.r.iac, tree, [self.r.state[0]], "state", a, c, body, self.r.pub)
        d2 = v0chain.manifest_digest(self.r.iac, tree, [self.r.state[2]], "state", a, c, body, self.r.pub)
        self.assertNotEqual(d1, d2)

    # --- negative controls: each must fail
    def test_a_changed_message_in_the_middle_is_found_and_so_is_everything_built_on_it(self):
        self.r.replay("state", 1, mutate=lambda t, m: (t, m.replace("state: S1", "state: S1 (edited)")))
        res = self.r.verify()
        self.assertFalse(res["ok"])
        self.assertGreaterEqual(len(res["problems"]), 3)   # the edited commit and both descendants (new parents)

    def test_changed_content_with_the_old_signature_is_found(self):
        def swap(tree, msg):
            p = subprocess.run(["git", "-C", self.r.iac, "hash-object", "-w", "--stdin"], input=b'{"n":99}', capture_output=True).stdout.decode().strip()
            idx = os.path.join(self.r.td, "idx")
            env = dict(os.environ, GIT_INDEX_FILE=idx)
            subprocess.run(["git", "-C", self.r.iac, "read-tree", tree], env=env, check=True)
            subprocess.run(["git", "-C", self.r.iac, "update-index", "--add", "--cacheinfo", "100644,%s,snapshots/S1.json" % p], env=env, check=True)
            return subprocess.run(["git", "-C", self.r.iac, "write-tree"], env=env, capture_output=True).stdout.decode().strip(), msg
        self.r.replay("state", 1, mutate=swap)
        res = self.r.verify()
        self.assertFalse(res["ok"])
        self.assertTrue(any("does not verify" in p for p in res["problems"]), res)

    def _swap_content(self, tree, msg):
        p = subprocess.run(["git", "-C", self.r.iac, "hash-object", "-w", "--stdin"], input=b'{"n":99}', capture_output=True).stdout.decode().strip()
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(self.r.td, "idx2"))
        subprocess.run(["git", "-C", self.r.iac, "read-tree", tree], env=env, check=True)
        subprocess.run(["git", "-C", self.r.iac, "update-index", "--add", "--cacheinfo", "100644,%s,snapshots/S3.json" % p], env=env, check=True)
        return subprocess.run(["git", "-C", self.r.iac, "write-tree"], env=env, capture_output=True).stdout.decode().strip(), msg

    def test_changed_content_of_the_tip_alone_is_found(self):
        # the tip has no descendant: only the tree in the signed manifest can catch this, not a changed parent
        self.r.replay("state", 3, mutate=self._swap_content)
        res = self.r.verify()
        self.assertFalse(res["ok"])
        self.assertEqual(len(res["problems"]), 1, res)
        self.assertIn("does not verify", res["problems"][0])

    def test_a_changed_message_of_the_tip_alone_is_found(self):
        self.r.replay("state", 3, mutate=lambda t, m: (t, m.replace("state: S3", "state: S3 (edited)")))
        res = self.r.verify()
        self.assertFalse(res["ok"])
        self.assertEqual(len(res["problems"]), 1, res)

    def test_a_dropped_commit_is_found(self):
        self.r.replay("state", 1, drop=2)
        res = self.r.verify()
        self.assertFalse(res["ok"])
        self.assertTrue(any("does not verify" in p for p in res["problems"]), res)

    def test_an_unsigned_commit_appended_is_found(self):
        os.environ["V0_CHAIN_SIGN"] = ""
        commit_on_branch(self.r.iac, "state", {"snapshots/S9.json": b"{}"}, "state: S9 unsigned")
        res = self.r.verify()
        self.assertFalse(res["ok"])
        self.assertTrue(any("no chain-signing block" in p for p in res["problems"]), res)

    def test_a_chain_resigned_with_another_key_passes_structure_but_not_the_trust_anchor(self):
        other = LocalTestSigner.generate(os.path.join(self.r.td, "attacker.key"))
        os.environ["V0_CHAIN_SIGNER_KEY"] = os.path.join(self.r.td, "attacker.key")
        git(self.r.iac, "update-ref", "-d", "refs/heads/state")
        for i in range(4):
            commit_on_branch(self.r.iac, "state", {"snapshots/S%d.json" % i: b'{"n":%d}' % i}, "state: S%d" % i)
        self.assertTrue(self.r.verify(trusted=False)["ok"])          # self-consistent: a chain alone is not trust
        res = self.r.verify(trusted=True)                             # the trust anchor refuses the attacker's key
        self.assertFalse(res["ok"])
        self.assertTrue(any("not a trusted key" in p for p in res["problems"]), res)
        self.assertNotEqual(other.public_key(), self.r.pub)

    def test_a_chain_cut_back_to_an_older_tip_is_found_by_the_recorded_head(self):
        recorded = self.r.state[-1]
        git(self.r.iac, "update-ref", "refs/heads/state", self.r.state[1])
        self.assertTrue(self.r.verify()["ok"])                        # still a valid chain ...
        res = self.r.verify(head=recorded)                            # ... but not the recorded one
        self.assertFalse(res["ok"])
        self.assertTrue(any("recorded head" in p for p in res["problems"]), res)

    def test_a_signed_commit_does_not_verify_on_another_branch_name(self):
        git(self.r.iac, "update-ref", "refs/heads/other", self.r.state[-1])
        self.assertFalse(verify_chain(self.r.iac, "other", {self.r.pub})["ok"])   # the branch is in the signed manifest

    def test_an_intent_whose_source_state_commit_is_not_on_the_state_branch_is_found(self):
        git(self.r.iac, "update-ref", "refs/heads/state", self.r.state[0])      # the state no longer holds the source commit
        cp = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "bin", "v0_verify_chain.py"), "--iac", self.r.iac], capture_output=True, text=True)
        self.assertEqual(cp.returncode, 1)
        self.assertIn("is not on the state branch", cp.stdout)

    def test_the_vault_signer_refuses_without_its_token_and_unsigned_stays_unsigned_by_default(self):
        os.environ.update(V0_CHAIN_SIGN="vault", CIC_VAULT_TOKEN_FILE=self.r.td + "/none", CIC_VAULT_CA_FILE=self.r.td + "/none")
        with self.assertRaises(Exception) as cm:
            commit_on_branch(self.r.iac, "state", {"x": b"1"}, "x")
        self.assertIn("missing", str(cm.exception))
        os.environ.pop("CIC_VAULT_TOKEN_FILE"); os.environ.pop("CIC_VAULT_CA_FILE")
        os.environ["VAULT_ADDR"] = "http://127.0.0.1:1"
        with self.assertRaises(Exception) as cm:
            commit_on_branch(self.r.iac, "state", {"x": b"1"}, "x")
        self.assertIn("not https", str(cm.exception))
        os.environ.pop("VAULT_ADDR")
        os.environ["V0_CHAIN_SIGN"] = ""
        c = commit_on_branch(self.r.iac, "scratch", {"x": b"1"}, "plain")
        self.assertNotIn("chain-signing", git(self.r.iac, "log", "-1", "--format=%B", c))


if __name__ == "__main__":
    unittest.main()
