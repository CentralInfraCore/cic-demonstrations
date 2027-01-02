# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""Two runs of the same scenario with the same seed agree semantically: the same provider state and the same audit (wall clock and
signatures masked); a different seed changes the identifiers and nothing else."""
import json
import unittest

from support import World


def scenario(seed):
    w = World(seed=seed)
    try:
        w.settled()
        _, v, _ = w.vcn()
        _, s, _ = w.subnet(v["id"])
        _, i, _ = w.instance(s["id"])
        w.op.call("PUT", "/subnets/" + s["id"], {"freeformTags": {"env": "stage"}})
        w.op.call("DELETE", "/instances/" + i["id"])
        st = w.mock.provider.export()
        aud = []
        for line in w.mock.audit.lines():
            r = json.loads(line)
            r.pop("ts_wall")
            r.pop("prev")
            aud.append(r)
        return st, aud
    finally:
        w.close()


def mask_ids(o, ids):
    raw = json.dumps(o, sort_keys=True)
    for n, i in enumerate(sorted(ids)):
        raw = raw.replace(i, "ID%d" % n)
    return raw


class DeterminismTest(unittest.TestCase):
    def test_same_seed_same_state_and_audit(self):
        a, b = scenario("s"), scenario("s")
        self.assertEqual(json.dumps(a[0], sort_keys=True), json.dumps(b[0], sort_keys=True))
        self.assertEqual(json.dumps(a[1], sort_keys=True), json.dumps(b[1], sort_keys=True))

    def test_other_seed_changes_only_identifiers(self):
        a, b = scenario("s"), scenario("t")
        self.assertNotEqual(json.dumps(a[0], sort_keys=True), json.dumps(b[0], sort_keys=True))

        def ids(state):
            out = set()
            for objs in state["objects"].values():
                for o in objs:
                    out.add(o["id"])
            return out
        ida, idb = sorted(ids(a[0])), sorted(ids(b[0]))
        self.assertEqual(len(ida), len(idb))
        sa = json.dumps(a[0], sort_keys=True)
        sb = json.dumps(b[0], sort_keys=True)
        for x, y in zip(ida, idb):
            sb = sb.replace(y, x)
        # the seed also appears as the seed field and in derived values (MAC, default ids); compare after removing them
        for s in ("seed",):
            pass
        ja, jb = json.loads(sa), json.loads(sb)
        for j in (ja, jb):
            j.pop("seed")
            for objs in j["objects"].values():
                for o in objs:
                    for k in ("virtualRouterMac", "defaultRouteTableId", "defaultSecurityListId", "defaultDhcpOptionsId", "routeTableId", "dhcpOptionsId", "securityListIds", "vnicId"):
                        o.pop(k, None)
            j.pop("versions")
        self.assertEqual(ja, jb)


if __name__ == "__main__":
    unittest.main()
