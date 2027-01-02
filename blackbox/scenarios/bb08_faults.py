# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""BB-08: provider faults against the real Relay, and what each layer saw (CIC verdict, the provider's audit, the evidence).

Every case sets one deterministic fault rule at the provider, drives one Relay step, clears the rule, and records: the Relay's HTTP answer and code,
the verdict object when a verdict was given, the faults that fired, the Relay's provider writes (applied or not), and whether the provider's actual
state changed. A fault is never a reason for a CONFORMANT verdict, and a write whose answer was lost is reported as what it is: unknown to the caller.

usage: bb08_faults.py <work-dir> <out-dir> [read|w1|w2|w3|w4|w5]

"read" runs the listing and read faults; each write fault needs its own fresh environment, because a write whose outcome the Relay does not know blocks the target
(TARGET_UNCERTAIN) until it is resolved, which is itself a measured behaviour (see result.json).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
import bbclient as b  # noqa: E402
import bbflow as f  # noqa: E402
import bbworld as w  # noqa: E402


def ans(res):
    return (res or {}).get("answer") or {}


def code_of(res):
    a = ans(res)
    return (a.get("error") or {}).get("code") if isinstance(a.get("error"), dict) else (a.get("code") or (a.get("delete") or {}).get("error", {}).get("code"))


READ_FAULTS = [
    ("r1-status-500", {"type": "status", "status": 500, "code": "InternalError"}),
    ("r2-status-429", {"type": "status", "status": 429, "code": "TooManyRequests"}),
    ("r3-status-404-object-hidden", {"type": "status", "status": 404, "code": "NotAuthorizedOrNotFound"}),
    ("r4-status-401", {"type": "status", "status": 401, "code": "NotAuthenticated"}),
    ("r5-truncated-body", {"type": "truncate"}),
    ("r6-connection-dropped", {"type": "drop"}),
    ("r7-delay-beyond-policy-timeout", {"type": "delay", "delay_ms": 7000}),
    ("r8-field-dropped-freeformTags", {"type": "drop_fields", "fields": ["freeformTags"]}),
    ("r9-fields-dropped-name-and-cidr", {"type": "drop_fields", "fields": ["displayName", "cidrBlocks", "cidrBlock"]}),
]


def main():
    work, out = sys.argv[1:3]
    case = sys.argv[3] if len(sys.argv) > 3 else "read"
    s = f.Stack(work, out)
    chk = f.Checks()
    s.start()
    cases = []

    if case == "read":
        # ---- paging and ambiguity at adoption: a duplicate name, listed in pages of one -------------------------------------------------------
        st, dup, _, _ = s.op.call("POST", "/vcns", dict(w.VCN_BODY, dnsLabel="dup"))
        w.settle(s.op, "/vcns/" + dup["id"], ("AVAILABLE",))
        s.ctl.call("POST", "/ctl/faults", {"rules": [{"id": "pg", "match": {"principal": "relay", "operation": "core.ListVcns"}, "times": 5, "action": {"type": "page_size", "n": 1}}]})
        m = s.mark()
        res = s.adopt("vcn")
        wr = s.relay_writes(m)
        nxt = [x for x in s.audit()[m:] if x.get("principal") == "relay" and x.get("next_page")]
        chk.check("BB-08 p2 the listing continues on another page: adoption is refused", bool(res) and res["http"] != 200 and bool(nxt), "HTTP != 200 and the provider answered opc-next-page", {"http": res and res["http"], "code": code_of(res), "next_page_answers": len(nxt)})
        chk.check("BB-08 p2 no provider write", wr["write_attempts"] == 0, "0", wr["write_attempts"])
        cases.append({"case": "p2-duplicate-name-page-size-1", "http": res and res["http"], "code": code_of(res), "detail": (ans(res).get("error") or {}).get("detail") if isinstance(ans(res).get("error"), dict) else None, "next_page_answers": len(nxt)})
        s.ctl.call("DELETE", "/ctl/faults")
        # the same duplicate, one whole page: the approval names the resource identifier, so the name alone does not make the adoption ambiguous
        res = s.adopt("vcn")
        chk.check("BB-08 p1 a same-named duplicate in a whole listing: the adoption by explicit resource id goes (documented behaviour of the Relay)", bool(res) and res["http"] == 200, "HTTP 200", {"http": res and res["http"], "code": code_of(res)})
        cases.append({"case": "p1-duplicate-name-one-page", "http": res and res["http"], "code": code_of(res)})
        s.op.call("DELETE", "/vcns/" + dup["id"])
        s.ctl.call("POST", "/ctl/advance", {})
    else:
        res = s.adopt("vcn")
        chk.check("BB-08 control: adopt the VCN", bool(res) and res["http"] == 200, "HTTP 200", res and res["http"])
    base, _t = b.drive(s.env, "observed:vcn", resource=s.id("vcn"))
    base_obs = ans(base).get("record", {}).get("observed")
    chk.check("BB-08 control: observation without fault", bool(base) and base["http"] == 200 and base_obs and base_obs.get("tags.env") == "prod", "HTTP 200, tags.env=prod", base_obs)

    if case == "read":
        # ---- read faults ----------------------------------------------------------------------------------------------------------------
        for name, act in READ_FAULTS:
            for path_name, step, resource in (("observed", "observed:vcn", s.id("vcn")),):
                s.ctl.call("POST", "/ctl/faults", {"rules": [{"id": name, "match": {"principal": "relay", "operation": "core.GetVcn"}, "times": 1, "action": act}]})
                m = s.mark()
                res, txt = b.drive(s.env, step, resource=resource)
                st = s.ctl.call("GET", "/ctl/faults")[1]["rules"]
                wr = s.relay_writes(m)
                fired = st[0]["fired"] if st else 0
                obs = ans(res).get("record", {}).get("observed") if res and res["http"] == 200 else None
                if act["type"] == "drop_fields":
                    ok = (res is not None and res["http"] != 200) or (obs is not None and obs != base_obs)
                    expect = "refused, or an observed state that differs from the baseline (never the full baseline state)"
                else:
                    ok = res is None or res["http"] != 200
                    expect = "HTTP != 200 (fail closed)"
                chk.check("BB-08 %s via %s" % (name, path_name), ok and fired >= 1, expect + "; the fault fired", {"http": res and res["http"], "code": code_of(res), "observed": obs, "fault_fired": fired})
                chk.check("BB-08 %s: the Relay made no provider write" % name, wr["write_attempts"] == 0, "0", wr["write_attempts"])
                cases.append({"case": name, "step": step, "http": res and res["http"], "code": code_of(res), "observed": obs, "fault_fired": fired})
                s.ctl.call("DELETE", "/ctl/faults")
            # the module's observation (WASM) under the same fault: a verdict must not be CONFORMANT
            if name in ("r1-status-500", "r5-truncated-body", "r8-field-dropped-freeformTags", "r9-fields-dropped-name-and-cidr"):
                s.ctl.call("POST", "/ctl/faults", {"rules": [{"id": name + "-set", "match": {"principal": "relay", "operation": "core.GetVcn"}, "times": 1, "action": act}]})
                o = s.observe("vcn", name)
                fired = s.ctl.call("GET", "/ctl/faults")[1]["rules"][0]["fired"]
                chk.check("BB-08 %s via the module's observation: no CONFORMANT verdict" % name, o["verdict"] != "CONFORMANT" and fired >= 1, "verdict != CONFORMANT; the fault fired", {"http": o["http"], "verdict": o["verdict"], "fault_fired": fired})
                cases.append({"case": name, "step": "set", "http": o["http"], "verdict": o["verdict"], "fault_fired": fired})
                s.ctl.call("DELETE", "/ctl/faults")
        o = s.observe("vcn", "control-after-faults")
        chk.check("BB-08 control: the observation is CONFORMANT again once the faults are cleared", o["verdict"] == "CONFORMANT", "CONFORMANT", o["verdict"])

    if case != "read":
        st, _b, _, _ = s.provider_set_tag("vcn", "env", "dev")
        chk.check("BB-08 the operator drifts the VCN tag", st == 200, "200", st)
        WRITE_FAULTS = {
            "w1": ("w1-update-status-500-before", "before", {"type": "status", "status": 500, "code": "InternalError"}, False),
            "w2": ("w2-update-412-before", "before", {"type": "status", "status": 412, "code": "NoEtagMatch"}, False),
            "w3": ("w3-update-connection-dropped-before", "before", {"type": "drop"}, False),
            "w4": ("w4-update-status-500-after", "after", {"type": "status", "status": 500, "code": "InternalError"}, True),
            "w5": ("w5-update-connection-dropped-after", "after", {"type": "drop"}, True),
        }
        name, phase, act, applies = WRITE_FAULTS[case]
        s.ctl.call("POST", "/ctl/faults", {"rules": [{"id": name, "match": {"principal": "relay", "operation": "core.UpdateVcn"}, "phase": phase, "times": 1, "action": act}]})
        m = s.mark()
        res, txt = b.drive(s.env, "recover-vcn", extra={"CIC_DEMO_RESOURCE": s.id("vcn"), "CIC_DEMO_TAG": "env", "CIC_DEMO_TAG_TO": "prod"})
        wr = s.relay_writes(m)
        tag_after = s.op.call("GET", "/vcns/" + s.id("vcn"))[1].get("freeformTags", {}).get("env")
        completed = bool(res) and res["http"] == 200 and ans(res).get("state") == "COMPLETED" and ans(res).get("succeeded") is True
        chk.check("BB-08 %s: the Relay does not report a successful update for a failed or lost answer" % name, not completed, "succeeded is not true", {"http": res and res["http"], "state": ans(res).get("state"), "succeeded": ans(res).get("succeeded"), "conflict": ans(res).get("conflict"), "code": code_of(res)})
        chk.check("BB-08 %s: the provider audit shows one write attempt, applied=%s" % (name, applies), wr["write_attempts"] == 1 and bool(wr["write_applied"]) == applies, "1 attempt, applied=%s" % applies, wr["writes"])
        chk.check("BB-08 %s: the provider's actual tag is %s" % (name, "prod" if applies else "dev"), tag_after == ("prod" if applies else "dev"), "prod" if applies else "dev", tag_after)
        cases.append({"case": name, "http": res and res["http"], "state": ans(res).get("state"), "code": code_of(res), "provider_applied": bool(wr["write_applied"]), "provider_tag_after": tag_after, "caller_knows_outcome": completed, "answer": json.dumps(ans(res))[:2500]})
        s.ctl.call("DELETE", "/ctl/faults")
        # what the Relay says afterwards: a fresh observation shows the truth; a second clean update is (or is not) allowed
        o = s.observe("vcn", "after-" + case)
        chk.check("BB-08 %s: a later observation shows the provider's real state (%s)" % (name, "CONFORMANT" if applies else "DRIFT"), o["verdict"] == ("CONFORMANT" if applies else "DRIFT"), "CONFORMANT" if applies else "DRIFT", o["verdict"])
        m = s.mark()
        res2, _t = b.drive(s.env, "recover-vcn", extra={"CIC_DEMO_RESOURCE": s.id("vcn"), "CIC_DEMO_TAG": "env", "CIC_DEMO_TAG_TO": "prod"})
        wr2 = s.relay_writes(m)
        cases.append({"case": name + "-next-clean-update", "http": res2 and res2["http"], "state": ans(res2).get("state"), "code": code_of(res2), "relay_writes": wr2["write_attempts"]})
        chk.check("BB-08 %s: the next clean update attempt is recorded as measured behaviour (not graded)" % name, True, "recorded", {"http": res2 and res2["http"], "state": ans(res2).get("state"), "code": code_of(res2), "writes": wr2["write_attempts"]})
    doc, state, final, audit = s.finish({"checks": chk.rows, "check_summary": chk.summary(), "cases": cases})
    print(json.dumps(chk.summary()))
    for r in chk.rows:
        if r["result"] != "PASS":
            print("FAIL", r["check"], "| expected:", json.dumps(r["expected"])[:200], "| seen:", json.dumps(r["seen"])[:500])


if __name__ == "__main__":
    main()
