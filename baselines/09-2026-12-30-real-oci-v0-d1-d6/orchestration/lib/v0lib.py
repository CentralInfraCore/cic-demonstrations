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
ALL_KINDS = ("vcn", "subnet", "instance")  # dependency order: parents first
# the kinds of the scenario: all three by default; V0_KINDS="vcn,subnet" runs it on the network objects only (no compute capacity needed).
# A subset must keep dependency order and leave no kind without its parent.
KINDS = tuple(k for k in ALL_KINDS if k in os.environ.get("V0_KINDS", ",".join(ALL_KINDS)).split(","))
if not KINDS or [k for k in os.environ.get("V0_KINDS", "").split(",") if k and k not in ALL_KINDS] or KINDS not in (ALL_KINDS, ALL_KINDS[:2], ALL_KINDS[:1]):
    raise SystemExit("V0_KINDS must be vcn,subnet,instance or vcn,subnet or vcn")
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
    branch that exists is only ever extended by a child commit. With V0_CHAIN_SIGN=test (and V0_CHAIN_SIGNER_KEY) the commit carries a chained
    signature (lib/v0chain.py); without it the commits are unsigned, as before.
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
    # a chained signature, when the environment asks for one (V0_CHAIN_SIGN): the manifest binds the parent, so the tip covers the history
    from v0chain import ChainRefusal, signed_message, signer_from_env
    try:
        signer = signer_from_env()
        if signer:
            message = signed_message(iac, tree, [parent] if parent else [], branch, "v0-orchestration <v0@localhost>", "v0-orchestration <v0@localhost>", message, signer)
    except ChainRefusal as e:
        raise Refusal(str(e))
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
    release = os.environ["V0_RELEASE"]
    if os.environ.get("V0_DRIVE_STYLE") == "real":
        # the real-OCI run: the driver of the real-chain environment (drive-real.sh <release> <step> [request]), V0_REAL_ENV names its directory
        cmd = [os.path.join(os.environ["V0_REAL_ENV"], "drive-real.sh"), release, step]
    else:
        cmd = [os.path.join(os.environ["V0_HARNESS"], "env", "drive.sh"), release, "relay", step]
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
