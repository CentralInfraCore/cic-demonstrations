#!/usr/bin/env python3
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
"""The provider-generated identifiers the operator's world gets under a seed, learnt by building that world in a throw-away in-process mock.

The release of a run binds the identifiers of the adopted objects, so they have to be known before the release is built, while the mock
that serves the run needs the release's endpoint certificate. The mock generates identifiers from its seed and its own counter, so the same
seed and the same creation order give the same identifiers; the scenarios check that the run's mock really handed out these.

usage: predict_ids.py <seed> <out.json>
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "mock"), os.path.join(HERE, "..", "lib")]
import bbworld  # noqa: E402
import ocisign  # noqa: E402
from ociprov.mock import Mock  # noqa: E402



class Four:
    """bbworld expects (status, body, headers, raw) as the operator client of the running environment gives it."""

    def __init__(self, inner):
        self.inner = inner

    def call(self, *a, **k):
        st, body, headers = self.inner.call(*a, **k)
        return st, body, headers, None


seed, out = sys.argv[1], sys.argv[2]
with tempfile.TemporaryDirectory() as d:
    mock = Mock(os.path.join(HERE, "..", "catalog", "resources.json"), os.path.join(d, "state"), seed=seed)
    priv, pub = ocisign.make_key(d, "operator")
    mock.control("POST", "/ctl/principals", {"name": "operator", "key_id": "bb/operator/fp", "public_key_pem": open(pub).read()})
    world = bbworld.create_world(Four(ocisign.InProcess(mock, priv, "bb/operator/fp")))
ids = {k: world[k]["id"] for k in ("vcn", "subnet", "instance")}
json.dump({"seed": seed, "ids": ids}, open(out, "w"), indent=1, sort_keys=True)
print(json.dumps(ids))
