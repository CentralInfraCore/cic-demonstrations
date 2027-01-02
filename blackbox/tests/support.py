# SPDX-License-Identifier: CC-BY-NC-SA-4.0
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "mock"))
CATALOG = os.path.join(HERE, "..", "catalog", "resources.json")

import ocisign  # noqa: E402
from ociprov.mock import Mock  # noqa: E402

COMP = "ocid1.compartment.oc1..aaaatestcompartment"
AD = "AD-1"
IMAGE = "ocid1.image.oc1.eu-frankfurt-1.aaaatestimage"


class World:
    """A mock in a temp directory with two registered identities: the operator and the relay."""

    def __init__(self, seed="t1"):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.mock = Mock(CATALOG, os.path.join(d, "state"), seed=seed)
        self.keys = {}
        for n in ("operator", "relay", "stranger"):
            self.keys[n] = ocisign.make_key(d, n)
        for n in ("operator", "relay"):
            with open(self.keys[n][1]) as f:
                pem = f.read()
            self.mock.control("POST", "/ctl/principals", {"name": n, "key_id": "ten/%s/fp" % n, "public_key_pem": pem})
        self.op = ocisign.InProcess(self.mock, self.keys["operator"][0], "ten/operator/fp")
        self.relay = ocisign.InProcess(self.mock, self.keys["relay"][0], "ten/relay/fp")

    def close(self):
        self.tmp.cleanup()

    def settled(self):
        self.mock.control("POST", "/ctl/settle", {"type": "vcn", "reads": 0})
        self.mock.control("POST", "/ctl/settle", {"type": "subnet", "reads": 0})
        self.mock.control("POST", "/ctl/settle", {"type": "instance", "reads": 0})

    def vcn(self, who=None, **kw):
        body = {"compartmentId": COMP, "cidrBlocks": ["10.0.0.0/16"], "displayName": "v"}
        body.update(kw)
        return (who or self.op).call("POST", "/vcns", body)

    def subnet(self, vcn_id, cidr="10.0.1.0/24", who=None, **kw):
        body = {"compartmentId": COMP, "vcnId": vcn_id, "cidrBlock": cidr, "displayName": "s"}
        body.update(kw)
        return (who or self.op).call("POST", "/subnets", body)

    def instance(self, subnet_id, who=None, **kw):
        body = {"compartmentId": COMP, "availabilityDomain": AD, "shape": "VM.Standard.E4.Flex", "displayName": "i",
                "sourceDetails": {"sourceType": "image", "imageId": IMAGE}, "createVnicDetails": {"subnetId": subnet_id}}
        body.update(kw)
        return (who or self.op).call("POST", "/instances", body)
