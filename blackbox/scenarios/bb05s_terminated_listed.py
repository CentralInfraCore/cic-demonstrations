# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""BB-05s: the provider keeps a terminated Subnet in its listings (the catalog assumes it does not). Measures what the Relay does with it.

The delete of the VCN asks the provider for the VCN's subnets; a terminated Subnet that is still listed is a dependent to the Relay's dependents read.
This is a sensitivity of the Relay to a provider fact nobody has measured for VCN and Subnet, recorded as a finding (BB-F5), not graded as a defect.

usage: bb05s_terminated_listed.py <work-dir> <out-dir>
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
import bbclient as b  # noqa: E402
import bbflow as f  # noqa: E402


def ans(res):
    return (res or {}).get("answer") or {}


def main():
    work, out = sys.argv[1:3]
    s = f.Stack(work, out)
    chk = f.Checks()
    s.start()
    s.ctl.call("POST", "/ctl/terminated-listed", {"type": "subnet", "listed": True})
    ads = {}
    for k in ("vcn", "subnet", "instance"):
        r = s.adopt(k)
        ads[k] = (ans(r).get("adopt") or {}).get("approval_digest")
        chk.check("BB-05s adopt %s" % k, bool(r) and r["http"] == 200, "HTTP 200", r and r["http"])
    steps = {}
    for kind in ("instance", "subnet"):
        r, _t = b.drive(s.env, "delete:" + kind, resource=s.id(kind), extra={"CIC_DEMO_ORIGIN": "adopted", "CIC_DEMO_APPROVAL": ads[kind]})
        chk.check("BB-05s delete %s goes" % kind, bool(r) and r["http"] == 200, "HTTP 200", r and r["http"])
        dad, dec = ans(r).get("approval_digest"), ans(r).get("decision")
        dec = dec if isinstance(dec, str) else json.dumps(dec)
        cl = None
        for _ in range(4):
            cl, _t = b.drive(s.env, "close:" + kind, resource=s.id(kind), extra={"CIC_DEMO_APPROVAL": dad, "CIC_DEMO_DECISION": dec})
            if cl and cl["http"] == 200:
                break
        steps["close-" + kind] = cl and cl["http"]
        chk.check("BB-05s close %s (the absence judge honours the terminal state)" % kind, bool(cl) and cl["http"] == 200, "HTTP 200", {"http": cl and cl["http"], "answer": json.dumps(ans(cl))[:200]})
    listing = [(x["lifecycleState"]) for x in s.op.call("GET", "/subnets", query={"compartmentId": "ocid1.compartment.oc1..demoscope0001", "vcnId": s.id("vcn")})[1]]
    chk.check("BB-05s the provider still lists the terminated Subnet", listing == ["TERMINATED"], ["TERMINATED"], listing)
    m = s.mark()
    r, _t = b.drive(s.env, "delete:vcn", resource=s.id("vcn"), extra={"CIC_DEMO_ORIGIN": "adopted", "CIC_DEMO_APPROVAL": ads["vcn"]})
    wr = s.relay_writes(m)
    err = ((ans(r).get("delete") or {}).get("error") or ans(r).get("error") or {})
    chk.check("BB-05s MEASURED: the Relay's delete of the VCN is refused while the terminated Subnet is listed", bool(r) and r["http"] == 422 and err.get("code") == "DEPENDENTS_PRESENT", "HTTP 422 DEPENDENTS_PRESENT (the measured behaviour, finding BB-F5)", {"http": r and r["http"], "code": err.get("code"), "detail": err.get("detail")})
    chk.check("BB-05s no provider write for the refused delete", wr["write_attempts"] == 0, "0", wr["write_attempts"])
    doc, state, final, audit = s.finish({"checks": chk.rows, "check_summary": chk.summary(), "steps_detail": steps})
    print(json.dumps(chk.summary()))
    for x in chk.rows:
        if x["result"] != "PASS":
            print("FAIL", x["check"], "| seen:", json.dumps(x["seen"])[:400])


if __name__ == "__main__":
    main()
