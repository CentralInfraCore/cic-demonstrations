# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Authentication: the signature, not the keyId, identifies the caller. Each case has a positive and a negative control."""
import json
import unittest

from support import World, COMP
import ocisign


class AuthTest(unittest.TestCase):
    def setUp(self):
        self.w = World()

    def tearDown(self):
        self.w.close()

    def last(self):
        return json.loads(self.w.mock.audit.lines()[-1])

    def test_operator_and_relay_are_told_apart(self):
        s1, _, _ = self.w.op.call("GET", "/vcns", query={"compartmentId": COMP})
        self.assertEqual(s1, 200)
        self.assertEqual(self.last()["principal"], "operator")
        s2, _, _ = self.w.relay.call("GET", "/vcns", query={"compartmentId": COMP})
        self.assertEqual(s2, 200)
        self.assertEqual(self.last()["principal"], "relay")

    def test_unknown_key_is_refused(self):
        stranger = ocisign.InProcess(self.w.mock, self.w.keys["stranger"][0], "ten/stranger/fp")
        s, b, _ = stranger.call("GET", "/vcns", query={"compartmentId": COMP})
        self.assertEqual((s, b["code"]), (401, "NotAuthenticated"))
        self.assertEqual(self.last()["auth"], "unknown_key")
        self.assertIsNone(self.last()["principal"])

    def test_claiming_another_identity_with_the_wrong_key_is_refused(self):
        # the stranger's key, the operator's keyId: the keyId alone proves nothing
        forged = ocisign.InProcess(self.w.mock, self.w.keys["stranger"][0], "ten/operator/fp")
        s, b, _ = forged.call("GET", "/vcns", query={"compartmentId": COMP})
        self.assertEqual(s, 401)
        self.assertEqual(self.last()["auth"], "bad_signature")
        self.assertIsNone(self.last()["principal"])

    def test_modified_request_is_refused(self):
        def tamper(target, raw):
            return target.replace("vcns", "subnets"), raw
        s, _, _ = self.w.op.call("GET", "/vcns", query={"compartmentId": COMP}, tamper=tamper)
        self.assertEqual(s, 401)
        self.assertEqual(self.last()["auth"], "bad_signature")

    def test_modified_body_is_refused_and_nothing_is_created(self):
        def tamper(target, raw):
            return target, raw.replace(b'"v"', b'"x"')
        s, _, _ = self.w.op.call("POST", "/vcns", {"compartmentId": COMP, "cidrBlocks": ["10.0.0.0/16"], "displayName": "v"}, tamper=tamper)
        self.assertEqual(s, 401)
        self.assertEqual(self.last()["auth"], "body_digest_mismatch")
        self.assertEqual(self.w.mock.provider.objs["vcn"], {})
        self.assertFalse(self.last()["write_applied"])
        self.assertTrue(self.last()["write_attempt"])

    def test_stale_date_is_refused(self):
        old = ocisign.http_date(0)
        s, _, _ = self.w.op.call("GET", "/vcns", query={"compartmentId": COMP}, date=old)
        self.assertEqual(s, 401)
        self.assertEqual(self.last()["auth"], "stale_date")

    def test_unsigned_required_header_is_refused(self):
        s, _, _ = self.w.op.call("GET", "/vcns", query={"compartmentId": COMP}, omit=("date",))
        self.assertEqual(s, 401)
        self.assertEqual(self.last()["auth"], "unsigned_header:date")

    def test_no_signature_is_refused(self):
        r = self.w.mock.api("GET", "/20160918/vcns?compartmentId=x", {"host": "h"}, b"")
        self.assertEqual(r.status, 401)
        self.assertEqual(self.last()["auth"], "no_signature")

    def test_wrong_host_is_refused_when_configured(self):
        self.w.mock.expected_host = "iaas.eu-frankfurt-1.oraclecloud.com"
        s, _, _ = self.w.op.call("GET", "/vcns", query={"compartmentId": COMP})
        self.assertEqual(s, 200)
        other = ocisign.InProcess(self.w.mock, self.w.keys["operator"][0], "ten/operator/fp", host="evil.example")
        s, _, _ = other.call("GET", "/vcns", query={"compartmentId": COMP})
        self.assertEqual(s, 401)
        self.assertEqual(self.last()["auth"], "host_mismatch")


if __name__ == "__main__":
    unittest.main()
