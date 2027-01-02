# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""The mock as a real process: TLS on the OCI port, a token-protected control port, the wire behaviour of the connection faults."""
import http.client
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import unittest

from support import HERE, CATALOG, COMP
import ocisign

RUN = os.path.join(HERE, "..", "mock", "run.py")
HOST = "iaas.eu-frankfurt-1.oraclecloud.com"


class HttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = cls.tmp.name
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", d + "/srv.key", "-out", d + "/srv.crt", "-days", "1", "-subj", "/CN=" + HOST,
                        "-addext", "subjectAltName=DNS:" + HOST + ",IP:127.0.0.1"], check=True, capture_output=True)
        cls.token = "t" * 32
        with open(d + "/token", "w") as f:
            f.write(cls.token)
        cls.proc = subprocess.Popen([sys.executable, "-I", RUN, "--catalog", CATALOG, "--state-dir", d + "/state", "--ctl-token-file", d + "/token",
                                     "--tls-cert", d + "/srv.crt", "--tls-key", d + "/srv.key", "--seed", "h1"], stdout=subprocess.PIPE, text=True)
        ready = json.loads(cls.proc.stdout.readline())
        cls.api_port, cls.ctl_port = ready["api_port"], ready["ctl_port"]
        cls.ctx = ssl.create_default_context(cafile=d + "/srv.crt")
        cls.op = ocisign.make_key(d, "operator")
        with open(cls.op[1]) as f:
            pem = f.read()
        cls.ctl("POST", "/ctl/principals", {"name": "operator", "key_id": "t/o/f", "public_key_pem": pem})

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=10)
        cls.proc.stdout.close()
        cls.tmp.cleanup()

    @classmethod
    def ctl(cls, method, path, body=None, token=None):
        c = http.client.HTTPConnection("127.0.0.1", cls.ctl_port, timeout=10)
        c.request(method, path, json.dumps(body) if body is not None else None, {"x-ctl-token": cls.token if token is None else token, "content-type": "application/json"})
        r = c.getresponse()
        out = json.loads(r.read() or b"null")
        c.close()
        return r.status, out

    def call(self, method, path, body=None, timeout=10):
        target = "/20160918" + path
        raw = b"" if body is None else json.dumps(body).encode()
        h = ocisign.sign(self.op[0], "t/o/f", method, target, HOST, raw)
        c = http.client.HTTPSConnection("127.0.0.1", self.api_port, timeout=timeout, context=self._ctx())
        c.request(method, target, raw or None, h)
        return c

    def _ctx(self):
        ctx = ssl.create_default_context(cafile=self.tmp.name + "/srv.crt")
        ctx.check_hostname = False  # the connection goes to 127.0.0.1; the certificate names the provider host
        return ctx

    def test_signed_call_over_tls_and_control_is_not_on_the_api_port(self):
        c = self.call("GET", "/vcns?compartmentId=" + COMP)
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        self.assertTrue(r.getheader("opc-request-id"))
        c.close()
        c = http.client.HTTPSConnection("127.0.0.1", self.api_port, timeout=10, context=self._ctx())
        c.request("GET", "/ctl/export", headers={"x-ctl-token": self.token})
        self.assertEqual(c.getresponse().status, 401)  # the API port does not serve the control interface
        c.close()

    def test_control_needs_the_token(self):
        self.assertEqual(self.ctl("GET", "/ctl/health", token="wrong")[0], 403)
        self.assertEqual(self.ctl("GET", "/ctl/health")[0], 200)

    def test_plain_http_to_the_tls_port_is_not_served(self):
        c = http.client.HTTPConnection("127.0.0.1", self.api_port, timeout=5)
        with self.assertRaises((http.client.HTTPException, ConnectionError, OSError)):
            c.request("GET", "/20160918/vcns")
            c.getresponse().read()

    def test_dropped_connection_and_truncated_body_and_timeout(self):
        self.ctl("POST", "/ctl/faults", {"rules": [
            {"id": "d", "match": {"operation": "core.ListVcns"}, "action": {"type": "drop"}},
            {"id": "t", "phase": "after", "match": {"operation": "core.ListSubnets"}, "action": {"type": "truncate"}},
            {"id": "s", "match": {"operation": "core.ListInstances"}, "action": {"type": "delay", "delay_ms": 1500}}]})
        with self.assertRaises((http.client.RemoteDisconnected, ConnectionError)):
            c = self.call("GET", "/vcns?compartmentId=" + COMP)
            c.getresponse()
        c = self.call("GET", "/subnets?compartmentId=" + COMP)
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        with self.assertRaises(http.client.IncompleteRead):
            r.read()
        with self.assertRaises((socket.timeout, TimeoutError)):
            c = self.call("GET", "/instances?compartmentId=" + COMP, timeout=0.5)
            c.getresponse()
        export = self.ctl("GET", "/ctl/export")[1]
        self.assertEqual(export["audit_summary"]["operator"]["fault_injected"], 3)
        self.ctl("POST", "/ctl/reset", {"seed": "h1"})


if __name__ == "__main__":
    unittest.main()
