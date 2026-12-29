# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared helpers of the three v0 orchestration scripts.

The scripts live in the PoC orchestration layer. They call the Relay only through the demonstration driver (a compiled test of the pinned
Relay tree, started by the harness's drive.sh), they decide nothing the Relay decides, and they never call the provider.
"""
import hashlib
import json
import os
import subprocess
import sys

SNAPSHOT_SCHEMA = "cic-v0-state-snapshot/1"
INTENT_SCHEMA = "cic-v0-intent/1"
KINDS = ("vcn", "subnet", "instance")  # dependency order: parents first
# the marker tag the Relay puts on what it creates is evidence of the create, never a desired value
MARKER_TAG = "cic_approval"


class Refusal(Exception):
    """A step the script refuses: it names what is missing or wrong and nothing is written."""


def canon(obj):
    """Canonical JSON bytes: sorted keys, no insignificant whitespace, UTF-8."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha(data):
    """sha256:<hex> of bytes."""
    return "sha256:" + hashlib.sha256(data).hexdigest()


def file_digest(path):
    """sha256:<hex> of a file, or None when the path is empty."""
    if not path:
        return None
    with open(path, "rb") as f:
        return sha(f.read())


def git(iac, *args, check=True, env=None):
    """Run git in the IaC repository and return stdout (text)."""
    e = dict(os.environ)
    e.update({"GIT_AUTHOR_NAME": "v0-orchestration", "GIT_AUTHOR_EMAIL": "v0@localhost", "GIT_COMMITTER_NAME": "v0-orchestration",
              "GIT_COMMITTER_EMAIL": "v0@localhost", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"})
    if env:
        e.update(env)
    r = subprocess.run(["git", "-C", iac, "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args], capture_output=True, text=True, env=e)
    if check and r.returncode != 0:
        raise Refusal("git %s failed: %s" % (" ".join(args), r.stderr.strip()))
    return r.stdout


def commit_on_branch(iac, branch, files, message):
    """Write files (path -> bytes) on the branch (created as an orphan when new) and commit; returns the commit id.

    It uses a private index and no working tree, so the two branches never disturb each other. History is appended, never rewritten: a
    branch that exists is only ever extended by a child commit.
    """
    import tempfile
    ref = "refs/heads/" + branch
    parent = git(iac, "rev-parse", "--verify", "--quiet", ref, check=False).strip()
    with tempfile.TemporaryDirectory() as td:
        env = {"GIT_INDEX_FILE": os.path.join(td, "index")}
        if parent:
            git(iac, "read-tree", parent, env=env)
        for rel, data in files.items():
            r = subprocess.run(["git", "-C", iac, "hash-object", "-w", "--stdin"], input=data, capture_output=True)
            if r.returncode != 0:
                raise Refusal("git hash-object failed: " + r.stderr.decode())
            git(iac, "update-index", "--add", "--cacheinfo", "100644,%s,%s" % (r.stdout.decode().strip(), rel), env=env)
        tree = git(iac, "write-tree", env=env).strip()
    args = ["commit-tree", tree, "-m", message] + (["-p", parent] if parent else [])
    commit = git(iac, *args).strip()
    git(iac, "update-ref", ref, commit)
    return commit


def show(iac, rev, path):
    """The bytes of a file at a revision of the IaC repository."""
    r = subprocess.run(["git", "-C", iac, "show", "%s:%s" % (rev, path)], capture_output=True)
    if r.returncode != 0:
        raise Refusal("%s:%s is not in the repository" % (rev, path))
    return r.stdout


def drive(step, env=None, req=None):
    """Run one step of the demonstration driver against the running Relay and return its RESULT as a dict.

    Needs PINS_FILE, XDG_RUNTIME_DIR, CIC_V0_CACHE, V0_HARNESS (the harness directory) and V0_RELEASE in the environment.
    """
    harness, release = os.environ["V0_HARNESS"], os.environ["V0_RELEASE"]
    cmd = [os.path.join(harness, "env", "drive.sh"), release, "relay", step]
    if req:
        cmd.append(req)
    e = dict(os.environ)
    e.update(env or {})
    r = subprocess.run(cmd, capture_output=True, text=True, env=e)
    for line in r.stdout.splitlines():
        if line.startswith("RESULT "):
            return json.loads(line[len("RESULT "):])
    raise Refusal("the step %s printed no RESULT: %s" % (step, (r.stdout + r.stderr)[-400:]))


def die(msg, code=2):
    """Print a refusal and exit."""
    print("REFUSED: " + msg, file=sys.stderr)
    sys.exit(code)
