# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Deterministic fault injection. Rules are set by the test controller through the control interface, never by the Relay.

A rule matches requests by principal, operation, method, path pattern and resource type, and fires on a fixed ordinal of the matching
requests (nth, times), so a scenario gives the same result on every run. phase "before" answers the fault instead of the request (no
state change); phase "after" lets the request take effect and then replaces the answer (the outcome is unknown to the caller).
"""
import re
import threading

ACTIONS = ("status", "drop", "delay", "truncate", "drop_fields", "page_size")


class Rules:
    def __init__(self):
        self.lock = threading.Lock()
        self.rules = []

    def set(self, rules):
        out = []
        for i, r in enumerate(rules):
            act = r.get("action", {})
            if act.get("type") not in ACTIONS:
                raise ValueError("rule %s: unknown action" % r.get("id", i))
            if r.get("phase", "before") not in ("before", "after"):
                raise ValueError("rule %s: phase" % r.get("id", i))
            out.append({"id": r.get("id", "fault-%d" % (i + 1)), "match": r.get("match", {}), "nth": int(r.get("nth", 1)), "times": int(r.get("times", 1)),
                        "phase": r.get("phase", "before"), "action": act, "seen": 0, "fired": 0})
        with self.lock:
            self.rules = out

    def clear(self):
        with self.lock:
            self.rules = []

    def status(self):
        with self.lock:
            return [{"id": r["id"], "seen": r["seen"], "fired": r["fired"]} for r in self.rules]

    @staticmethod
    def _matches(m, ctx):
        if m.get("principal") and m["principal"] != ctx["principal"]:
            return False
        if m.get("operation") and m["operation"] != ctx["operation"]:
            return False
        if m.get("method") and m["method"] != ctx["method"]:
            return False
        if m.get("resource_type") and m["resource_type"] != ctx["resource_type"]:
            return False
        if m.get("path_regex") and not re.search(m["path_regex"], ctx["path"]):
            return False
        return True

    MODIFIERS = ("drop_fields", "page_size")

    def pick_all(self, ctx, phase):
        """Every modifier rule that fires plus at most one replacing rule (the first), each counted once for this request."""
        out, replaced = [], False
        with self.lock:
            for r in self.rules:
                if r["phase"] != phase and r["action"]["type"] not in self.MODIFIERS:
                    continue
                if r["action"]["type"] in self.MODIFIERS and phase != "before":
                    continue
                if not self._matches(r["match"], ctx):
                    continue
                is_mod = r["action"]["type"] in self.MODIFIERS
                if not is_mod and replaced:
                    continue
                r["seen"] += 1
                if r["seen"] >= r["nth"] and r["fired"] < r["times"]:
                    r["fired"] += 1
                    out.append(r)
                    replaced = replaced or not is_mod
        return out

    def pick(self, ctx, phase):
        """Return the first rule that fires for this request in this phase, else None. ctx: principal, operation, method, resource_type, path."""
        with self.lock:
            for r in self.rules:
                if r["phase"] != phase or not self._matches(r["match"], ctx):
                    continue
                r["seen"] += 1
                if r["seen"] >= r["nth"] and r["fired"] < r["times"]:
                    r["fired"] += 1
                    return r
            return None
