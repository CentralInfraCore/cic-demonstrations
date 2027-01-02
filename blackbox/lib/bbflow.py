# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Shared steps of the black-box scenarios: the world, adoption, one observation judged by the Relay and the offline verifier, audit marks."""
import json
import os
import re
import subprocess

import bbclient as b
import bbcollect as c
import bbworld as w

PINNED = {"vcn": "ocid1.vcn.oc1.eu-frankfurt-1.demovcn00000001", "subnet": "ocid1.subnet.oc1.eu-frankfurt-1.demosubnet0000001",
          "instance": "ocid1.instance.oc1.eu-frankfurt-1.demoinstance000001"}
COLL = {"vcn": "vcns", "subnet": "subnets", "instance": "instances"}
VERIFY_RE = re.compile(r"verdict: (\[.*?\]) \| evidence: (\w+) \| acceptance: (\w+) \| full_acceptance: (\w+)")


class Stack:
    def __init__(self, work, out, number_style="integer", ids="predicted", instance=None):
        self.work, self.out = os.path.abspath(work), os.path.abspath(out)
        os.makedirs(self.out, exist_ok=True)
        self.env = b.Env(self.work)
        self.ctl = b.Ctl(self.env)
        self.number_style, self.ids, self.world_instance = number_style, ids, instance
        self.known = os.path.join(self.out, "known-chains")
        self.n = 0
        self.world = None
        self.log = []

    # ---- setup -----------------------------------------------------------------------------------------------------------
    def start(self, world=True):
        b.register_principals(self.env)
        self.ctl.call("POST", "/ctl/number-style", {"style": self.number_style})
        if self.ids == "pinned":
            for t, oid in PINNED.items():
                self.ctl.call("POST", "/ctl/next-id", {"type": t, "id": oid})
        self.op = b.Operator(self.env)
        if world:
            self.world = w.create_world(self.op, instance=self.world_instance)
            if self.ids == "predicted":  # the release bound these identifiers before the mock existed: the mock must have handed out the same ones
                want = json.load(open(os.path.join(self.env.rt, "bb-ids.json")))["ids"]
                got = {k: self.world[k]["id"] for k in want}
                assert got == want, ("the provider's identifiers are not the ones the release binds", got, want)
        return self.world

    def id(self, kind):
        return self.world[kind]["id"]

    # ---- steps -----------------------------------------------------------------------------------------------------------
    def drive(self, step, kind=None, **extra):
        res, txt = b.drive(self.env, step, resource=(self.id(kind) if kind else None), extra=extra or None)
        self.log.append({"step": step, "kind": kind, "http": res and res["http"], "answer": res and res["answer"]})
        return res, txt

    def adopt(self, kind):
        extra = {"CIC_DEMO_EXPECT": "cic-ref:%s:prod-subnet" % w.COMP} if kind == "instance" else {}
        res, txt = self.drive("adopt:" + kind, kind, **extra)
        return res

    def adopt_all(self):
        return {k: self.adopt(k) for k in ("vcn", "subnet", "instance")}

    def observe(self, kind, tag=None):
        """One /set of the kind's request, verified offline by the existing chain verifier. Returns the verdict, the verifier's answer and the text."""
        self.n += 1
        name = "%02d-%s%s" % (self.n, kind, "-" + tag if tag else "")
        req = None if kind == "vcn" else os.path.join(self.env.rel, "request-%s.json" % kind)
        st, txt = b.drive(self.env, "set", request_file=req)
        resp = os.path.join(self.out, name + ".response.json")
        open(resp, "w").write(json.dumps(st["answer"]) if st else txt)
        out = {"name": name, "http": st and st["http"], "verdict": None, "verifier": None}
        if st and st["http"] == 200:
            out["verdict"] = (st["answer"].get("Results", {}).get("result", {}) or {}).get("verdict_object")
            r = subprocess.run([os.path.join(b.HARNESS, "env", "verify-new-chain.sh"), self.env.release, "relay", os.path.join(self.out, "verify-" + name), resp, self.known] + ([] if kind == "vcn" else [kind]),
                               env=self.env.proc_env(), capture_output=True, text=True, timeout=900)
            line = (r.stdout.strip().splitlines() or [""])[-1]
            m = VERIFY_RE.search(line)
            out["verifier"] = {"line": line, "evidence": m and m.group(2), "acceptance": m and m.group(3), "full_acceptance": m and m.group(4)} if m else {"line": line or r.stderr[-300:]}
        else:
            out["error"] = st["answer"] if st else txt[-400:]
        self.log.append({"observe": name, "result": {k: v for k, v in out.items() if k != "error"}})
        return out

    # ---- provider side ---------------------------------------------------------------------------------------------------
    def provider_set_tag(self, kind, key, value, who=None):
        who = who or self.op
        st, obj, _, _ = who.call("GET", "/%s/%s" % (COLL[kind], self.id(kind)))
        tags = dict(obj.get("freeformTags") or {})
        tags[key] = value
        return who.call("PUT", "/%s/%s" % (COLL[kind], self.id(kind)), {"freeformTags": tags})

    def audit(self):
        return c.audit_records(self.env)

    def relay_writes(self, since=0):
        rel = [a for a in self.audit()[since:] if a.get("principal") == "relay"]
        return {"requests": len(rel), "reads": sum(1 for a in rel if a.get("method") == "GET"),
                "write_attempts": sum(1 for a in rel if a.get("write_attempt")), "write_applied": sum(1 for a in rel if a.get("write_applied")),
                "writes": [{"method": a["method"], "path": a["path"], "status": a["status"], "applied": a.get("write_applied")} for a in rel if a.get("write_attempt")]}

    def mark(self):
        return len(self.audit())

    def keep_run_material(self):
        """The Relay's log, its trace, and the public release material (configuration, verifier inputs). Never the PKI, the operator directory or relay.env."""
        import shutil
        log = subprocess.run(["docker", "logs", "cic-demo-relay"], capture_output=True, text=True)
        open(os.path.join(self.out, "relay.log"), "w").write(log.stdout + log.stderr)
        t = subprocess.run(["docker", "exec", "cic-demo-relay", "tar", "-C", "/run-demo", "-cf", "-", "trace"], capture_output=True)
        if t.returncode == 0:
            subprocess.run(["tar", "-x", "-C", os.path.join(self.out, "relay")], input=t.stdout, check=False)
        dst = os.path.join(self.out, "release")
        os.makedirs(dst, exist_ok=True)
        for part in ("config", "verify"):
            src = os.path.join(self.env.rel, part)
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(dst, part), dirs_exist_ok=True)
        shutil.copy(os.path.join(self.env.rel, "release.json"), dst)

    def finish(self, extra=None):
        state = c.copy_relay_state(self.env, os.path.join(self.out, "relay"))
        final = c.export(self.env)
        json.dump(final, open(os.path.join(self.out, "mock-final.json"), "w"), indent=1, sort_keys=True)
        audit = self.audit()
        with open(os.path.join(self.out, "provider-audit.jsonl"), "w") as f:
            for r in audit:
                f.write(json.dumps(r, sort_keys=True) + "\n")
        self.keep_run_material()
        rows, _ = c.packages_verify(self.env, os.path.join(self.out, "packages"))
        doc = {"steps": self.log, "packages_verify": rows, "relay_audit_summary": final["audit_summary"].get("relay"), "operator_audit_summary": final["audit_summary"].get("operator")}
        doc.update(extra or {})
        json.dump(doc, open(os.path.join(self.out, "result.json"), "w"), indent=1, sort_keys=True)
        return doc, state, final, audit


class Checks:
    """PASS / FAIL recorded separately; a check states what it expected and what it saw."""
    def __init__(self):
        self.rows = []

    def check(self, name, ok, expected, seen):
        self.rows.append({"check": name, "result": "PASS" if ok else "FAIL", "expected": expected, "seen": seen})
        return ok

    def summary(self):
        return {"pass": sum(r["result"] == "PASS" for r in self.rows), "fail": sum(r["result"] == "FAIL" for r in self.rows)}
