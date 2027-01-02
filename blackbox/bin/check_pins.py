#!/usr/bin/env python3
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Check the catalog's pins against their sources.

  check_pins.py <cic-schema-registry checkout> [<oci-go-sdk module directory>]

- every schema and correspondence file named in the catalog, at the catalog's registry commit, has the recorded sha256 and the recorded
  name and version;
- the general schema of a resource is a general schema (under general/), the realization is a provider schema (under providers/);
- the SDK module directory, if given, is the pinned module version (its .info is not read; the directory name carries the version).
Exit status 0 only when every pin holds.
"""
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOG = os.path.join(HERE, "..", "catalog", "resources.json")


def show(repo, commit, path):
    r = subprocess.run(["git", "-C", repo, "show", "%s:%s" % (commit, path)], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def main():
    repo = sys.argv[1]
    cat = json.load(open(CATALOG))
    commit = cat["sources"]["registry"]["commit"]
    bad, n = [], 0
    for rname, r in cat["resources"].items():
        for key, ref in r.get("semantic", {}).items():
            if not ref.get("file"):
                continue
            n += 1
            data = show(repo, commit, ref["file"])
            if data is None:
                bad.append("%s.%s: %s is not in the registry at %s" % (rname, key, ref["file"], commit[:9]))
                continue
            if hashlib.sha256(data).hexdigest() != ref["sha256"]:
                bad.append("%s.%s: sha256 of %s differs from the catalog" % (rname, key, ref["file"]))
            text = data.decode()
            m_name = re.search(r"^\s*name:\s*(\S+)", text, re.M)
            m_ver = re.search(r"^\s*version:\s*(\S+)", text, re.M)
            if ref.get("id"):
                want_name, want_ver = re.match(r"cic:\w+:(\w+)@(\S+)$", ref["id"]).groups()
                if not m_name or m_name.group(1) != want_name or not m_ver or m_ver.group(1) != want_ver:
                    bad.append("%s.%s: the file is %s %s, the catalog says %s@%s" % (rname, key, m_name and m_name.group(1), m_ver and m_ver.group(1), want_name, want_ver))
            if key == "general_schema" and not ref["file"].startswith("general/"):
                bad.append("%s: the general schema is not under general/" % rname)
            if key == "oci_realization" and not ref["file"].startswith("providers/"):
                bad.append("%s: the realization is not under providers/" % rname)
            if key != "correspondence" and "-src2027" not in ref["file"]:
                bad.append("%s.%s: not a 2027 release file" % (rname, key))
    if len(sys.argv) > 2:
        want = cat["sources"]["oci_sdk"]["version"]
        if want not in os.path.abspath(sys.argv[2]):
            bad.append("the SDK directory is not the pinned version %s" % want)
    for b in bad:
        print("DIFF", b)
    print("checked %d pins, %d differences" % (n, len(bad)))
    return 1 if bad else 0


sys.exit(main())
