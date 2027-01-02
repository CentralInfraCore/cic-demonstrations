# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Verification of OCI request signatures (draft-cavage HTTP signatures, rsa-sha256) with the OpenSSL command line.

The keyId in the Authorization header is only a claim. The caller is identified when the signature over the signing string verifies
against the public key registered for that keyId. Nothing here is a PKI: keys are throw-away test keys registered through the
control interface.
"""
import base64
import calendar
import hashlib
import os
import re
import subprocess
import tempfile
import threading
import time

PARAM_RE = re.compile(r'(\w+)="([^"]*)"')
DATE_FMT = "%a, %d %b %Y %H:%M:%S GMT"
BODY_METHODS = ("POST", "PUT", "PATCH")
ALWAYS_SIGNED = ("(request-target)", "host", "date")
BODY_SIGNED = ("x-content-sha256", "content-type", "content-length")


class AuthResult:
    __slots__ = ("ok", "principal", "key_id", "reason")

    def __init__(self, ok, principal, key_id, reason):
        self.ok, self.principal, self.key_id, self.reason = ok, principal, key_id, reason


class Principals:
    def __init__(self, keydir):
        self.keydir = keydir
        self.by_key = {}
        self.lock = threading.Lock()

    def register(self, name, key_id, public_pem, deny=None):
        if not re.match(r"^[A-Za-z0-9_.-]{1,64}$", name):
            raise ValueError("principal name")
        r = subprocess.run(["openssl", "pkey", "-pubin", "-noout"], input=public_pem.encode(), capture_output=True)
        if r.returncode != 0:
            raise ValueError("not a public key")
        path = os.path.join(self.keydir, hashlib.sha256(key_id.encode()).hexdigest()[:24] + ".pem")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(public_pem)
        with self.lock:
            self.by_key[key_id] = {"name": name, "path": path, "deny": list(deny or [])}

    def get(self, key_id):
        with self.lock:
            return self.by_key.get(key_id)

    def names(self):
        with self.lock:
            return sorted(v["name"] for v in self.by_key.values())


def _openssl_verify(pub_path, data, sig):
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(sig)
        sp = f.name
    try:
        r = subprocess.run(["openssl", "dgst", "-sha256", "-verify", pub_path, "-signature", sp], input=data, capture_output=True)
        return r.returncode == 0
    finally:
        os.unlink(sp)


def verify(principals, method, target, headers, body, wall_now=None, skew=300, expected_host=None):
    """headers: dict with lower-case names. target: path plus query exactly as sent. Returns AuthResult."""
    auth = headers.get("authorization", "")
    if not auth.startswith("Signature "):
        return AuthResult(False, None, None, "no_signature")
    params = dict(PARAM_RE.findall(auth[len("Signature "):]))
    key_id = params.get("keyId")
    if params.get("version", "1") != "1" or params.get("algorithm") != "rsa-sha256" or not key_id or not params.get("signature") or not params.get("headers"):
        return AuthResult(False, None, key_id, "malformed")
    names = params["headers"].split()
    need = list(ALWAYS_SIGNED) + (list(BODY_SIGNED) if method in BODY_METHODS else [])
    for n in need:
        if n not in names:
            return AuthResult(False, None, key_id, "unsigned_header:" + n)
    lines = []
    for n in names:
        if n == "(request-target)":
            lines.append("(request-target): %s %s" % (method.lower(), target))
        elif n in headers:
            lines.append("%s: %s" % (n, headers[n]))
        else:
            return AuthResult(False, None, key_id, "missing_header:" + n)
    p = principals.get(key_id)
    if p is None:
        return AuthResult(False, None, key_id, "unknown_key")
    try:
        sig = base64.b64decode(params["signature"], validate=True)
    except ValueError:
        return AuthResult(False, None, key_id, "malformed")
    if not _openssl_verify(p["path"], "\n".join(lines).encode(), sig):
        return AuthResult(False, None, key_id, "bad_signature")
    # the signature holds; the signed values must also be true of this request
    if method in BODY_METHODS:
        if headers.get("x-content-sha256") != base64.b64encode(hashlib.sha256(body).digest()).decode():
            return AuthResult(False, None, key_id, "body_digest_mismatch")
        if headers.get("content-length") != str(len(body)):
            return AuthResult(False, None, key_id, "content_length_mismatch")
    if expected_host and headers.get("host") != expected_host:
        return AuthResult(False, None, key_id, "host_mismatch")
    try:
        sent = calendar.timegm(time.strptime(headers["date"], DATE_FMT))
    except (KeyError, ValueError):
        return AuthResult(False, None, key_id, "bad_date")
    now = time.time() if wall_now is None else wall_now
    if abs(now - sent) > skew:
        return AuthResult(False, None, key_id, "stale_date")
    return AuthResult(True, p["name"], key_id, "ok")
