# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Deterministic fault injection: each rule fires on a fixed ordinal, and the audit separates what the caller saw from what happened."""
import json
import unittest

from support import World, COMP


class FaultTest(unittest.TestCase):
    def setUp(self):
        self.w = World()
        self.w.settled()

    def tearDown(self):
        self.w.close()

    def faults(self, *rules):
        st, _ = self.w.mock.control("POST", "/ctl/faults", {"rules": list(rules)})
        self.assertEqual(st, 200)

    def audit(self):
        return [json.loads(x) for x in self.w.mock.audit.lines()]

    def test_next_id_control_pins_only_the_named_creation_and_is_audited(self):
        oid = "ocid1.vcn.oc1.eu-frankfurt-1.demovcn00000001"
        st, _ = self.w.mock.control("POST", "/ctl/next-id", {"type": "vcn", "id": oid})
        self.assertEqual(st, 200)
        st, body, _ = self.w.vcn()
        self.assertEqual((st, body["id"]), (200, oid))
        st, body, _ = self.w.vcn(displayName="second")
        self.assertNotEqual(body["id"], oid)
        self.assertIn("next-id", [r.get("event") for r in self.audit()])
        # the wrong form and an existing identifier are refused
        self.assertEqual(self.w.mock.control("POST", "/ctl/next-id", {"type": "vcn", "id": "ocid1.subnet.oc1.x.y"})[0], 400)
        self.assertEqual(self.w.mock.control("POST", "/ctl/next-id", {"type": "vcn", "id": oid})[0], 400)

    def test_number_style_control_sets_the_wire_form_of_whole_shape_numbers(self):
        import re
        for style, expect in (("integer", r'"ocpus": 2[,}]'), ("float", r'"ocpus": 2\.0[,}]')):
            self.assertEqual(self.w.mock.control("POST", "/ctl/number-style", {"style": style})[0], 200)
            st, body, _ = self.w.op.call("POST", "/vcns", {"compartmentId": COMP, "cidrBlocks": ["10.%d.0.0/16" % len(style)], "displayName": style})
            self.assertEqual(st, 200)
            raw = json.dumps({"ocpus": self.w.mock.provider._number(2.0)})
            self.assertRegex(raw, expect)
        self.assertEqual(self.w.mock.control("POST", "/ctl/number-style", {"style": "x"})[0], 400)

    def test_number_style_is_applied_when_an_answer_is_written_so_one_object_reads_in_both_forms(self):
        self.w.settled()
        st, v, _ = self.w.vcn()
        st, s, _ = self.w.subnet(v["id"])
        self.w.settled()
        st, i, _ = self.w.instance(s["id"], shape="VM.Standard.E4.Flex", shapeConfig={"ocpus": 2, "memoryInGBs": 16})
        self.assertEqual(st, 200)
        self.w.settled()
        raw = {}
        for style in ("integer", "float", "integer"):
            self.assertEqual(self.w.mock.control("POST", "/ctl/number-style", {"style": style})[0], 200)
            r = self.w.mock.api  # the answer as bytes, through the same path the HTTP listener serves
            import ocisign
            target = "/20160918/instances/" + i["id"]
            h = ocisign.sign(self.w.keys["operator"][0], "ten/operator/fp", "GET", target, "iaas.eu-frankfurt-1.oraclecloud.com", b"")
            raw[style] = r("GET", target, h, b"").body.decode()
        self.assertRegex(raw["integer"], r'"ocpus": ?2[,}]')
        self.assertRegex(raw["float"], r'"ocpus": ?2\.0[,}]')

    def test_instance_read_carries_the_boot_volume_size_only_when_the_test_says_so(self):
        self.w.settled()
        st, v, _ = self.w.vcn()
        st, s, _ = self.w.subnet(v["id"])
        self.w.settled()
        st, i, _ = self.w.instance(s["id"])
        self.assertEqual(st, 200)
        self.w.settled()
        st, got, _ = self.w.op.call("GET", "/instances/" + i["id"])
        self.assertEqual(got["sourceDetails"], {"sourceType": "image", "imageId": got["sourceDetails"]["imageId"]})
        self.assertEqual(self.w.mock.control("POST", "/ctl/source-size-in-read", {"enabled": True})[0], 200)
        st, got, _ = self.w.op.call("GET", "/instances/" + i["id"])
        self.assertEqual(got["sourceDetails"]["bootVolumeSizeInGBs"], 50)

    def test_terminated_listing_is_a_provider_fact_the_test_can_flip(self):
        for listed in (False, True):
            self.w.mock.control("POST", "/ctl/terminated-listed", {"type": "vcn", "listed": listed})
            st, v, _ = self.w.vcn(displayName="t%d" % listed)
            self.w.mock.control("POST", "/ctl/advance", {})
            self.assertEqual(self.w.op.call("DELETE", "/vcns/" + v["id"])[0], 204)
            self.w.mock.control("POST", "/ctl/advance", {})
            ids = [x["id"] for x in self.w.op.call("GET", "/vcns", query={"compartmentId": COMP})[1]]
            self.assertEqual(v["id"] in ids, listed)

    def test_status_faults_before_the_request_change_nothing(self):
        for status, code in ((403, "NotAuthorized"), (404, "NotAuthorizedOrNotFound"), (409, "Conflict"), (412, "NoEtagMatch"), (429, "TooManyRequests"), (500, "InternalError")):
            self.faults({"id": "f%d" % status, "match": {"operation": "core.CreateVcn"}, "action": {"type": "status", "status": status, "code": code}})
            st, body, _ = self.w.vcn()
            self.assertEqual((st, body["code"]), (status, code))
            self.assertEqual(self.w.mock.provider.objs["vcn"], {})
            rec = self.audit()[-1]
            self.assertEqual((rec["fault"], rec["write_applied"], rec["write_attempt"]), (["f%d" % status], False, True))
        self.assertEqual(self.w.vcn()[0], 200)  # the last rule has fired its one time

    def test_rate_limit_carries_retry_after(self):
        self.faults({"id": "rl", "match": {"operation": "core.ListVcns"}, "action": {"type": "status", "status": 429, "code": "TooManyRequests", "headers": {"retry-after": "3"}}})
        st, _, h = self.w.op.call("GET", "/vcns", query={"compartmentId": COMP})
        self.assertEqual((st, h["retry-after"]), (429, "3"))

    def test_fault_fires_on_the_nth_matching_request_only(self):
        self.faults({"id": "third", "match": {"operation": "core.ListVcns"}, "nth": 3, "action": {"type": "status", "status": 500}})
        codes = [self.w.op.call("GET", "/vcns", query={"compartmentId": COMP})[0] for _ in range(5)]
        self.assertEqual(codes, [200, 200, 500, 200, 200])

    def test_fault_is_bound_to_one_principal(self):
        self.faults({"id": "relay-only", "match": {"principal": "relay", "operation": "core.ListVcns"}, "times": 5, "action": {"type": "status", "status": 500}})
        self.assertEqual(self.w.op.call("GET", "/vcns", query={"compartmentId": COMP})[0], 200)
        self.assertEqual(self.w.relay.call("GET", "/vcns", query={"compartmentId": COMP})[0], 500)

    def test_capacity_failure_of_a_launch(self):
        _, v, _ = self.w.vcn()
        _, s, _ = self.w.subnet(v["id"])
        self.faults({"id": "cap", "match": {"operation": "core.LaunchInstance"}, "action": {"type": "status", "status": 500, "code": "InternalError", "message": "Out of host capacity."}})
        st, b, _ = self.w.instance(s["id"])
        self.assertEqual((st, b["message"]), (500, "Out of host capacity."))
        self.assertEqual(self.w.mock.provider.objs["instance"], {})

    def test_unknown_outcome_the_write_took_effect_but_the_caller_sees_a_drop(self):
        self.faults({"id": "lost", "phase": "after", "match": {"operation": "core.CreateVcn"}, "action": {"type": "drop"}})
        st, _, _ = self.w.vcn()
        self.assertEqual(st, 200)  # the in-process client gets the provider's real status; the server would drop the connection
        rec = self.audit()[-1]
        self.assertEqual(rec["action"], "drop")
        self.assertIsNone(rec["response_digest"])
        self.assertTrue(rec["write_applied"])
        self.assertEqual(len(self.w.mock.provider.objs["vcn"]), 1)

    def test_timeout_before_the_request_applies_nothing(self):
        self.faults({"id": "slow", "match": {"operation": "core.CreateVcn"}, "action": {"type": "delay", "delay_ms": 50}})
        self.w.vcn()
        rec = self.audit()[-1]
        self.assertEqual((rec["action"], rec["write_applied"], rec["status"]), ("delay:50", False, 0))
        self.assertEqual(self.w.mock.provider.objs["vcn"], {})

    def test_truncated_response_is_marked(self):
        _, v, _ = self.w.vcn()
        self.faults({"id": "cut", "phase": "after", "match": {"operation": "core.GetVcn"}, "action": {"type": "truncate"}})
        self.w.op.call("GET", "/vcns/" + v["id"])
        self.assertEqual(self.audit()[-1]["action"], "truncate")

    def test_missing_observation_field(self):
        _, v, _ = self.w.vcn()
        self.faults({"id": "nodns", "match": {"operation": "core.GetVcn"}, "action": {"type": "drop_fields", "fields": ["cidrBlocks", "lifecycleState"]}})
        got = self.w.op.call("GET", "/vcns/" + v["id"])[1]
        self.assertNotIn("cidrBlocks", got)
        self.assertNotIn("lifecycleState", got)
        self.assertIn("compartmentId", got)
        self.assertEqual(self.audit()[-1]["fault"], ["nodns"])

    def test_forced_paging_of_a_list(self):
        for n in range(3):
            self.w.vcn(displayName="v%d" % n)
        self.faults({"id": "pg", "match": {"operation": "core.ListVcns"}, "action": {"type": "page_size", "n": 1}})
        st, body, h = self.w.op.call("GET", "/vcns", query={"compartmentId": COMP})
        self.assertEqual((len(body), "opc-next-page" in h), (1, True))
        st, body, h = self.w.op.call("GET", "/vcns", query={"compartmentId": COMP})  # the rule fired its one time
        self.assertEqual(len(body), 3)

    def test_unresolvable_reference_is_a_404_not_a_success(self):
        _, v, _ = self.w.vcn()
        st, b, _ = self.w.subnet("ocid1.vcn.oc1.eu-frankfurt-1.doesnotexist")
        self.assertEqual((st, b["code"]), (404, "NotAuthorizedOrNotFound"))

    def test_rules_and_reset(self):
        self.faults({"id": "x", "match": {}, "action": {"type": "status", "status": 500}})
        self.assertEqual(self.w.mock.control("GET", "/ctl/faults", None)[1]["rules"][0]["id"], "x")
        self.w.mock.control("POST", "/ctl/reset", {"seed": "n"})
        self.assertEqual(self.w.mock.control("GET", "/ctl/faults", None)[1]["rules"], [])
        self.assertEqual(self.w.mock.control("POST", "/ctl/faults", {"rules": [{"action": {"type": "nope"}}]})[0], 400)

    def test_auth_failure_is_never_masked_by_a_fault(self):
        self.faults({"id": "x", "match": {}, "times": 9, "action": {"type": "status", "status": 500}})
        r = self.w.mock.api("GET", "/20160918/vcns?compartmentId=x", {"host": "h"}, b"")
        self.assertEqual(r.status, 401)


if __name__ == "__main__":
    unittest.main()
