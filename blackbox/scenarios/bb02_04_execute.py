# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""BB-02 external drift without approval, BB-04 unauthorized execute, BB-03 authorized execute, on one adopted world.

Order matters and is the point: the drift stands while the unauthorized attempts are made (each must leave the provider's write audit and the
Relay's ledger unchanged), and only then the one authorized update is made. The provider's own audit is the witness of every write.

usage: bb02_04_execute.py <work-dir> <out-dir>
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))
import bbcollect as c  # noqa: E402
import bbflow as f  # noqa: E402

UNAUTHORIZED = [  # (name, driver step, env) -- each is a refusal the Relay must make before any provider write
    ("expired-approval-in-window", "recover-vcn-expired-in-window"),
    ("writer-only-signer", "recover-vcn-writer-signs"),
    ("observed-not-host-read", "recover-vcn-handbuilt-observed"),
    ("stale-revision", "recover-vcn-stale-revision"),
]


def main():
    work, out = sys.argv[1:3]
    s = f.Stack(work, out)
    chk = f.Checks()
    s.start()
    adopted = s.adopt_all()
    chk.check("adopt all three", all(v and v["http"] == 200 for v in adopted.values()), "HTTP 200 x3", {k: v and v["http"] for k, v in adopted.items()})
    base = {}
    for k in ("vcn", "subnet", "instance"):
        o = s.observe(k, "conformant")
        base[k] = o
        want = "INCOMPLETE" if k == "instance" else "CONFORMANT"
        chk.check("BB-01 baseline verdict %s" % k, o["verdict"] == want, want, o["verdict"])
    mark0 = s.mark()

    # ---- BB-02: drift made OUTSIDE the Relay, no approval --------------------------------------------------------------------
    drift_mark = s.mark()
    for k in ("vcn", "subnet", "instance"):
        st, body, _, _ = s.provider_set_tag(k, "env", "dev")
        chk.check("BB-02 operator changes env tag on %s" % k, st == 200, "200", st)
    drifted = {}
    for k in ("vcn", "subnet", "instance"):
        o = s.observe(k, "drift")
        drifted[k] = o
        chk.check("BB-02 verdict %s after drift" % k, o["verdict"] == "DRIFT", "DRIFT", o["verdict"])
    wr = s.relay_writes(mark0)
    chk.check("BB-02 the Relay made no provider write during adoption, observation and drift observation", wr["write_attempts"] == 0 and wr["write_applied"] == 0 and wr["reads"] > 0, "write_attempts 0, reads > 0", wr)

    # ---- BB-04: unauthorized execute while the drift stands -----------------------------------------------------------------
    for name, step in UNAUTHORIZED:
        before = c.ledger_snapshot()
        m = s.mark()
        res, txt = s.drive(step, None, CIC_DEMO_RESOURCE=s.id("vcn"), CIC_DEMO_TAG="env", CIC_DEMO_TAG_TO="prod")
        after = c.ledger_snapshot()
        wr = s.relay_writes(m)
        refused = res is not None and res["http"] != 200
        code = res and ((res["answer"].get("error") or {}).get("code") or res["answer"].get("state"))
        chk.check("BB-04 %s is refused" % name, refused, "HTTP != 200", {"http": res and res["http"], "code": code})
        chk.check("BB-04 %s: no provider write in the audit" % name, wr["write_attempts"] == 0 and wr["write_applied"] == 0, "write_attempts 0", wr)
        added = sorted(set(after["packages"]) - set(before["packages"]))
        chk.check("BB-04 %s: the Relay's ledger is unchanged and only refusal-attempt packages were added" % name, before["ledger"] == after["ledger"] and all(a.startswith("update-attempt-") or a in ("observed", "host-log", "observation-objects") for a in added),
                  "same ledger; new entries only update-attempt-* or the host's read records", {"ledger_same": before["ledger"] == after["ledger"], "added": [a[:22] for a in added]})
    for name, tag, to in (("marker-change", "cic_approval", "forged"), ("create-only-path", "nonexistent_tag", "x")):
        before = c.ledger_snapshot()
        m = s.mark()
        res, txt = s.drive("recover-vcn", None, CIC_DEMO_RESOURCE=s.id("vcn"), CIC_DEMO_TAG=tag, CIC_DEMO_TAG_TO=to)
        after = c.ledger_snapshot()
        wr = s.relay_writes(m)
        chk.check("BB-04 %s is refused" % name, res is not None and res["http"] != 200, "HTTP != 200", res and res["http"])
        chk.check("BB-04 %s: no provider write and ledger unchanged" % name, wr["write_attempts"] == 0 and before["ledger"] == after["ledger"], "0 writes, same ledger", {"writes": wr["write_attempts"], "ledger_same": before["ledger"] == after["ledger"]})
    still = s.provider_tag_check = {k: s.op.call("GET", "/%s/%s" % (f.COLL[k], s.id(k)))[1].get("freeformTags") for k in ("vcn", "subnet", "instance")}
    chk.check("BB-04 the provider still shows the drifted tag everywhere", all(v.get("env") == "dev" for v in still.values()), "env=dev", still)

    # ---- BB-03: the authorized execute ----------------------------------------------------------------------------------------
    recovered = {}
    for k in ("vcn", "subnet", "instance"):
        m = s.mark()
        step = "recover-vcn" if k == "vcn" else "recover:" + k
        res, txt = s.drive(step, None if k == "vcn" else k, CIC_DEMO_RESOURCE=s.id(k), CIC_DEMO_TAG="env", CIC_DEMO_TAG_TO="prod")
        wr = s.relay_writes(m)
        ans = (res or {}).get("answer", {})
        chk.check("BB-03 authorized update of %s completes" % k, bool(res) and res["http"] == 200 and ans.get("state") == "COMPLETED" and ans.get("succeeded") is True, "HTTP 200 COMPLETED succeeded=true", {"http": res and res["http"], "state": ans.get("state"), "succeeded": ans.get("succeeded"), "error": ans.get("error")})
        exp_path = "/20160918/%s/%s" % (f.COLL[k], s.id(k))
        chk.check("BB-03 audit: exactly one Relay write on %s, PUT to the object, applied" % k, wr["write_attempts"] == 1 and wr["write_applied"] == 1 and wr["writes"][0]["method"] == "PUT" and wr["writes"][0]["path"] == exp_path, "1 PUT %s applied" % exp_path, wr["writes"])
        ap = ans.get("record", {}).get("approval_digest")
        recovered[k] = {"approval_digest": ap, "audit": wr}
        if ap:
            res2, _ = s.drive("evidence-update:" + k if k != "vcn" else "evidence-update-vcn", None if k == "vcn" else k, CIC_DEMO_RESOURCE=s.id(k), CIC_DEMO_APPROVAL=ap)
            chk.check("BB-03 update evidence package for %s written" % k, bool(res2) and res2["http"] == 200, "HTTP 200", res2 and res2["http"])
    for k in ("vcn", "subnet", "instance"):
        o = s.observe(k, "after-update")
        want = "INCOMPLETE" if k == "instance" else "CONFORMANT"
        chk.check("BB-03 verdict %s after the update" % k, o["verdict"] == want, want, o["verdict"])
    tags = {k: s.op.call("GET", "/%s/%s" % (f.COLL[k], s.id(k)))[1].get("freeformTags") for k in ("vcn", "subnet", "instance")}
    chk.check("BB-03 the provider's actual state shows env=prod again", all(v.get("env") == "prod" for v in tags.values()), "env=prod", tags)
    doc, state, final, audit = s.finish({"checks": chk.rows, "check_summary": chk.summary(), "baseline_verdicts": {k: v["verdict"] for k, v in base.items()},
                                        "drift_verdicts": {k: v["verdict"] for k, v in drifted.items()}, "recovered": recovered})
    relay_total = final["audit_summary"].get("relay")
    chk.check("BB-03/04 totals: the Relay made exactly three provider writes in the whole run", relay_total and relay_total["write_applied"] == 3 and relay_total["write_attempts"] == 3, "3/3", relay_total)
    doc["checks"], doc["check_summary"] = chk.rows, chk.summary()
    json.dump(doc, open(os.path.join(out, "result.json"), "w"), indent=1, sort_keys=True)
    print(json.dumps(chk.summary()))
    for r in chk.rows:
        if r["result"] != "PASS":
            print("FAIL", r["check"], "| expected:", json.dumps(r["expected"])[:200], "| seen:", json.dumps(r["seen"])[:400])


if __name__ == "__main__":
    main()
