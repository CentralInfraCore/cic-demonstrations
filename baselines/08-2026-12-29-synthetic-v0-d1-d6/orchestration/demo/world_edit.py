#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""An external change in the provider simulator's world file: the stand-in for what an operator does outside CIC.

  world_edit.py WORLD set-tag <vcns|subnets|instances> KEY VALUE
  world_edit.py WORLD remove <vcns|subnets|instances>      (the objects of the kind, with their attachments and boot volumes)
"""
import json
import sys

w_path, op, coll = sys.argv[1], sys.argv[2], sys.argv[3]
w = json.load(open(w_path))
if op == "set-tag":
    for o in w[coll]:
        o["freeformTags"][sys.argv[4]] = sys.argv[5]
elif op == "remove":
    ids = {o["id"] for o in w[coll]}
    w[coll] = []
    if coll == "instances":
        w["attachments"] = [a for a in w.get("attachments", []) if a.get("instanceId") not in ids]
        w["bootVolumeAttachments"] = [a for a in w.get("bootVolumeAttachments", []) if a.get("instanceId") not in ids]
        w["bootVolumes"] = []  # the provider-managed boot volume goes with the instance
else:
    raise SystemExit("unknown op")
json.dump(w, open(w_path, "w"), indent=1, sort_keys=True)
