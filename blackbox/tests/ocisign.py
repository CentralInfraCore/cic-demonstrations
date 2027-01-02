# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Test-side OCI request signing (draft-cavage, rsa-sha256), written from the documented signing rules with the openssl command line.

It is the tests' own implementation: it shares no code with the Relay's host signer, so an agreement between the two is a check, not a
tautology. Keys are throw-away keys made for the run.
"""
import base64
import hashlib
import os
import subprocess
import tempfile
import time
import urllib.parse
import json


def make_key(directory, name):
    priv = os.path.join(directory, name + ".key")
    pub = os.path.join(directory, name + ".pub")
    subprocess.run(["openssl", "genrsa", "-out", priv, "2048"], check=True, capture_output=True)
    os.chmod(priv, 0o600)
    subprocess.run(["openssl", "pkey", "-in", priv, "-pubout", "-out", pub], check=True, capture_output=True)
    return priv, pub


def http_date(t=None):
    return time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(time.time() if t is None else t))


def sign(priv, key_id, method, target, host, body=b"", date=None, omit=(), content_type="application/json"):
    h = {"host": host, "date": date or http_date()}
    names = ["(request-target)", "host", "date"]
    if method in ("POST", "PUT", "PATCH"):
        h["x-content-sha256"] = base64.b64encode(hashlib.sha256(body).digest()).decode()
        h["content-type"] = content_type
        h["content-length"] = str(len(body))
        names += ["x-content-sha256", "content-type", "content-length"]
    names = [n for n in names if n not in omit]
    lines = []
    for n in names:
        lines.append("(request-target): %s %s" % (method.lower(), target) if n == "(request-target)" else "%s: %s" % (n, h[n]))
    r = subprocess.run(["openssl", "dgst", "-sha256", "-sign", priv], input="\n".join(lines).encode(), capture_output=True, check=True)
    sig = base64.b64encode(r.stdout).decode()
    h["authorization"] = 'Signature version="1",keyId="%s",algorithm="rsa-sha256",headers="%s",signature="%s"' % (key_id, " ".join(names), sig)
    return h


class InProcess:
    """Calls Mock.api directly, as a signed client of the given identity."""

    def __init__(self, mock, priv, key_id, host="iaas.eu-frankfurt-1.oraclecloud.com", api_version="20160918"):
        self.mock, self.priv, self.key_id, self.host, self.v = mock, priv, key_id, host, api_version

    def call(self, method, path, body=None, query=None, headers=None, tamper=None, date=None, omit=()):
        target = "/%s%s" % (self.v, path)
        if query:
            target += "?" + urllib.parse.urlencode(query)
        raw = b"" if body is None else json.dumps(body).encode()
        h = sign(self.priv, self.key_id, method, target, self.host, raw, date=date, omit=omit)
        h.update({k.lower(): v for k, v in (headers or {}).items()})
        if tamper:
            target, raw = tamper(target, raw)
        r = self.mock.api(method, target, h, raw)
        body_out = json.loads(r.body) if r.body else None
        return r.status, body_out, r.headers
