# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""BB-05 dependency protection (the Relay and the provider judged separately) and BB-06 external deletion, ending of the binding, re-creation.

usage: bb05_06_lifecycle.py <work-dir> <out-dir>
"""
import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
import bbclient as b  # noqa: E402
import bbcollect as c  # noqa: E402
import bbflow as f  # noqa: E402
import bbworld as w  # noqa: E402

ROLE = "cic-ref:%s:%s"


def ans(res):
    return (res or {}).get("answer") or {}


def bound_id(res):
    o = (ans(res).get("bound") or {}).get("object", "")
    return o[4:] if o.startswith("obj|") else o


def main():
    work, out = sys.argv[1:3]
    s = f.Stack(work, out, ids="pinned")
    chk = f.Checks()
    s.start()  # the operator makes the three objects; the demonstration release pins these identifiers (finding BB-F1)
    ids, ads = {k: s.id(k) for k in ("vcn", "subnet", "instance")}, {}
    for kind in ("vcn", "subnet", "instance"):
        res = s.adopt(kind)
        ok = bool(res) and res["http"] == 200
        chk.check("BB-05 adopt %s" % kind, ok, "HTTP 200", {"http": res and res["http"], "error": ans(res).get("error")})
        ads[kind] = (ans(res).get("adopt") or {}).get("approval_digest")
    probe_m = s.mark()
    # finding probe BB-F3: the demonstration driver's synthetic create-instance body is not a body the provider API accepts
    pres, _t = b.drive(s.env, "create:instance", extra={"CIC_DEMO_PARENT": ROLE % (w.COMP, "prod-subnet"), "CIC_DEMO_NAME": "probe-instance"})
    s.bb_f3 = {"http": pres and pres["http"], "package_error": (((ans(pres).get("create") or {}).get("package") or {}).get("error") or "")[:300],
               "relay_post": [x for x in s.relay_writes(probe_m)["writes"]]}

    # the Relay's own refusal of the parent deletes (its dependents read), before any provider write
    for kind in ("vcn", "subnet"):
        m = s.mark()
        res, txt = b.drive(s.env, "delete:" + kind, resource=ids[kind], extra={"CIC_DEMO_ORIGIN": "adopted", "CIC_DEMO_APPROVAL": ads[kind]})
        wr = s.relay_writes(m)
        code = (ans(res).get("delete") or {}).get("error", {}).get("code") or (ans(res).get("error") or {}).get("code")
        chk.check("BB-05 CIC refuses to delete the %s while a dependent stands" % kind, bool(res) and res["http"] != 200, "HTTP != 200 with a refusal code", {"http": res and res["http"], "code": code})
        chk.check("BB-05 the Relay sent no DELETE for the %s" % kind, wr["write_attempts"] == 0, "write_attempts 0", wr)
    # the provider's own rule, asked by the operator directly (not through the Relay), so it is measured apart from the Relay's refusal
    m = s.mark()
    st, body, _, _ = s.op.call("DELETE", "/vcns/" + ids["vcn"])
    chk.check("BB-05 the PROVIDER itself refuses to delete the VCN with a subnet (operator, not the Relay)", st == 409, "409", {"status": st, "code": (body or {}).get("code")})
    rej = [a for a in s.audit()[m:] if a.get("principal") == "operator" and a.get("method") == "DELETE"]
    chk.check("BB-05 the provider audit shows that rejected write attempt and no applied change", len(rej) == 1 and rej[0]["write_attempt"] and not rej[0]["write_applied"], "1 attempt, 0 applied", [{"status": a["status"], "applied": a["write_applied"]} for a in rej])

    # the ordered deletes, each closed on the host's own read of the absence
    for kind in ("instance", "subnet", "vcn"):
        m = s.mark()
        res, txt = b.drive(s.env, "delete:" + kind, resource=ids[kind], extra={"CIC_DEMO_ORIGIN": "adopted", "CIC_DEMO_APPROVAL": ads[kind]})
        ok = bool(res) and res["http"] == 200
        chk.check("BB-05 CIC delete %s goes" % kind, ok, "HTTP 200", {"http": res and res["http"], "error": ans(res).get("error") or (ans(res).get("delete") or {}).get("error")})
        if not ok:
            continue
        dad, dec = ans(res).get("approval_digest"), ans(res).get("decision")
        dec = dec if isinstance(dec, str) else json.dumps(dec)
        wr = s.relay_writes(m)
        chk.check("BB-05 audit: delete %s is one Relay DELETE, applied" % kind, wr["write_applied"] == 1 and wr["writes"][0]["method"] == "DELETE", "1 DELETE applied", wr["writes"])
        cl = None
        for _ in range(4):  # the provider settles TERMINATING -> TERMINATED over reads
            cl, _t = b.drive(s.env, "close:" + kind, resource=ids[kind], extra={"CIC_DEMO_APPROVAL": dad, "CIC_DEMO_DECISION": dec})
            if cl and cl["http"] == 200:
                break
        chk.check("BB-05 close %s on the host's read of the absence" % kind, bool(cl) and cl["http"] == 200, "HTTP 200", {"http": cl and cl["http"], "answer": json.dumps(ans(cl))[:300]})

    # ---- BB-06: an object is removed OUTSIDE the Relay, the binding is ended, the object is created again -----------------------------------
    st, v, _, _ = s.op.call("POST", "/vcns", dict(w.VCN_BODY))
    v = w.settle(s.op, "/vcns/" + v["id"], ("AVAILABLE",))
    ad, _t = b.drive(s.env, "adopt:vcn", resource=v["id"])
    chk.check("BB-06 adopt the operator-made VCN", bool(ad) and ad["http"] == 200, "HTTP 200", ad and ad["http"])
    bap, bdec = (ans(ad).get("adopt") or {}).get("approval_digest"), (ans(ad).get("adopt") or {}).get("decision_digest")
    present, _t = b.drive(s.env, "list:vcn")
    ev_present = ans(present).get("evidence_base64")
    chk.check("BB-06 whole-listing read shows the object", bool(present) and present["http"] == 200 and bool(ev_present), "HTTP 200 + evidence", present and present["http"])
    m = s.mark()
    st, _b, _, _ = s.op.call("DELETE", "/vcns/" + v["id"])
    chk.check("BB-06 the operator removes the VCN outside the Relay", st in (200, 202, 204), "2xx", st)
    for _ in range(3):
        s.op.call("GET", "/vcns/" + v["id"])
    req = os.path.join(out, "end-request.json")
    json.dump({"present_evidence_base64": ev_present, "binding_approval_digest": bap, "binding_decision_digest": bdec, "resource_id": v["id"]}, open(req, "w"))
    m2 = s.mark()
    end, txt = b.drive(s.env, "end:vcn", request_file=req, extra={"CIC_DEMO_RESOURCE": v["id"]})
    wr = s.relay_writes(m2)
    chk.check("BB-06 the binding ends on the host's own second listing (object gone at the provider)", bool(end) and end["http"] == 200, "HTTP 200", {"http": end and end["http"], "answer": json.dumps(ans(end))[:500]})
    chk.check("BB-06 ending the binding sent no write to the provider", wr["write_attempts"] == 0, "write_attempts 0", wr)
    listing = s.op.call("GET", "/vcns", query={"compartmentId": w.COMP, "displayName": "prod-vcn"})[1]
    seen_states = [(x["id"][-8:], x["lifecycleState"]) for x in listing]
    s.listing_after_delete = seen_states
    m3 = s.mark()
    res, txt = b.drive(s.env, "create:vcn")
    chk.check("BB-06 CIC creates the VCN again", bool(res) and res["http"] == 200, "HTTP 200", {"http": res and res["http"], "error": ans(res).get("error")})
    if res and res["http"] == 200:
        new_id = bound_id(res)
        wr = s.relay_writes(m3)
        chk.check("BB-06 audit: one Relay POST, a new identifier", wr["write_applied"] == 1 and new_id != v["id"], "1 POST applied, id differs", {"writes": wr["writes"], "new_differs": new_id != v["id"]})
    doc, state, final, audit = s.finish({"checks": chk.rows, "check_summary": chk.summary(), "listing_of_prod_vcn_after_external_delete": seen_states, "finding_bb_f3_create_instance_probe": getattr(s, "bb_f3", None)})
    print(json.dumps(chk.summary()))
    for r in chk.rows:
        if r["result"] != "PASS":
            print("FAIL", r["check"], "| expected:", json.dumps(r["expected"])[:200], "| seen:", json.dumps(r["seen"])[:600])


if __name__ == "__main__":
    main()
