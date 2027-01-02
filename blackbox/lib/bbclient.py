# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""The test controller's side of the black-box environment: the operator (an OCI client with its own key), the control interface, the
driver that asks the Relay to take the scenario's steps, and the registration of the identities.

Nothing here judges a CIC result. It moves requests and records what came back.
"""
import http.client
import json
import os
import re
import ssl
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ocisign  # noqa: E402

BB = os.path.abspath(os.path.join(HERE, ".."))
HARNESS = os.path.abspath(os.path.join(BB, "..", "harness"))


def read_env_file(path):
    out = {}
    for line in open(path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out


class Env:
    def __init__(self, work, release="bb1"):
        self.work = os.path.abspath(work)
        self.release = release
        self.pins = read_env_file(os.path.join(self.work, "PINS.bb.env"))
        self.xdg = os.path.join(self.work, "xdg")
        self.rt = os.path.join(self.xdg, "cic-demo")
        self.rel = os.path.join(self.rt, "rel", release)
        self.provider_ip = self.pins["PROVIDER_IP"]
        self.host = self.pins["PROVIDER_HOST"]
        self.ctl_ip, self.ctl_port = self.pins["CTL_IP"], int(self.pins["CTL_PORT"])
        self.ctl_token = open(os.path.join(self.rt, "bb-ctl-token")).read().strip()
        self.ca = os.path.join(self.rel, "stub", "ca.pem")
        self.state_dir = os.path.join(self.rt, "bb-state")
        self.operator_key = os.path.join(self.rt, "bb-operator.key")

    def proc_env(self, **extra):
        e = dict(os.environ)
        e.update({"PINS_FILE": os.path.join(self.work, "PINS.bb.env"), "XDG_RUNTIME_DIR": self.xdg, "CIC_V0_CACHE": os.path.join(self.work, "cache")})
        e.update(extra)
        return e


class Ctl:
    def __init__(self, env):
        self.env = env

    def call(self, method, path, body=None):
        c = http.client.HTTPConnection(self.env.ctl_ip, self.env.ctl_port, timeout=30)
        c.request(method, path, json.dumps(body) if body is not None else None, {"x-ctl-token": self.env.ctl_token, "content-type": "application/json"})
        r = c.getresponse()
        raw = r.read()
        c.close()
        return r.status, json.loads(raw or b"null")


class Operator:
    """An OCI client of the provider API with the operator's own key (the same API the Relay uses)."""

    def __init__(self, env, key_id="bb/operator/fp", key=None):
        self.env, self.key_id, self.key = env, key_id, key or env.operator_key
        self.ctx = ssl.create_default_context(cafile=env.ca)
        self.ctx.check_hostname = False  # connect to the address; the endpoint certificate names the provider host (checked below)

    def call(self, method, path, body=None, query=None, headers=None, api_version="20160918"):
        import urllib.parse
        target = "/%s%s" % (api_version, path) + ("?" + urllib.parse.urlencode(query) if query else "")
        raw = b"" if body is None else json.dumps(body).encode()
        h = ocisign.sign(self.key, self.key_id, method, target, self.env.host, raw)
        h.update(headers or {})
        c = http.client.HTTPSConnection(self.env.provider_ip, 443, timeout=30, context=self.ctx)
        c.connect()
        c.request(method, target, raw or None, h)
        r = c.getresponse()
        data = r.read()
        hdr = {k.lower(): v for k, v in r.getheaders()}
        c.close()
        return r.status, (json.loads(data) if data else None), hdr, data


def vault_public_key(env, key_name="oci-controlled-write"):
    tok = open(os.path.join(env.rt, "vault-root-token")).read()
    r = subprocess.run(["docker", "exec", "-i", "-e", "VAULT_ADDR=https://127.0.0.1:8200", "-e", "VAULT_CACERT=/certs/vault-ca.pem", "cic-demo-vault", "sh", "-c",
                        'VAULT_TOKEN=$(head -n1) vault read -format=json transit/keys/%s' % key_name], input=tok, capture_output=True, text=True, check=True)
    keys = json.loads(r.stdout)["data"]["keys"]
    return keys[sorted(keys, key=int)[-1]]["public_key"]


def register_principals(env):
    """Register the operator (a key made here) and the Relay (the public half of its Vault transit key) as the provider's identities."""
    ctl = Ctl(env)
    if not os.path.exists(env.operator_key):
        subprocess.run(["openssl", "genrsa", "-out", env.operator_key, "2048"], check=True, capture_output=True)
        os.chmod(env.operator_key, 0o600)
    pub = subprocess.run(["openssl", "pkey", "-in", env.operator_key, "-pubout"], check=True, capture_output=True, text=True).stdout
    assert ctl.call("POST", "/ctl/principals", {"name": "operator", "key_id": "bb/operator/fp", "public_key_pem": pub})[0] == 200
    relay_env = read_env_file(os.path.join(env.rel, "relay.env"))
    assert ctl.call("POST", "/ctl/principals", {"name": "relay", "key_id": relay_env["CIC_OCI_SIGN_KEY_ID"], "public_key_pem": vault_public_key(env)})[0] == 200
    return relay_env["CIC_OCI_SIGN_KEY_ID"]


RESULT_RE = re.compile(r"^RESULT (.*)$", re.M)


def drive(env, step, resource=None, request_file=None, extra=None, suffix="relay", timeout=900):
    """Ask the running Relay to take one scenario step (the Relay's own test driver, unchanged). Returns the RESULT object (or None)."""
    e = {"CIC_DEMO_RESOURCE": resource or ""}
    e.update(extra or {})
    cmd = [os.path.join(HARNESS, "env", "drive.sh"), env.release, suffix, step] + ([request_file] if request_file else [])
    r = subprocess.run(cmd, env=env.proc_env(**e), capture_output=True, text=True, timeout=timeout)
    m = RESULT_RE.search(r.stdout)
    return (json.loads(m.group(1)) if m else None), r.stdout + r.stderr
