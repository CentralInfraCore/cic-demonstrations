# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""The provider mock as one object: catalog, state, principals, audit and faults, behind two entry points.

api(...)      the OCI-compatible surface; every request is authenticated by its signature and recorded in the audit log
control(...)  the test controller's surface (reset, principals, faults, time, export); served on a separate listener
"""
import hashlib
import json
import os
import threading
import urllib.parse

from . import auth as authmod
from .audit import Audit, WRITE_METHODS
from .catalog import Catalog
from .faults import Rules
from .provider import Provider, canon

MOCK_VERSION = "0.1.0"
MODIFIERS = ("drop_fields", "page_size")  # rules that change how a request is served instead of replacing the answer


class Reply:
    __slots__ = ("status", "headers", "body", "action")

    def __init__(self, status, headers, body, action=None):
        self.status, self.headers, self.body, self.action = status, headers, body, action


def _without_source_size(payload):
    """What an instance read shows of sourceDetails: the catalog says the boot volume size is derivable only from the boot volume reads, so
    the size stays in the provider's own state and is shown only when the test control says a real read repeats it."""
    if isinstance(payload, list):
        return [_without_source_size(x) for x in payload]
    if isinstance(payload, dict) and isinstance(payload.get("sourceDetails"), dict) and "bootVolumeSizeInGBs" in payload["sourceDetails"]:
        sd = {k: v for k, v in payload["sourceDetails"].items() if k != "bootVolumeSizeInGBs"}
        return dict(payload, sourceDetails=sd)
    return payload


def _number_form(payload, style):
    """The wire form of the shape configuration's whole numbers: 2.0 (float) or 2 (integer). Chosen when the answer is written, so that one run can
    read the same object in both forms."""
    if isinstance(payload, list):
        return [_number_form(x, style) for x in payload]
    if isinstance(payload, dict) and isinstance(payload.get("shapeConfig"), dict):
        sc = {k: (int(v) if style == "integer" and isinstance(v, (int, float)) and float(v).is_integer() else (float(v) if style == "float" and isinstance(v, (int, float)) else v)) for k, v in payload["shapeConfig"].items()}
        return dict(payload, shapeConfig=sc)
    return payload


def _error_of(status, payload):
    """The provider's own error code and message of a refused call, so that the audit says why (not the whole body)."""
    if status < 400 or not isinstance(payload, dict):
        return None
    return {"code": payload.get("code"), "message": str(payload.get("message", ""))[:200]}


def _digest(b):
    return None if not b else "sha256:" + hashlib.sha256(b).hexdigest()


class Mock:
    def __init__(self, catalog_path, state_dir, seed="0", expected_host=None, skew=300):
        os.makedirs(state_dir, mode=0o700, exist_ok=True)
        keydir = os.path.join(state_dir, "keys")
        os.makedirs(keydir, mode=0o700, exist_ok=True)
        self.catalog = Catalog.load(catalog_path)
        self.provider = Provider(self.catalog, seed=seed)
        self.principals = authmod.Principals(keydir)
        self.audit = Audit(os.path.join(state_dir, "audit.jsonl"))
        self.faults = Rules()
        self.lock = threading.Lock()
        self.expected_host = expected_host
        self.skew = skew
        self.initial = None  # export taken at the first reset or first request (the initial state of the run)

    # ---- the OCI surface ---------------------------------------------------------------------------------------------------
    def api(self, method, target, headers, body, wall_now=None):
        with self.lock:
            return self._api(method, target, headers, body, wall_now)

    def _err(self, status, code, message):
        return status, {"code": code, "message": message}

    def _api(self, method, target, headers, body, wall_now):
        u = urllib.parse.urlparse(target)
        query = dict(urllib.parse.parse_qsl(u.query, keep_blank_values=True))
        route = self.catalog.route(method, u.path)
        op = route[2]["operation"] if route else None
        rtype = route[0] if route else None
        if self.initial is None:
            self.initial = self.provider.export()
        a = authmod.verify(self.principals, method, target, headers, body, wall_now=wall_now, skew=self.skew, expected_host=self.expected_host)
        fault_ids, change, status, payload, hdr, action = [], None, None, None, {}, None
        if not a.ok:
            status, payload = self._err(401, "NotAuthenticated", "The required information to complete authentication was not provided or was incorrect.")
        elif self._denied(self.principals.get(a.key_id)["deny"], method, op):
            status, payload = self._err(404, "NotAuthorizedOrNotFound", "Authorization failed or requested resource not found.")
        ctx = {"principal": a.principal, "operation": op, "method": method, "resource_type": rtype, "path": target}
        modifiers = []
        if status is None:
            for r in self.faults.pick_all(ctx, "before"):
                fault_ids.append(r["id"])
                if r["action"]["type"] in MODIFIERS:
                    modifiers.append(r["action"])
                else:
                    status, payload, hdr, action = self._fault_reply(r)
        if status is None:
            try:
                obj = json.loads(body) if body else None
            except ValueError:
                obj = None
                status, payload = self._err(400, "InvalidParameter", "The request body is not valid JSON.")
            if status is None:
                saved = self.provider.page_size
                for m in modifiers:
                    if m["type"] == "page_size":
                        self.provider.page_size = int(m["n"])
                try:
                    res = self.provider.handle(method, u.path, query, obj if obj is not None else ({} if method in ("POST", "PUT") else None),
                                               {k: v for k, v in headers.items() if k in ("if-match", "opc-retry-token")})
                finally:
                    self.provider.page_size = saved
                status, payload, hdr, change = res.status, res.body, dict(res.headers), res.change
                if not self.provider.source_size_in_read:
                    payload = _without_source_size(payload)
                payload = _number_form(payload, self.provider.number_style)
                op = op or res.operation
                for m in modifiers:
                    if m["type"] == "drop_fields":
                        payload = self._cut(payload, m["fields"])
                for r in self.faults.pick_all(ctx, "after"):
                    fault_ids.append(r["id"])
                    status, payload, hdr, action = self._fault_reply(r, status, payload)
        rid = "%s-%06d" % (self.provider.seed, self.provider.clock)
        raw = b"" if payload is None else json.dumps(payload, sort_keys=True).encode()
        hdr = dict(hdr)
        hdr["opc-request-id"] = rid
        hdr["content-type"] = "application/json"
        applied = bool(change)  # the provider changed its state, whatever the caller was told afterwards
        self.audit.record(principal=a.principal, claimed_key_id=a.key_id, auth=a.reason, method=method, path=target, resource_type=rtype, operation=op,
                          request_digest=_digest(body), response_digest=None if (action or "").split(":")[0] in ("drop", "delay") else _digest(raw), status=status, write_attempt=method in WRITE_METHODS,
                          write_applied=applied, state_change=change, fault=fault_ids or None, opc_request_id=rid,
                          ts_logical=self.provider.now(), source="api", action=action, next_page=hdr.get("opc-next-page"),
                          error=_error_of(status, payload))
        return Reply(status, hdr, raw, action)

    @staticmethod
    def _cut(payload, fields):
        def cut(o):
            return {k: v for k, v in o.items() if k not in fields} if isinstance(o, dict) else o
        return [cut(x) for x in payload] if isinstance(payload, list) else cut(payload)

    @staticmethod
    def _denied(deny, method, op):
        if "*" in deny or (op in deny):
            return True
        return "write" in deny and method in WRITE_METHODS

    def _fault_reply(self, rule, status=None, payload=None):
        a = rule["action"]
        t = a["type"]
        if t == "status":
            return a["status"], {"code": a.get("code", "InternalError"), "message": a.get("message", "injected fault")}, dict(a.get("headers", {})), None
        if t in ("drop", "delay", "truncate"):
            return (0 if status is None else status), payload, {}, t if t != "delay" else "delay:%d" % int(a.get("delay_ms", 1000))
        return status, payload, {}, None

    # ---- the control surface -----------------------------------------------------------------------------------------------
    def control(self, method, path, body):
        with self.lock:
            return self._control(method, path, body)

    def _control(self, method, path, body):
        body = body or {}
        if path == "/ctl/health" and method == "GET":
            return 200, {"mock_version": MOCK_VERSION, "catalog_digest": self.catalog.digest()}
        if path == "/ctl/reset" and method == "POST":
            self.provider.reset(body.get("seed", "0"))
            self.faults.clear()
            self.initial = self.provider.export()
            self.audit.record(event="reset", seed=str(body.get("seed", "0")), ts_logical=self.provider.now(), source="control")
            return 200, {"seed": self.provider.seed}
        if path == "/ctl/principals" and method == "POST":
            try:
                self.principals.register(body["name"], body["key_id"], body["public_key_pem"], body.get("deny"))
            except (KeyError, ValueError) as e:
                return 400, {"error": str(e)}
            self.audit.record(event="principal", name=body["name"], deny=body.get("deny", []), source="control")
            return 200, {"principals": self.principals.names()}
        if path == "/ctl/faults" and method == "POST":
            try:
                self.faults.set(body.get("rules", []))
            except ValueError as e:
                return 400, {"error": str(e)}
            self.audit.record(event="faults", rule_ids=[r["id"] for r in self.faults.status()], source="control")
            return 200, {"rules": self.faults.status()}
        if path == "/ctl/faults" and method == "DELETE":
            self.faults.clear()
            return 200, {"rules": []}
        if path == "/ctl/faults" and method == "GET":
            return 200, {"rules": self.faults.status()}
        if path == "/ctl/advance" and method == "POST":
            n = self.provider.advance()
            self.audit.record(event="advance", changed=n, ts_logical=self.provider.now(), source="control")
            return 200, {"changed": n}
        if path == "/ctl/settle" and method == "POST":
            self.provider.settle_override[body["type"]] = int(body["reads"])
            self.audit.record(event="settle", type=body["type"], reads=int(body["reads"]), source="control")
            return 200, {"settle_override": self.provider.settle_override}
        if path == "/ctl/terminated-listed" and method == "POST":
            # whether a terminated object of a type stays in the provider's listings is a provider fact the catalog only assumes for VCN and Subnet
            self.provider.listed_override[str(body["type"])] = bool(body["listed"])
            self.audit.record(event="terminated-listed", type=str(body["type"]), listed=bool(body["listed"]), source="control")
            return 200, {"listed_override": self.provider.listed_override}
        if path == "/ctl/number-style" and method == "POST":
            # the wire form of whole numbers in the shape configuration is a provider fact this mock does not know; the test chooses it
            if body.get("style") not in ("float", "integer"):
                return 400, {"error": "style is float or integer"}
            self.provider.number_style = body["style"]
            self.audit.record(event="number-style", style=body["style"], source="control")
            return 200, {"style": body["style"]}
        if path == "/ctl/source-size-in-read" and method == "POST":
            # whether a real instance read repeats the boot volume size in sourceDetails is a provider fact this mock does not know (measured: the
            # real launches of the baseline 09 run were observed by the Relay, which refuses any number in a projected member; unmeasured which)
            self.provider.source_size_in_read = bool(body.get("enabled"))
            self.audit.record(event="source-size-in-read", enabled=bool(body.get("enabled")), source="control")
            return 200, {"enabled": self.provider.source_size_in_read}
        if path == "/ctl/next-id" and method == "POST":
            # a test control, not a provider behaviour: the next creation of this type gets this identifier (for a configuration that pins
            # fixed identifiers); the audit records it so that the run shows which identifiers were chosen
            ocid_type, oid = str(body["type"]), str(body["id"])
            if not oid.startswith("ocid1.%s." % ocid_type) or self.provider.find(oid)[0] is not None:
                return 400, {"error": "the identifier has the wrong form or exists"}
            self.provider.pinned_ids.setdefault(ocid_type, []).append(oid)
            self.audit.record(event="next-id", type=ocid_type, id=oid, source="control")
            return 200, {"queued": self.provider.pinned_ids[ocid_type]}
        if path == "/ctl/page-size" and method == "POST":
            self.provider.page_size = int(body["n"])
            return 200, {"page_size": self.provider.page_size}
        if path == "/ctl/seed/volume-attachment" and method == "POST":
            v = self.provider.seed_volume_attachment(body.get("instanceId"), body.get("volumeId"))
            if v is None:
                return 404, {"error": "no such instance"}
            self.audit.record(event="seed", kind="volumeAttachment", id=v["id"], source="control")
            return 200, v
        if path == "/ctl/export" and method == "GET":
            return 200, {"mock_version": MOCK_VERSION, "catalog_digest": self.catalog.digest(), "initial": self.initial, "final": self.provider.export(),
                         "audit_summary": self.audit.summary(), "audit_head": self.audit.prev}
        if path == "/ctl/audit" and method == "GET":
            return 200, {"lines": self.audit.lines()}
        return 404, {"error": "unknown control path"}
