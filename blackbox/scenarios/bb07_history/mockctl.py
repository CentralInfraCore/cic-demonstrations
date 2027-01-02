#!/usr/bin/env python3
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""What an operator does outside CIC, against the mock (replaces the harness's world_edit.py and the stub's call log).

  mockctl.py <work-dir> world <kinds>          create the operator's objects (the identifiers the release binds), kinds = vcn,subnet[,instance]
  mockctl.py <work-dir> set-tag <kind> KEY VAL change a freeform tag through the provider API as the operator
  mockctl.py <work-dir> remove <kind>...       delete the objects of the kinds, in the order given, and let the provider settle
  mockctl.py <work-dir> writes                 the number of provider writes the Relay made (from the provider's own audit)
  mockctl.py <work-dir> objects                the counts of objects per type
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "lib"))
import bbclient as b  # noqa: E402
import bbcollect as c  # noqa: E402
import bbworld as w  # noqa: E402


def release_ids(env):
    """The provider's identifiers the release binds (predict_ids.py): the operator's world must get exactly these."""
    return json.load(open(os.path.join(env.rt, "bb-ids.json")))["ids"]


COLL = {"vcn": "vcns", "subnet": "subnets", "instance": "instances"}


def main():
    work, cmd, args = sys.argv[1], sys.argv[2], sys.argv[3:]
    env = b.Env(work)
    ctl = b.Ctl(env)
    if cmd == "world":
        kinds = args[0].split(",")
        b.register_principals(env)
        ctl.call("POST", "/ctl/number-style", {"style": "integer"})
        op = b.Operator(env)
        st, v, _, _ = op.call("POST", "/vcns", w.VCN_BODY)
        v = w.settle(op, "/vcns/" + v["id"], ("AVAILABLE",))
        out = {"vcn": v["id"]}
        st, s, _, _ = op.call("POST", "/subnets", dict(w.SUBNET_BODY, vcnId=v["id"]))
        s = w.settle(op, "/subnets/" + s["id"], ("AVAILABLE",))
        out["subnet"] = s["id"]
        if "instance" in kinds:
            st, i, _, _ = op.call("POST", "/instances", dict(w.INSTANCE_BODY, createVnicDetails={"subnetId": s["id"]}))
            i = w.settle(op, "/instances/" + i["id"], ("RUNNING",))
            out["instance"] = i["id"]
        want = release_ids(env)
        assert out == {k: want[k] for k in out}, ("the provider's identifiers are not the ones the release binds", out, want)
        print(json.dumps(out))
    elif cmd == "set-tag":
        kind, key, val = args
        op = b.Operator(env)
        oid = release_ids(env)[kind]
        st, obj, _, _ = op.call("GET", "/%s/%s" % (COLL[kind], oid))
        tags = dict(obj.get("freeformTags") or {})
        tags[key] = val
        st, body, _, _ = op.call("PUT", "/%s/%s" % (COLL[kind], oid), {"freeformTags": tags})
        print(st)
        sys.exit(0 if st == 200 else 1)
    elif cmd == "remove":
        op = b.Operator(env)
        for kind in args:
            st, body, _, _ = op.call("DELETE", "/%s/%s" % (COLL[kind], release_ids(env)[kind]))
            print(kind, st)
            ctl.call("POST", "/ctl/advance", {})
            if st not in (200, 202, 204):
                sys.exit(1)
    elif cmd == "writes":
        rel = [a for a in c.audit_records(env) if a.get("principal") == "relay"]
        print(sum(1 for a in rel if a.get("write_applied")))
    elif cmd == "settle":
        # how many reads a new object of the type needs before it leaves its creating state (the mock's settle rule is an assumption, the test chooses it)
        print(ctl.call("POST", "/ctl/settle", {"type": args[0], "reads": int(args[1])})[0])
    elif cmd == "keep":
        # the Relay's state (packages, ledger) and the public release material, in the layout of the other scenarios, so that the offline stage can verify them
        import shutil
        dst = args[0]
        c.copy_relay_state(env, os.path.join(dst, "relay"))
        for part in ("config", "verify"):
            if os.path.isdir(os.path.join(env.rel, part)):
                shutil.copytree(os.path.join(env.rel, part), os.path.join(dst, "release", part), dirs_exist_ok=True)
        shutil.copy(os.path.join(env.rel, "release.json"), os.path.join(dst, "release"))
        print("kept")
    elif cmd == "live-ids":
        objs = c.export(env)["final"]["objects"]
        print(json.dumps({k: [o["id"] for o in objs[k] if o.get("lifecycleState") not in ("TERMINATED", "TERMINATING")] for k in ("vcn", "subnet", "instance")}, sort_keys=True))
    elif cmd == "relay-audit":
        for a in c.audit_records(env):
            if a.get("principal") == "relay":
                print(json.dumps({k: a.get(k) for k in ("method", "path", "status", "operation", "write_attempt", "write_applied", "error", "fault")}, sort_keys=True))
    elif cmd == "objects":
        print(json.dumps({k: len(v) for k, v in c.export(env)["final"]["objects"].items()}))
    else:
        raise SystemExit("unknown command")


if __name__ == "__main__":
    main()
