#!/usr/bin/env bash
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
# Exit 0 only when an evidence directory is positively publishable: the secret scan ran and found nothing (meta/hygiene.json is there and its hit list is
# empty), SHA256SUMS exists, is not empty, and every file it names still has the recorded digest. The absence of one particular error is not enough.
#   publishable.sh <evidence-dir>
set -uo pipefail
EV=${1:?evidence dir}
python3 - "$EV/meta/hygiene.json" <<'PY' || { echo "not publishable: the secret scan left no clean record" >&2; exit 1; }
import json, sys
d = json.load(open(sys.argv[1]))
sys.exit(0 if d.get("secret_pattern_hits") == [] else 1)
PY
[ -s "$EV/SHA256SUMS" ] || { echo "not publishable: no SHA256SUMS" >&2; exit 1; }
( cd "$EV" && sha256sum -c --quiet SHA256SUMS ) || { echo "not publishable: SHA256SUMS does not verify" >&2; exit 1; }
