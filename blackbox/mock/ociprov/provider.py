# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""The stateful provider core: a small OCI "core" service that keeps its own state and knows nothing about CIC.

It does not read the CIC ledger, the Relay's observation or any function of the Oracle module. Its behaviour comes from the catalog
(catalog/resources.json); each rule there names its basis (measured, documented, assumption).

State transitions happen in two ways only, both deterministic: a read of an object counts toward its settle threshold, and the test
controller may advance every pending transition at once (control interface). Nothing depends on wall-clock time.
"""
import base64
import copy
import datetime
import hashlib
import ipaddress
import json
import re

from .catalog import OCID_RE

TERMINAL = ("TERMINATED",)
TRANSITIONAL_DELETE = ("TERMINATING",)
COMPARTMENT_RE = re.compile(r"^ocid1\.(compartment|tenancy)\.oc1\.[a-z0-9-]*\.[a-z0-9]+$")
IMAGE_RE = re.compile(r"^ocid1\.image\.oc1\.[a-z0-9-]*\.[a-z0-9]+$")
LABEL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{0,14}$")


def canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"))


def digest(o):
    return "sha256:" + hashlib.sha256(canon(o).encode()).hexdigest()


class Result:
    __slots__ = ("status", "body", "headers", "change", "operation")

    def __init__(self, status, body=None, headers=None, change=None, operation=None):
        self.status, self.body, self.headers, self.change, self.operation = status, body, headers or {}, change, operation


def err(status, code, message):
    return Result(status, {"code": code, "message": message})


class Provider:
    def __init__(self, catalog, seed="0", start="2027-01-01T00:00:00Z"):
        self.cat = catalog
        self.start = datetime.datetime.strptime(start, "%Y-%m-%dT%H:%M:%SZ")
        self.page_size = 1000
        self.reset(seed)

    # ---- state -------------------------------------------------------------------------------------------------------------
    def reset(self, seed="0"):
        self.seed = str(seed)
        self.counter = 0
        self.clock = 0  # logical seconds since start; one tick per handled request
        self.objs = {n: {} for n in self.cat.resources}  # type -> id -> object (insertion order)
        self.meta = {}  # id -> bookkeeping the provider keeps (never shown)
        self.tokens = {}  # opc-retry-token -> id
        self.settle_override = {}  # type -> reads, set by the test controller
        self.number_style = "float"  # how whole numbers of the shape configuration are written: "float" (2.0) or "integer" (2)
        self.source_size_in_read = False  # whether an instance read carries sourceDetails.bootVolumeSizeInGBs (the catalog: the size is derivable only from the boot volume reads)
        self.listed_override = {}  # type -> whether a terminated object stays listed, set by the test controller
        self.pinned_ids = {}  # ocid type -> queue of identifiers the test controller chose for the next creations

    def tick(self):
        self.clock += 1

    def now(self):
        return (self.start + datetime.timedelta(seconds=self.clock)).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    def _number(self, v):
        if isinstance(v, (int, float)) and not isinstance(v, bool) and float(v).is_integer():
            return float(v) if self.number_style == "float" else int(v)
        return v

    def new_id(self, ocid_type):
        self.counter += 1
        queue = self.pinned_ids.get(ocid_type)
        if queue:
            return queue.pop(0)
        h = hashlib.sha256(("%s|%s|%d" % (self.seed, ocid_type, self.counter)).encode()).hexdigest()[:60]
        return "ocid1.%s.oc1.%s.%s" % (ocid_type, self.cat.region, h)

    def etag(self, oid):
        return hashlib.sha256(("%s|%d" % (oid, self.meta[oid]["version"])).encode()).hexdigest()[:32]

    def export(self):
        return {"seed": self.seed, "clock": self.clock, "counter": self.counter,
                "objects": {t: list(v.values()) for t, v in self.objs.items()},
                "versions": {k: m["version"] for k, m in sorted(self.meta.items())}}

    def find(self, oid):
        for t, d in self.objs.items():
            if oid in d:
                return t, d[oid]
        return None, None

    # ---- lifecycle ---------------------------------------------------------------------------------------------------------
    def _settle_reads(self, rtype):
        if rtype in self.settle_override:
            return self.settle_override[rtype]
        return self.cat.resources[rtype].get("lifecycle", {}).get("settle_reads", 0)

    def _new_meta(self, rtype, oid, pending):
        self.meta[oid] = {"type": rtype, "version": 1, "reads": 0, "pending": pending, "created_clock": self.clock,
                          "children": [], "preserve_boot_volume": False}

    def _finish(self, oid):
        """Complete the pending transition of one object (create settles, delete terminates)."""
        m = self.meta[oid]
        rtype = m["type"]
        o = self.objs[rtype].get(oid)
        if o is None or not m["pending"]:
            return
        lc = self.cat.resources[rtype].get("lifecycle", {})
        if m["pending"] == "create":
            o[m.get("state_field", "lifecycleState")] = m.get("settled_state") or lc.get("settled_state", "AVAILABLE")
            for cid in m["children"]:
                cm = self.meta.get(cid)
                if cm and cm["pending"] == "create":
                    self._finish(cid)
        elif m["pending"] == "delete":
            o["lifecycleState"] = lc.get("deleted_state", "TERMINATED")
            if rtype == "instance":
                self._release_instance(oid)
            if not self.listed_override.get(rtype, lc.get("terminated_listed", True)):
                del self.objs[rtype][oid]
        m["pending"] = None

    def _release_instance(self, oid):
        m = self.meta[oid]
        for cid in m["children"]:
            ctype = self.meta[cid]["type"]
            if ctype == "bootVolume" and m["preserve_boot_volume"]:
                continue
            self.objs[ctype].pop(cid, None)

    def advance(self):
        """Complete every pending transition now (time passes). Returns the number of objects changed."""
        n = 0
        for oid in list(self.meta):
            if self.meta[oid]["pending"]:
                self._finish(oid)
                n += 1
        return n

    def _count_read(self, rtype, oid):
        m = self.meta.get(oid)
        if not m or not m["pending"] or m.get("parent"):
            return  # a child settles only with its parent
        m["reads"] += 1
        if m["reads"] > self._settle_reads(rtype):
            self._finish(oid)

    # ---- helpers -----------------------------------------------------------------------------------------------------------
    def _live(self, o):
        return o.get("lifecycleState") not in TERMINAL + TRANSITIONAL_DELETE

    def _known_fields(self, r):
        f = r["fields"]
        return set(f["create_required"]) | set(f["create_only"]) | set(f["mutable"]) | set(f.get("defaults", {}))

    def _ext(self, o):
        return copy.deepcopy(o)

    def _headers(self, oid):
        return {"etag": self.etag(oid)}

    # ---- entry point -------------------------------------------------------------------------------------------------------
    def handle(self, method, path, query, body, headers):
        self.tick()
        route = self.cat.route(method, path)
        if route is None:
            return err(404, "NotAuthorizedOrNotFound", "Authorization failed or requested resource not found.")
        rtype, key, op, oid = route
        r = self.cat.resources[rtype]
        res = getattr(self, "_" + key)(rtype, r, oid, query, body, headers)
        res.operation = op["operation"]
        if res.status < 300:
            res.status = op["success"] if res.status == 200 else res.status
        return res

    # ---- reads -------------------------------------------------------------------------------------------------------------
    def _get(self, rtype, r, oid, query, body, headers):
        o = self.objs[rtype].get(oid)
        if o is None:
            return err(404, "NotAuthorizedOrNotFound", "Authorization failed or requested resource not found.")
        self._count_read(rtype, oid)  # the read that reaches the threshold already sees the settled state
        out = self._ext(o)
        hdr = self._headers(oid) if not r.get("read_only") else {}
        return Result(200, out, hdr)

    def _list(self, rtype, r, oid, query, body, headers):
        op = r["api"]["list"]
        for f in op.get("required_filters", []):
            if not query.get(f):
                return err(400, "MissingParameter", "Missing query parameter: %s" % f)
        allowed = set(op.get("filters", [])) | {"limit", "page", "sortBy", "sortOrder"}
        for k in query:
            if k not in allowed:
                return err(400, "InvalidParameter", "Unknown query parameter: %s" % k)
        items = []
        for o in self.objs[rtype].values():
            ok = True
            for f in op.get("filters", []):
                if query.get(f) and o.get(f) != query[f]:
                    ok = False
                    break
            if ok:
                items.append(o)
        if query.get("sortOrder", "DESC") == "DESC":
            items = list(reversed(items))  # documented default: newest first
        try:
            limit = min(int(query["limit"]), 1000) if query.get("limit") else self.page_size
            start = int(base64.urlsafe_b64decode(query["page"] + "==").decode().split(":")[1]) if query.get("page") else 0
        except (ValueError, IndexError, UnicodeDecodeError):
            return err(400, "InvalidParameter", "Invalid limit or page.")
        if limit < 1:
            return err(400, "InvalidParameter", "limit must be at least 1.")
        page = items[start:start + limit]
        for o in page:
            self._count_read(rtype, o["id"])
        out = [self._ext(o) for o in page]
        hdr = {}
        if start + limit < len(items):
            hdr["opc-next-page"] = base64.urlsafe_b64encode(("p:%d" % (start + limit)).encode()).decode().rstrip("=")
        return Result(200, out, hdr)

    # ---- create ------------------------------------------------------------------------------------------------------------
    def _check_body(self, r, body, for_create):
        if not isinstance(body, dict):
            return err(400, "InvalidParameter", "The request body must be a JSON object.")
        known = self._known_fields(r)
        for k in body:
            if k not in known:
                return err(400, "InvalidParameter", "Unrecognized field: %s" % k)
        for k in ("freeformTags",):
            if k in body and not (isinstance(body[k], dict) and all(isinstance(v, str) for v in body[k].values())):
                return err(400, "InvalidParameter", "%s must map strings to strings." % k)
        if "definedTags" in body and not isinstance(body["definedTags"], dict):
            return err(400, "InvalidParameter", "definedTags must be an object.")
        if "displayName" in body and not (isinstance(body["displayName"], str) and 1 <= len(body["displayName"]) <= 255):
            return err(400, "InvalidParameter", "displayName must be a string of 1 to 255 characters.")
        if for_create:
            for k in r["fields"]["create_required"]:
                if body.get(k) in (None, "", [], {}):
                    return err(400, "MissingParameter", "Missing required field: %s" % k)
            for k in r["fields"].get("mock_requires", []):
                if body.get(k) in (None, "", [], {}):
                    return err(400, "MissingParameter", "Missing required field (mock limit: launch and create need %s): %s" % (k, k))
            for k in r["fields"].get("mock_unsupported", []):
                if k in body:
                    return err(400, "InvalidParameter", "Field %s is not supported by this mock (simulation limit)." % k)
            for group in r["fields"].get("create_one_of", []):
                if not any(body.get(k) for k in group):
                    return err(400, "MissingParameter", "One of %s is required." % " or ".join(group))
            if not COMPARTMENT_RE.match(str(body.get("compartmentId", ""))):
                return err(400, "InvalidParameter", "compartmentId is not a compartment OCID.")
        return None

    def _create(self, rtype, r, oid, query, body, headers):
        bad = self._check_body(r, body, True)
        if bad:
            return bad
        token = headers.get("opc-retry-token")
        if token and token in self.tokens:
            prior = self.objs[rtype].get(self.tokens[token])
            if prior is not None:
                return Result(200, self._ext(prior), self._headers(prior["id"]))
        res = getattr(self, "_create_" + rtype)(r, body)
        if res.status == 200 and token:
            self.tokens[token] = res.body["id"]
        return res

    def _stamp(self, rtype, obj, body, r):
        obj.update({"timeCreated": self.now(), "freeformTags": copy.deepcopy(body.get("freeformTags", r["fields"]["defaults"].get("freeformTags", {}))),
                    "definedTags": copy.deepcopy(body.get("definedTags", r["fields"]["defaults"].get("definedTags", {})))})

    def _compact_time(self):
        return self.now().replace("-", "").replace(":", "").replace("T", "")[:12]

    def _create_vcn(self, r, body):
        blocks = list(body.get("cidrBlocks") or [body["cidrBlock"]])
        try:
            nets = [ipaddress.ip_network(b, strict=True) for b in blocks]
        except (ValueError, TypeError):
            return err(400, "InvalidParameter", "A CIDR block is not a valid network.")
        if any(n.version != 4 for n in nets) or any(not (16 <= n.prefixlen <= 30) for n in nets):
            return err(400, "InvalidParameter", "A VCN CIDR block must be an IPv4 network of /16 to /30.")
        if body.get("dnsLabel") is not None and not LABEL_RE.match(str(body["dnsLabel"])):
            return err(400, "InvalidParameter", "dnsLabel is not a valid DNS label.")
        vid = self.new_id("vcn")
        o = {"id": vid, "compartmentId": body["compartmentId"], "cidrBlock": blocks[0], "cidrBlocks": blocks,
             "displayName": body.get("displayName", "vcn" + self._compact_time()), "lifecycleState": r["lifecycle"]["create_state"],
             "defaultRouteTableId": self.new_id("routetable"), "defaultSecurityListId": self.new_id("securitylist"),
             "defaultDhcpOptionsId": self.new_id("dhcpoptions")}
        if body.get("dnsLabel"):
            o["dnsLabel"] = body["dnsLabel"]
            o["vcnDomainName"] = body["dnsLabel"] + ".oraclevcn.com"
        self._stamp("vcn", o, body, r)
        self.objs["vcn"][vid] = o
        self._new_meta("vcn", vid, "create")
        self._apply_zero_settle("vcn", vid)
        return Result(200, self._ext(self.objs["vcn"][vid]), self._headers(vid), {"kind": "create", "type": "vcn", "id": vid, "after": digest(o)})

    def _apply_zero_settle(self, rtype, oid):
        if self._settle_reads(rtype) == 0:
            self._finish(oid)

    def _create_subnet(self, r, body):
        vcn = self.objs["vcn"].get(body["vcnId"])
        if vcn is None or not self._live(vcn):
            return err(404, "NotAuthorizedOrNotFound", "Authorization failed or requested resource not found.")
        try:
            net = ipaddress.ip_network(body["cidrBlock"], strict=True)
        except (ValueError, TypeError):
            return err(400, "InvalidParameter", "cidrBlock is not a valid network.")
        if net.version != 4 or not (16 <= net.prefixlen <= 30):
            return err(400, "InvalidParameter", "A subnet CIDR block must be an IPv4 network of /16 to /30.")
        if not any(net.subnet_of(ipaddress.ip_network(b)) for b in vcn["cidrBlocks"]):
            return err(400, "InvalidParameter", "The subnet CIDR block is not inside a CIDR block of the VCN.")
        for s in self.objs["subnet"].values():
            if s["vcnId"] == vcn["id"] and self._live(s) and net.overlaps(ipaddress.ip_network(s["cidrBlock"])):
                return err(400, "InvalidParameter", "The subnet CIDR block overlaps an existing subnet of the VCN.")
        if body.get("dnsLabel") is not None and not LABEL_RE.match(str(body["dnsLabel"])):
            return err(400, "InvalidParameter", "dnsLabel is not a valid DNS label.")
        d = r["fields"]["defaults"]
        sid = self.new_id("subnet")
        o = {"id": sid, "compartmentId": body["compartmentId"], "vcnId": vcn["id"], "cidrBlock": body["cidrBlock"],
             "displayName": body.get("displayName", "subnet" + self._compact_time()), "lifecycleState": r["lifecycle"]["create_state"],
             "prohibitPublicIpOnVnic": body.get("prohibitPublicIpOnVnic", d["prohibitPublicIpOnVnic"]),
             "prohibitInternetIngress": body.get("prohibitInternetIngress", d["prohibitInternetIngress"]),
             "routeTableId": vcn["defaultRouteTableId"], "dhcpOptionsId": vcn["defaultDhcpOptionsId"],
             "securityListIds": [vcn["defaultSecurityListId"]],
             "virtualRouterIp": str(net.network_address + 1),
             "virtualRouterMac": "00:00:17:%02x:%02x:%02x" % tuple(hashlib.sha256(sid.encode()).digest()[:3])}
        if body.get("availabilityDomain"):
            o["availabilityDomain"] = body["availabilityDomain"]
        if body.get("dnsLabel"):
            o["dnsLabel"] = body["dnsLabel"]
            if vcn.get("dnsLabel"):
                o["subnetDomainName"] = "%s.%s.oraclevcn.com" % (body["dnsLabel"], vcn["dnsLabel"])
        self._stamp("subnet", o, body, r)
        self.objs["subnet"][sid] = o
        self._new_meta("subnet", sid, "create")
        self._apply_zero_settle("subnet", sid)
        return Result(200, self._ext(self.objs["subnet"][sid]), self._headers(sid), {"kind": "create", "type": "subnet", "id": sid, "after": digest(o)})

    def _create_instance(self, r, body):
        if body["shape"] not in r["shapes"]:
            return err(400, "InvalidParameter", "Unknown shape: %s" % body["shape"])
        vnic = body.get("createVnicDetails") or {}
        subnet_id = vnic.get("subnetId") or body.get("subnetId")
        if not subnet_id:
            return err(400, "MissingParameter", "A subnet is required (createVnicDetails.subnetId).")
        src = body.get("sourceDetails") or {}
        image = src.get("imageId") or body.get("imageId")
        if not image or not IMAGE_RE.match(str(image)):
            return err(400, "InvalidParameter", "An image OCID is required (sourceDetails.imageId).")
        sub = self.objs["subnet"].get(subnet_id)
        if sub is None:
            return err(404, "NotAuthorizedOrNotFound", "Authorization failed or requested resource not found.")
        if sub["lifecycleState"] != "AVAILABLE":
            return err(409, "IncorrectState", "The subnet is not in the AVAILABLE state.")
        size = int(src.get("bootVolumeSizeInGBs") or 50)
        iid = self.new_id("instance")
        n = self.counter
        o = {"id": iid, "availabilityDomain": body["availabilityDomain"], "compartmentId": body["compartmentId"], "shape": body["shape"],
             "displayName": body.get("displayName", "instance" + self._compact_time()), "lifecycleState": r["lifecycle"]["create_state"],
             "region": "fra", "faultDomain": "FAULT-DOMAIN-%d" % (n % 3 + 1), "launchMode": "PARAVIRTUALIZED",
             "metadata": copy.deepcopy(body.get("metadata", {})),
             "sourceDetails": {"sourceType": "image", "imageId": image, "bootVolumeSizeInGBs": size}}
        if body["shape"].endswith(".Flex"):
            o["shapeConfig"] = {k: float(v) for k, v in (body.get("shapeConfig") or {"ocpus": 1.0, "memoryInGBs": 16.0}).items()}  # stored as numbers; the wire form is chosen when an answer is written (number_style)
        self._stamp("instance", o, body, r)
        self.objs["instance"][iid] = o
        self._new_meta("instance", iid, "create")
        ad, comp = body["availabilityDomain"], body["compartmentId"]
        ip = self._next_ip(sub)
        vnic_id = self.new_id("vnic")
        va = {"id": self.new_id("vnicattachment"), "instanceId": iid, "vnicId": vnic_id, "subnetId": sub["id"], "compartmentId": comp, "availabilityDomain": ad,
              "nicIndex": 0, "displayName": o["displayName"] + " (primary VNIC)", "lifecycleState": "ATTACHING", "timeCreated": self.now()}
        pip = {"id": self.new_id("privateip"), "vnicId": vnic_id, "subnetId": sub["id"], "compartmentId": comp, "availabilityDomain": ad,
               "ipAddress": ip, "isPrimary": True, "ipState": "PROVISIONING", "timeCreated": self.now()}
        bv = {"id": self.new_id("bootvolume"), "compartmentId": comp, "availabilityDomain": ad, "sizeInGBs": size, "imageId": image,
              "displayName": o["displayName"] + " (Boot Volume)", "lifecycleState": "PROVISIONING", "timeCreated": self.now()}
        ba = {"id": self.new_id("instancebootvolumeattachment"), "instanceId": iid, "bootVolumeId": bv["id"], "compartmentId": comp, "availabilityDomain": ad,
              "displayName": "Boot volume attachment", "lifecycleState": "ATTACHING", "timeCreated": self.now()}
        # the children complete with the instance, each into its own settled state
        for t, c, settled in (("vnicAttachment", va, "ATTACHED"), ("privateIp", pip, "AVAILABLE"), ("bootVolume", bv, "AVAILABLE"), ("bootVolumeAttachment", ba, "ATTACHED")):
            self.objs[t][c["id"]] = c
            self._new_meta(t, c["id"], "create")
            self.meta[c["id"]].update({"parent": iid, "settled_state": settled, "state_field": "ipState" if t == "privateIp" else "lifecycleState"})
            self.meta[iid]["children"].append(c["id"])
        self._apply_zero_settle("instance", iid)
        return Result(200, self._ext(self.objs["instance"][iid]), self._headers(iid), {"kind": "create", "type": "instance", "id": iid, "after": digest(o)})

    def _next_ip(self, subnet):
        net = ipaddress.ip_network(subnet["cidrBlock"])
        used = {p["ipAddress"] for p in self.objs["privateIp"].values() if p["subnetId"] == subnet["id"]}
        for host in list(net.hosts())[1:]:  # the first host address is the virtual router
            if str(host) not in used:
                return str(host)
        return None

    # ---- update ------------------------------------------------------------------------------------------------------------
    def _update(self, rtype, r, oid, query, body, headers):
        o = self.objs[rtype].get(oid)
        if o is None:
            return err(404, "NotAuthorizedOrNotFound", "Authorization failed or requested resource not found.")
        bad = self._check_body(r, body, False)
        if bad:
            return bad
        immutable = [k for k in body if k not in r["fields"]["mutable"]]
        if immutable:
            return err(400, "InvalidParameter", "Field is not updatable: %s" % ", ".join(sorted(immutable)))
        if headers.get("if-match") and headers["if-match"] != self.etag(oid):
            return err(412, "NoEtagMatch", "The If-Match header does not match the current ETag of the resource.")
        if not self._live(o):
            return err(409, "IncorrectState", "The resource is in a state that does not allow the update.")
        before = digest(o)
        for k, v in body.items():
            o[k] = copy.deepcopy(v)
        self.meta[oid]["version"] += 1
        return Result(200, self._ext(o), self._headers(oid), {"kind": "update", "type": rtype, "id": oid, "before": before, "after": digest(o)})

    # ---- delete ------------------------------------------------------------------------------------------------------------
    def _delete(self, rtype, r, oid, query, body, headers):
        o = self.objs[rtype].get(oid)
        if o is None:
            return err(404, "NotAuthorizedOrNotFound", "Authorization failed or requested resource not found.")
        if headers.get("if-match") and headers["if-match"] != self.etag(oid):
            return err(412, "NoEtagMatch", "The If-Match header does not match the current ETag of the resource.")
        if not self._live(o):
            return err(409, "IncorrectState", "The resource is already being terminated.")
        for dc in r.get("delete_conditions", []):
            for other in self.objs[dc["blocked_by"]].values():
                if other.get(dc["via"]) == oid and self._live(other):
                    return err(dc["status"], dc["code"], "The %s has dependent %s resources (%s)." % (rtype, dc["blocked_by"], dc["id"]))
        before = digest(o)
        if rtype == "instance":
            self.meta[oid]["preserve_boot_volume"] = str(query.get("preserveBootVolume", "false")).lower() == "true"
        o["lifecycleState"] = r["lifecycle"]["delete_state"]
        self.meta[oid]["pending"] = "delete"
        self.meta[oid]["reads"] = 0
        self.meta[oid]["version"] += 1
        self._apply_zero_settle(rtype, oid)
        return Result(200, None, {}, {"kind": "delete", "type": rtype, "id": oid, "before": before, "after": digest(self.objs[rtype].get(oid, {"deleted": oid}))})

    # ---- seeding by the test controller (not part of the OCI API) ----------------------------------------------------------
    def seed_volume_attachment(self, instance_id, volume_id=None):
        inst = self.objs["instance"].get(instance_id)
        if inst is None:
            return None
        v = {"id": self.new_id("volumeattachment"), "instanceId": instance_id, "volumeId": volume_id or self.new_id("volume"),
             "compartmentId": inst["compartmentId"], "availabilityDomain": inst["availabilityDomain"], "attachmentType": "paravirtualized",
             "displayName": "volume attachment", "lifecycleState": "ATTACHED", "timeCreated": self.now()}
        self.objs["volumeAttachment"][v["id"]] = v
        self._new_meta("volumeAttachment", v["id"], None)
        return v
