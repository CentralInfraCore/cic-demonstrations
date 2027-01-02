# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""BB-01x: how numbers in the provider's answer are treated on the two paths that read it (finding BB-F4). Every expected refusal is a negative control.

mode flex   (release built with the Flex launch profile: the instance contract has a shape_config member)
  host observation (observed:instance) and the module's observation workflow (set), with whole numbers written 2 (integer) and 2.0 (float)
mode micro  (the default launch profile: a fixed shape, source_details is a member)
  the instance read without and with sourceDetails.bootVolumeSizeInGBs (an integer in a projected member)

What is expected is written here BEFORE the run, from reading the Relay's code: the host projection decodes the provider body into float64 and
refuses every number in a projected member (pkg/realizationrel/values.go, cmd/relay/controlled_write_observed.go), whatever its spelling; the
module's observation workflow takes the provider bytes through the composed step input, which accepts integers only in their one writing
(pkg/stepinput, cic-poc-numeric/1: 2 yes, 2.0 no). Neither rule is in the Oracle module.

usage: bb01x_numeric.py <work-dir> <out-dir> flex|micro
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
import bbclient as b  # noqa: E402
import bbflow as f  # noqa: E402


def err(res):
    a = (res or {}).get("answer") or {}
    e = a.get("error")
    if isinstance(e, dict):
        return {"code": e.get("code"), "detail": str(e.get("detail"))[:200]}
    return {"code": a.get("code"), "detail": str(e)[:240]} if e else None


def main():
    work, out, mode = sys.argv[1:4]
    chk = f.Checks()
    flex = mode == "flex"
    s = f.Stack(work, out, instance={"shape": "VM.Standard.E4.Flex", "shapeConfig": {"ocpus": 2.0, "memoryInGBs": 16.0}} if flex else None)
    s.start()
    for k in ("vcn", "subnet", "instance"):
        r = s.adopt(k)
        chk.check("BB-01x adopt %s" % k, bool(r) and r["http"] == 200, "HTTP 200", r and {"http": r["http"], "error": err(r)})
    seen = {}
    iid = s.id("instance")
    if flex:
        for style in ("integer", "float"):
            s.ctl.call("POST", "/ctl/number-style", {"style": style})
            ob, _t = b.drive(s.env, "observed:instance", resource=iid)
            seen["host-observed-" + style] = {"http": ob and ob["http"], "error": err(ob)}
            chk.check("BB-01x negative control: the host projection refuses a number in a projected member (shape_config, written %s)" % style,
                      bool(ob) and ob["http"] == 422 and "NUMBER_NOT_SUPPORTED" in str((err(ob) or {}).get("detail")), "HTTP 422 PROJECTION_FAILED NUMBER_NOT_SUPPORTED", seen["host-observed-" + style])
            req = os.path.join(s.env.rel, "request-instance.json")
            st, _t = b.drive(s.env, "set", request_file=req)
            seen["module-set-" + style] = {"http": st and st["http"], "error": err(st), "verdict": ((st or {}).get("answer", {}).get("Results", {}).get("result", {}) or {}).get("verdict_object") if st and st["http"] == 200 else None}
            if style == "integer":
                chk.check("BB-01x the module's observation workflow takes a whole number written 2", bool(st) and st["http"] == 200 and seen["module-set-integer"]["verdict"] is not None, "HTTP 200 with a verdict", seen["module-set-integer"])
            else:
                chk.check("BB-01x negative control: the composed step input refuses a whole number written 2.0", bool(st) and st["http"] != 200 and "COMPOSE_NUMERIC_PROFILE" in json.dumps((st or {}).get("answer")), "refused COMPOSE_NUMERIC_PROFILE", seen["module-set-float"])
    else:
        for on in (False, True):
            s.ctl.call("POST", "/ctl/source-size-in-read", {"enabled": on})
            ob, _t = b.drive(s.env, "observed:instance", resource=iid)
            key = "size-in-read-" + ("on" if on else "off")
            seen[key] = {"http": ob and ob["http"], "error": err(ob)}
            if on:
                chk.check("BB-01x negative control: an integer in a projected member (sourceDetails.bootVolumeSizeInGBs) is refused by the host projection", bool(ob) and ob["http"] == 422 and "NUMBER_NOT_SUPPORTED" in str((err(ob) or {}).get("detail")), "HTTP 422 PROJECTION_FAILED NUMBER_NOT_SUPPORTED", seen[key])
            else:
                chk.check("BB-01x the instance read without the boot volume size is projected", bool(ob) and ob["http"] == 200, "HTTP 200", seen[key])
    doc, state, final, audit = s.finish({"checks": chk.rows, "check_summary": chk.summary(), "mode": mode, "seen": seen})
    print(json.dumps(chk.summary()))
    sys.exit(0 if chk.summary()["fail"] == 0 else 1)


if __name__ == "__main__":
    main()
