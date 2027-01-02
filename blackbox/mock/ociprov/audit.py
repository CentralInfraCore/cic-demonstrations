# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""The provider's own audit log: one JSON line per request that reached it, written by the mock and by nothing else.

Each line carries the hash of the previous line, so a removed or edited line is detectable. The log is not derived from any CIC
record. A rejected write attempt and an applied state change are separate facts and are counted separately.
"""
import datetime
import hashlib
import json
import threading

WRITE_METHODS = ("POST", "PUT", "DELETE", "PATCH")
GENESIS = "sha256:" + "0" * 64


def line_hash(line):
    return "sha256:" + hashlib.sha256(line.encode()).hexdigest()


class Audit:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.seq = 0
        self.prev = GENESIS
        self.records = []
        open(path, "w").close()

    def record(self, **fields):
        with self.lock:
            self.seq += 1
            rec = {"seq": self.seq, "ts_wall": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "prev": self.prev}
            rec.update(fields)
            line = json.dumps(rec, sort_keys=True, separators=(",", ":"))
            with open(self.path, "a") as f:
                f.write(line + "\n")
            self.prev = line_hash(line)
            self.records.append(rec)
            return rec

    def lines(self):
        with self.lock, open(self.path) as f:
            return f.read().splitlines()

    def summary(self):
        out = {}
        for r in self.records:
            if r.get("event"):
                continue
            who = r.get("principal") or "unauthenticated"
            s = out.setdefault(who, {"requests": 0, "reads": 0, "write_attempts": 0, "write_applied": 0, "write_rejected": 0, "fault_injected": 0})
            s["requests"] += 1
            if r["method"] in WRITE_METHODS:
                s["write_attempts"] += 1
                if r.get("write_applied"):
                    s["write_applied"] += 1
                else:
                    s["write_rejected"] += 1
            else:
                s["reads"] += 1
            if r.get("fault"):
                s["fault_injected"] += 1
        return out


def verify_chain(lines):
    """Check the hash chain of audit lines; returns (ok, index_of_first_bad or None)."""
    prev = GENESIS
    for i, line in enumerate(lines):
        rec = json.loads(line)
        if rec["prev"] != prev or rec["seq"] != i + 1:
            return False, i
        prev = line_hash(line)
    return True, None
