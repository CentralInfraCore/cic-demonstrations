# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""BB-01: observation of VCN, Subnet and Instance end to end (Relay, WASM, hostsign, Vault, mock), with the per-object comparison.

usage: bb01_observation.py <work-dir> <out-dir> [--number-style integer|float] [--ids pinned|generated]

The environment (blackbox/env/up.sh) is up. This script only drives it: it judges nothing by itself, it records what each layer said, and
the comparison table says where they agree. Expected values come from the recorded vectors (vectors.py), not from the Oracle module.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
sys.path.insert(0, HERE)
import bbclient as b  # noqa: E402
import bbcollect as c  # noqa: E402
import bbworld as w  # noqa: E402
import vectors  # noqa: E402

# Finding BB-F1: the demonstration release binds fixed identifiers. The black-box release binds the identifiers the provider generates instead
# ("predicted", the default: env/release.sh); "pinned" (the demonstration's fixed identifiers) stays only for the runs of the earlier release.
PINNED = {"vcn": "ocid1.vcn.oc1.eu-frankfurt-1.demovcn00000001", "subnet": "ocid1.subnet.oc1.eu-frankfurt-1.demosubnet0000001",
          "instance": "ocid1.instance.oc1.eu-frankfurt-1.demoinstance000001"}
TYPES = {"vcn": "vcn", "subnet": "subnet", "instance": "instance"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work")
    ap.add_argument("out")
    ap.add_argument("--number-style", default="integer")
    ap.add_argument("--ids", default="predicted", choices=("predicted", "pinned", "generated"))
    ap.add_argument("--registry", default=None)
    a = ap.parse_args()
    work = os.path.abspath(a.work)
    out = os.path.abspath(a.out)
    os.makedirs(out)
    registry = a.registry or os.path.join(work, "src", "registry")
    env = b.Env(work)
    ctl = b.Ctl(env)
    b.register_principals(env)
    ctl.call("POST", "/ctl/number-style", {"style": a.number_style})
    if a.ids == "pinned":
        for t, oid in PINNED.items():
            ctl.call("POST", "/ctl/next-id", {"type": t, "id": oid})
    op = b.Operator(env)
    world = w.create_world(op)
    if a.ids == "predicted":  # the release bound the identifiers the provider generates for this seed; the mock must have handed out the same ones
        want = json.load(open(os.path.join(env.rt, "bb-ids.json")))["ids"]
        assert {k: world[k]["id"] for k in want} == want, "the provider's identifiers are not the ones the release binds"
    initial = c.export(env)
    json.dump(initial, open(os.path.join(out, "mock-after-setup.json"), "w"), indent=1, sort_keys=True)
    audit_after_setup = len(c.audit_records(env))

    steps = {}
    known = os.path.join(out, "known-chains")
    for kind in ("vcn", "subnet", "instance"):
        rid = world[kind]["id"]
        extra = {"CIC_DEMO_EXPECT": "cic-ref:%s:prod-subnet" % w.COMP} if kind == "instance" else {}
        ad, adtxt = b.drive(env, "adopt:" + kind, resource=rid, extra=extra)
        s = {"adopt_http": ad and ad["http"], "adopt_state": ad and (ad["answer"].get("adopt") or {}).get("state"),
             "adopt_error": ad and ad["answer"].get("error")}
        if ad is None or ad["http"] != 200:
            steps[kind] = s
            continue
        ob, _ = b.drive(env, "observed:" + kind, resource=rid)
        s["observed"] = ob["answer"]["record"]["observed"] if ob and ob["http"] == 200 else None
        s["observed_record"] = ob["answer"]["record"] if ob and ob["http"] == 200 else None
        req = None if kind == "vcn" else os.path.join(env.rel, "request-%s.json" % kind)
        st, stxt = b.drive(env, "set", request_file=req)
        s["set_http"] = st and st["http"]
        resp = os.path.join(out, "set-%s.response.json" % kind)
        open(resp, "w").write(json.dumps(st["answer"]) if st else stxt)
        s["set_answer"] = st and st["answer"]
        r = subprocess.run([os.path.join(b.HARNESS, "env", "verify-new-chain.sh"), env.release, "relay", os.path.join(out, "verify-" + kind), resp, known] + ([] if kind == "vcn" else [kind]),
                           env=env.proc_env(), capture_output=True, text=True, timeout=900)
        s["verifier_line"] = (r.stdout.strip().splitlines() or [r.stderr.strip()[-300:]])[-1]
        vf = os.path.join(out, "verify-" + kind, "verification.json")
        s["verification"] = json.load(open(vf)) if os.path.exists(vf) else None
        steps[kind] = s

    state = c.copy_relay_state(env, os.path.join(out, "relay"))
    import bbflow  # noqa: E402
    bbflow.Stack(work, out).keep_run_material()
    final = c.export(env)
    audit = c.audit_records(env)
    json.dump(final, open(os.path.join(out, "mock-final.json"), "w"), indent=1, sort_keys=True)
    with open(os.path.join(out, "provider-audit.jsonl"), "w") as f:
        for r in audit:
            f.write(json.dumps(r, sort_keys=True) + "\n")
    rows, vtxt = c.packages_verify(env, os.path.join(out, "packages"))
    vectors.RELEASE_CONFIG = os.path.join(env.rel, "config")
    result = vectors.compare(a, world, steps, final, audit, audit_after_setup, state, registry, rows)
    result["packages_verify"] = rows
    result["checks"] = vectors.grade(result, steps, rows)
    result["check_summary"] = {"pass": sum(r["result"] == "PASS" for r in result["checks"]), "fail": sum(r["result"] == "FAIL" for r in result["checks"])}
    result["semantic"] = vectors.semantic(result)
    json.dump(result, open(os.path.join(out, "result.json"), "w"), indent=1, sort_keys=True)
    json.dump({k: {kk: vv for kk, vv in v.items() if kk not in ("set_answer", "verification", "observed_record")} for k, v in steps.items()},
              open(os.path.join(out, "steps.json"), "w"), indent=1, sort_keys=True)
    json.dump({k: v.get("set_answer") for k, v in steps.items()}, open(os.path.join(out, "set-answers.json"), "w"), indent=1, sort_keys=True)
    print(json.dumps(result["check_summary"]))
    for r in result["checks"]:
        if r["result"] != "PASS":
            print("FAIL", r["check"], "| expected:", json.dumps(r["expected"])[:200], "| seen:", json.dumps(r["seen"])[:400])


if __name__ == "__main__":
    main()
