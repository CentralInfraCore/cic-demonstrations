# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Provider behaviour: state, identifiers, lifecycle, references, dependency protection, ETag, paging, audit."""
import json
import unittest

from support import World, COMP, AD
import ocisign


class ProviderTest(unittest.TestCase):
    def setUp(self):
        self.w = World()

    def tearDown(self):
        self.w.close()

    def audit(self):
        return [json.loads(x) for x in self.w.mock.audit.lines()]

    # ---- identifiers and state ---------------------------------------------------------------------------------------------
    def test_delete_and_recreate_gives_a_new_provider_id(self):
        self.w.settled()
        s, v1, _ = self.w.vcn()
        self.assertEqual(s, 200)
        self.assertEqual(self.w.op.call("DELETE", "/vcns/" + v1["id"])[0], 204)
        s, v2, _ = self.w.vcn()  # the very same request body
        self.assertEqual(s, 200)
        self.assertNotEqual(v1["id"], v2["id"])

    def test_same_seed_gives_the_same_identifiers_a_new_seed_does_not(self):
        ids = []
        for seed in ("a", "a", "b"):
            w = World(seed=seed)
            ids.append(w.vcn()[1]["id"])
            w.close()
        self.assertEqual(ids[0], ids[1])
        self.assertNotEqual(ids[0], ids[2])

    def test_create_answers_provisioning_then_settles_after_reads(self):
        s, v, h = self.w.vcn()
        self.assertEqual((s, v["lifecycleState"]), (200, "PROVISIONING"))
        self.assertIn("etag", h)
        first = self.w.op.call("GET", "/vcns/" + v["id"])[1]["lifecycleState"]
        second = self.w.op.call("GET", "/vcns/" + v["id"])[1]["lifecycleState"]
        self.assertEqual((first, second), ("PROVISIONING", "AVAILABLE"))  # settle_reads = 1: one read still sees the transition

    def test_unknown_object_is_404_and_unrelated_path_is_404(self):
        self.assertEqual(self.w.op.call("GET", "/vcns/ocid1.vcn.oc1.eu-frankfurt-1.nope")[0], 404)
        self.assertEqual(self.w.op.call("GET", "/nothing")[0], 404)

    def test_status_codes_of_the_catalog(self):
        self.w.settled()
        s, v, _ = self.w.vcn()
        self.assertEqual(s, 200)  # create answers 200 (catalog assumption create-status-200)
        self.assertEqual(self.w.op.call("PUT", "/vcns/" + v["id"], {"displayName": "n"})[0], 200)
        self.assertEqual(self.w.op.call("DELETE", "/vcns/" + v["id"])[0], 204)

    # ---- validation and references -----------------------------------------------------------------------------------------
    def test_validation_errors(self):
        self.assertEqual(self.w.op.call("POST", "/vcns", {"cidrBlocks": ["10.0.0.0/16"]})[1]["code"], "MissingParameter")
        self.assertEqual(self.w.op.call("POST", "/vcns", {"compartmentId": COMP})[1]["code"], "MissingParameter")
        self.assertEqual(self.w.vcn(cidrBlocks=["not-a-cidr"])[1]["code"], "InvalidParameter")
        self.assertEqual(self.w.vcn(surprise=1)[1]["code"], "InvalidParameter")
        self.assertEqual(self.w.vcn(freeformTags={"a": 1})[1]["code"], "InvalidParameter")

    def test_subnet_references_and_cidr_rules(self):
        self.w.settled()
        _, v, _ = self.w.vcn()
        self.assertEqual(self.w.subnet("ocid1.vcn.oc1.eu-frankfurt-1.missing")[0], 404)
        self.assertEqual(self.w.subnet(v["id"], cidr="192.168.0.0/24")[1]["code"], "InvalidParameter")  # outside the VCN
        self.assertEqual(self.w.subnet(v["id"])[0], 200)
        self.assertEqual(self.w.subnet(v["id"], cidr="10.0.1.0/25")[1]["code"], "InvalidParameter")  # overlaps

    def test_subnet_default_public_ip_flag_is_false_as_measured(self):
        self.w.settled()
        _, v, _ = self.w.vcn()
        _, s, _ = self.w.subnet(v["id"])
        self.assertIs(s["prohibitPublicIpOnVnic"], False)

    def test_instance_read_does_not_return_its_subnet(self):
        self.w.settled()
        _, v, _ = self.w.vcn()
        _, s, _ = self.w.subnet(v["id"])
        _, i, _ = self.w.instance(s["id"])
        got = self.w.op.call("GET", "/instances/" + i["id"])[1]
        self.assertNotIn("subnetId", got)
        self.assertNotIn("createVnicDetails", got)
        att = self.w.op.call("GET", "/vnicAttachments", query={"compartmentId": COMP, "instanceId": i["id"]})[1]
        self.assertEqual([a["subnetId"] for a in att], [s["id"]])  # the relation is a fact of the VNIC attachment
        self.assertEqual(att[0]["lifecycleState"], "ATTACHED")

    def test_instance_launch_rules(self):
        self.w.settled()
        _, v, _ = self.w.vcn()
        _, s, _ = self.w.subnet(v["id"])
        self.assertEqual(self.w.instance(s["id"], shape="Nope")[1]["code"], "InvalidParameter")
        self.assertEqual(self.w.instance("ocid1.subnet.oc1.eu-frankfurt-1.missing")[0], 404)
        self.assertEqual(self.w.instance(s["id"], sourceDetails={"sourceType": "image"})[1]["code"], "InvalidParameter")

    # ---- dependency protection ---------------------------------------------------------------------------------------------
    def test_vcn_with_a_subnet_cannot_be_deleted_and_nothing_changes(self):
        self.w.settled()
        _, v, _ = self.w.vcn()
        _, s, _ = self.w.subnet(v["id"])
        before = self.w.mock.provider.export()["objects"]
        st, b, _ = self.w.op.call("DELETE", "/vcns/" + v["id"])
        self.assertEqual((st, b["code"]), (409, "Conflict"))
        self.assertEqual(self.w.mock.provider.export()["objects"], before)
        rec = self.audit()[-1]
        self.assertTrue(rec["write_attempt"])
        self.assertFalse(rec["write_applied"])

    def test_subnet_with_an_instance_is_blocked_until_the_instance_is_terminated(self):
        self.w.settled()
        _, v, _ = self.w.vcn()
        _, s, _ = self.w.subnet(v["id"])
        _, i, _ = self.w.instance(s["id"])
        self.assertEqual(self.w.op.call("DELETE", "/subnets/" + s["id"])[0], 409)
        self.w.mock.control("POST", "/ctl/settle", {"type": "instance", "reads": 1})
        self.assertEqual(self.w.op.call("DELETE", "/instances/" + i["id"])[0], 204)
        self.assertEqual(self.w.op.call("DELETE", "/subnets/" + s["id"])[0], 409)  # the instance is only TERMINATING
        self.w.mock.control("POST", "/ctl/advance", {})
        self.assertEqual(self.w.op.call("DELETE", "/subnets/" + s["id"])[0], 204)

    def test_terminated_instance_stays_listed_as_measured_and_releases_its_children(self):
        self.w.settled()
        _, v, _ = self.w.vcn()
        _, s, _ = self.w.subnet(v["id"])
        _, i, _ = self.w.instance(s["id"])
        self.w.op.call("DELETE", "/instances/" + i["id"])
        lst = self.w.op.call("GET", "/instances", query={"compartmentId": COMP})[1]
        self.assertEqual([(x["id"], x["lifecycleState"]) for x in lst], [(i["id"], "TERMINATED")])
        self.assertEqual(self.w.op.call("GET", "/vnicAttachments", query={"compartmentId": COMP, "instanceId": i["id"]})[1], [])
        self.assertEqual(self.w.op.call("GET", "/privateIps", query={"subnetId": s["id"]})[1], [])
        self.assertEqual(self.w.op.call("GET", "/bootVolumeAttachments", query={"compartmentId": COMP, "availabilityDomain": AD, "instanceId": i["id"]})[1], [])

    def test_preserve_boot_volume_keeps_the_volume(self):
        self.w.settled()
        _, v, _ = self.w.vcn()
        _, s, _ = self.w.subnet(v["id"])
        _, i, _ = self.w.instance(s["id"])
        bv = self.w.mock.provider.objs["bootVolume"]
        self.assertEqual(len(bv), 1)
        self.w.op.call("DELETE", "/instances/" + i["id"], query={"preserveBootVolume": "true"})
        self.assertEqual(len(self.w.mock.provider.objs["bootVolume"]), 1)

    # ---- ETag --------------------------------------------------------------------------------------------------------------
    def test_stale_etag_is_412_and_correct_etag_updates(self):
        self.w.settled()
        _, v, h = self.w.vcn()
        etag = h["etag"]
        self.assertEqual(self.w.op.call("PUT", "/vcns/" + v["id"], {"displayName": "a"}, headers={"if-match": etag})[0], 200)
        st, b, _ = self.w.op.call("PUT", "/vcns/" + v["id"], {"displayName": "b"}, headers={"if-match": etag})
        self.assertEqual((st, b["code"]), (412, "NoEtagMatch"))
        self.assertEqual(self.w.op.call("GET", "/vcns/" + v["id"])[1]["displayName"], "a")

    def test_immutable_field_cannot_be_updated(self):
        self.w.settled()
        _, v, _ = self.w.vcn()
        st, b, _ = self.w.op.call("PUT", "/vcns/" + v["id"], {"cidrBlocks": ["10.9.0.0/16"]})
        self.assertEqual((st, b["code"]), (400, "InvalidParameter"))

    # ---- listing -----------------------------------------------------------------------------------------------------------
    def test_paging_follows_the_next_page_header(self):
        self.w.settled()
        for n in range(5):
            self.w.vcn(displayName="v%d" % n)
        seen, page = [], None
        for _ in range(10):
            q = {"compartmentId": COMP, "limit": "2"}
            if page:
                q["page"] = page
            st, body, h = self.w.op.call("GET", "/vcns", query=q)
            seen += [x["displayName"] for x in body]
            page = h.get("opc-next-page")
            if not page:
                break
        self.assertEqual(seen, ["v4", "v3", "v2", "v1", "v0"])  # documented default order: newest first

    def test_required_query_filters_are_enforced(self):
        self.assertEqual(self.w.op.call("GET", "/bootVolumeAttachments", query={"compartmentId": COMP})[1]["code"], "MissingParameter")
        self.assertEqual(self.w.op.call("GET", "/vnicAttachments")[1]["code"], "MissingParameter")

    # ---- operator and relay share the provider API, and the audit tells them apart ------------------------------------------
    def test_audit_separates_identity_attempt_and_applied_change(self):
        self.w.settled()
        _, v, _ = self.w.vcn(who=self.w.op)
        with open(self.w.keys["relay"][1]) as f:
            pem = f.read()
        self.w.mock.control("POST", "/ctl/principals", {"name": "relay", "key_id": "ten/relay/fp", "public_key_pem": pem, "deny": ["write"]})
        st, _, _ = self.w.relay.call("PUT", "/vcns/" + v["id"], {"displayName": "x"})
        self.assertEqual(st, 404)  # denied writes answer like an unauthorized/not found read
        summ = self.w.mock.audit.summary()
        self.assertEqual(summ["operator"]["write_applied"], 1)
        self.assertEqual(summ["relay"]["write_attempts"], 1)
        self.assertEqual(summ["relay"]["write_applied"], 0)
        self.assertEqual(summ["relay"]["write_rejected"], 1)
        self.assertEqual(self.w.mock.provider.objs["vcn"][v["id"]]["displayName"], "v")

    def test_audit_chain_is_verifiable_and_detects_a_removed_line(self):
        from ociprov.audit import verify_chain
        self.w.vcn()
        self.w.vcn()
        lines = self.w.mock.audit.lines()
        self.assertEqual(verify_chain(lines), (True, None))
        self.assertEqual(verify_chain(lines[:1] + lines[2:])[0], False)

    def test_audit_records_digests_and_logical_time(self):
        self.w.vcn()
        rec = self.audit()[-1]
        self.assertTrue(rec["request_digest"].startswith("sha256:"))
        self.assertTrue(rec["response_digest"].startswith("sha256:"))
        self.assertEqual((rec["operation"], rec["resource_type"], rec["status"]), ("core.CreateVcn", "vcn", 200))
        self.assertEqual(rec["state_change"]["kind"], "create")
        self.assertTrue(rec["ts_logical"].startswith("2027-01-01T00:00:"))


if __name__ == "__main__":
    unittest.main()
