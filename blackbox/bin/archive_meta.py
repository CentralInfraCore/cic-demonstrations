#!/usr/bin/env python3
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Writes the run-level records of the evidence archive: pins, the WASM digest and build record, the mock version and catalog digest, the scenario
sources, the runner environment, the duration. Refuses (exit 1) when a private key or a Vault token pattern is found anywhere in the archive.

usage: archive_meta.py <work-dir> <evidence-dir> <start-epoch>
"""
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time

work, ev, t0 = sys.argv[1], sys.argv[2], int(sys.argv[3])
bb = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
meta = os.path.join(ev, "meta")
os.makedirs(meta, exist_ok=True)


def sh(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout.strip()
    except Exception as e:  # the record says what it could not learn
        return "unavailable: %s" % e


shutil.copy(os.path.join(work, "PINS.bb.env"), os.path.join(meta, "PINS.bb.env"))
shutil.copy(os.path.join(bb, "env", "pins.env"), os.path.join(meta, "pins.env"))
art = os.path.join(work, "artifacts")
for f in ("wasm-build.json",):
    shutil.copy(os.path.join(art, f), os.path.join(meta, f))
wasm = os.path.join(art, "oracle-module.wasm")
sha = sh("sha256sum", wasm).split()[0]
first = None
for root, _d, files in os.walk(ev):
    if "mock-final.json" in files:
        first = json.load(open(os.path.join(root, "mock-final.json")))
        break
abi = None
for root, _d, files in os.walk(ev):
    for f in files:
        if f.endswith(".response.json"):
            m = re.search(r'"ProfileDigest": ?"(sha256:[0-9a-f]+)"', open(os.path.join(root, f)).read())
            if m:
                abi = m.group(1)
                break
    if abi:
        break
rel = {}
for root, _d, files in os.walk(ev):
    if "relay.log" in files:
        txt = open(os.path.join(root, "relay.log"), errors="replace").read()
        m = re.search(r"Module admitted\. (\S+) checksum (\w+)", txt)
        rel = {"admitted": m and m.group(1), "checksum": m and m.group(2)}
        break
doc = {"oracle_module_wasm_sha256": "sha256:" + sha, "wasm_admitted_by_the_relay": rel, "abi_profile_digest": abi,
       "mock_version": first and first["mock_version"], "catalog_digest": first and first["catalog_digest"],
       "relay_binary_sha256": sh("sha256sum", os.path.join(work, "xdg", "cic-demo", "bin", "relay")).split()[0] if os.path.exists(os.path.join(work, "xdg", "cic-demo", "bin", "relay")) else None,
       "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0)), "ended_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "duration_seconds": int(time.time()) - t0,
       "runner": {"platform": platform.platform(), "python": platform.python_version(), "docker": sh("docker", "--version"), "cpus": os.cpu_count(), "openssl": sh("openssl", "version"),
                  "git_head": sh("git", "-C", bb, "rev-parse", "HEAD"), "git_dirty": bool(sh("git", "-C", bb, "status", "--porcelain", "--", bb))}}
json.dump(doc, open(os.path.join(meta, "run.json"), "w"), indent=1, sort_keys=True)
# the scenario sources and the catalog as they were in this run
dst = os.path.join(meta, "blackbox-sources")
shutil.rmtree(dst, ignore_errors=True)
shutil.copytree(bb, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".gitignore"))
# hygiene: no private key, no Vault token, in anything kept
pat = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bhvs\.[A-Za-z0-9_-]{20,}|\bs\.[A-Za-z0-9]{24}\b")
hits = []
for root, _d, files in os.walk(ev):
    for f in files:
        p = os.path.join(root, f)
        try:
            if os.path.getsize(p) < 50_000_000 and pat.search(open(p, "rb").read()):
                hits.append(os.path.relpath(p, ev))
        except OSError:
            pass
json.dump({"secret_pattern_hits": hits}, open(os.path.join(meta, "hygiene.json"), "w"), indent=1)
if hits:
    print("REFUSED: secret patterns in", hits, file=sys.stderr)
    sys.exit(1)
