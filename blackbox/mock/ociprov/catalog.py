# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""The resource catalog of the provider mock: loading, validation and route lookup.

The catalog is data (catalog/resources.json). This module decides nothing about CIC: it only checks that the catalog is well formed and
answers which declared operation a request addresses.
"""
import hashlib
import json
import re

BASES = ("basis",)
ALLOWED_BASIS = ("measured", "documented", "assumption")


class CatalogError(Exception):
    pass


class Catalog:
    def __init__(self, data, raw=None):
        self.data = data
        self.raw = raw
        self.api_version = data["api_version"]
        self.region = data["region"]
        self.resources = data["resources"]
        self.by_collection = {r["collection"]: (name, r) for name, r in self.resources.items()}
        self._check()

    @classmethod
    def load(cls, path):
        with open(path, "rb") as f:
            raw = f.read()
        return cls(json.loads(raw), raw)

    def digest(self):
        return hashlib.sha256(self.raw).hexdigest() if self.raw is not None else None

    def _check(self):
        d = self.data
        for k in ("catalog_version", "service", "api_version", "region", "sources", "resources", "assumptions"):
            if k not in d:
                raise CatalogError("catalog lacks " + k)
        for name, r in self.resources.items():
            for k in ("collection", "ocid_type", "oci_model", "api"):
                if k not in r:
                    raise CatalogError("%s lacks %s" % (name, k))
            for opname, op in r["api"].items():
                for k in ("operation", "method", "path", "success"):
                    if k not in op:
                        raise CatalogError("%s.%s lacks %s" % (name, opname, k))
                # routing is by collection; the declared path must say the same, or the catalog and the server would disagree
                want = "/" + r["collection"] + ("" if opname in ("create", "list") else "/{id}")
                if op["path"] != want:
                    raise CatalogError("%s.%s: path %s does not match the collection route %s" % (name, opname, op["path"], want))
            if r.get("read_only"):
                if any(o in r["api"] for o in ("create", "update", "delete")):
                    raise CatalogError("%s is read_only but declares a write" % name)
                continue
            for k in ("semantic", "fields", "lifecycle"):
                if k not in r:
                    raise CatalogError("%s lacks %s" % (name, k))
            sem = r["semantic"]
            for k in ("general_schema", "oci_realization", "correspondence"):
                if k not in sem:
                    raise CatalogError("%s.semantic lacks %s" % (name, k))
            for k, v in r["lifecycle"].get("basis", {}).items():
                if v.split(" ")[0] not in ALLOWED_BASIS:
                    raise CatalogError("%s lifecycle basis %s=%r is not measured/documented/assumption" % (name, k, v))
            f = r["fields"]
            overlap = set(f["create_only"]) & set(f["mutable"])
            if overlap:
                raise CatalogError("%s: create_only and mutable overlap: %s" % (name, sorted(overlap)))
            for dc in r.get("delete_conditions", []):
                if dc["blocked_by"] not in self.resources:
                    raise CatalogError("%s delete condition names an unknown resource" % name)
            for ref in r.get("references", []):
                if ref["to"] not in self.resources:
                    raise CatalogError("%s reference names an unknown resource" % name)

    def route(self, method, path):
        """Return (api_version_ok, resource_name, op_key, op, object_id) or None.

        path is the URL path without the query. Only /<api_version>/<collection>[/<id>] shapes exist.
        """
        parts = [p for p in path.split("/") if p]
        if len(parts) < 2 or parts[0] != self.api_version:
            return None
        coll = parts[1]
        if coll not in self.by_collection:
            return None
        name, r = self.by_collection[coll]
        oid = parts[2] if len(parts) == 3 else None
        if len(parts) > 3:
            return None
        table = {("POST", False): "create", ("GET", False): "list", ("GET", True): "get", ("PUT", True): "update", ("DELETE", True): "delete"}
        key = table.get((method, oid is not None))
        if key is None or key not in r["api"]:
            return None
        return name, key, r["api"][key], oid


OCID_RE = re.compile(r"^ocid1\.[a-z]+\.oc1\.[a-z0-9-]*\.[a-z0-9]+$")
