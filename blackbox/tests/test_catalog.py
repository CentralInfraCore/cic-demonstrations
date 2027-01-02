# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""The catalog itself: well formed, every resource keeps the semantic model and the API contract apart, every rule names its basis."""
import json
import os
import unittest

from support import CATALOG, World, COMP
from ociprov.catalog import Catalog, CatalogError


class CatalogTest(unittest.TestCase):
    def setUp(self):
        with open(CATALOG) as f:
            self.data = json.load(f)

    def test_loads_and_has_the_v0_resources_and_the_observation_reads(self):
        c = Catalog.load(CATALOG)
        self.assertEqual(set(c.resources), {"vcn", "subnet", "instance", "vnicAttachment", "privateIp", "bootVolume", "bootVolumeAttachment", "volumeAttachment"})

    def test_semantic_model_comes_from_the_general_schema_not_from_the_sdk(self):
        for n in ("vcn", "subnet", "instance"):
            sem = self.data["resources"][n]["semantic"]
            self.assertTrue(sem["oci_realization"]["file"].startswith("providers/oracle-cloud/"))
            self.assertTrue(sem["correspondence"]["file"].endswith(".correspondence.yaml"))
            self.assertFalse(sem["correspondence"]["signed_release"])  # a documentation convention, not a signed release
        for n in ("vcn", "subnet"):
            self.assertTrue(self.data["resources"][n]["semantic"]["general_schema"]["file"].startswith("general/"))

    def test_the_general_compute_schema_gap_is_declared_not_hidden(self):
        g = self.data["resources"]["instance"]["semantic"]["general_schema"]
        self.assertIsNone(g["file"])
        self.assertIn("no 2027 release", g["note"])

    def test_every_behaviour_rule_names_its_basis(self):
        for n, r in self.data["resources"].items():
            if r.get("read_only"):
                continue
            for k, v in r["lifecycle"]["basis"].items():
                self.assertTrue(v.split(" ")[0] in ("measured", "documented", "assumption"), (n, k, v))
            for dc in r.get("delete_conditions", []):
                self.assertIn(dc["basis"], ("measured", "documented", "assumption"))

    def test_assumptions_are_listed(self):
        ids = {a["id"] for a in self.data["assumptions"]}
        self.assertTrue({"create-status-200", "settle-reads", "conflict-codes", "capacity-error", "pagination", "image-existence"} <= ids)

    def test_a_write_on_a_read_only_resource_is_refused_by_the_catalog_and_by_the_server(self):
        bad = json.loads(json.dumps(self.data))
        bad["resources"]["privateIp"]["api"]["create"] = {"operation": "x", "method": "POST", "path": "/privateIps", "success": 200}
        with self.assertRaises(CatalogError):
            Catalog(bad)
        w = World()
        try:
            self.assertEqual(w.op.call("POST", "/privateIps", {"compartmentId": COMP})[0], 404)
        finally:
            w.close()

    def test_a_path_that_disagrees_with_the_collection_is_refused(self):
        bad = json.loads(json.dumps(self.data))
        bad["resources"]["vcn"]["api"]["create"]["path"] = "/vcnz"
        with self.assertRaises(CatalogError):
            Catalog(bad)

    def test_overlapping_create_only_and_mutable_is_refused(self):
        bad = json.loads(json.dumps(self.data))
        bad["resources"]["vcn"]["fields"]["mutable"].append("dnsLabel")
        with self.assertRaises(CatalogError):
            Catalog(bad)

    def test_mock_limits_are_enforced_and_named(self):
        w = World()
        try:
            _, v, _ = w.vcn()
            st, b, _ = w.subnet(v["id"], ipv4CidrBlocks=["10.0.5.0/24"])
            self.assertEqual((st, b["code"]), (400, "InvalidParameter"))
            self.assertIn("simulation limit", b["message"])
            st, b, _ = w.op.call("POST", "/instances", {"compartmentId": COMP, "availabilityDomain": "AD-1", "createVnicDetails": {"subnetId": "x"}})
            self.assertEqual(st, 400)
        finally:
            w.close()


if __name__ == "__main__":
    unittest.main()
