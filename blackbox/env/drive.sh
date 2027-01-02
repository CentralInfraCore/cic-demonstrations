#!/usr/bin/env bash
# The scenario driver of the black-box run: harness/env/drive.sh, derived at each call with ONE difference: the driver is given the API-conformant
# launch profile (CIC_REAL_INSTANCE_PARAMS, the release builder's own mechanism), so that a create of the instance carries sourceDetails and
# createVnicDetails (finding BB-F3). harness/env/drive.sh itself is not edited (the baselines use it as it is).
#   drive.sh <release-name> <relay-container-suffix> <step> [request-file]      BB_DRIVE_RAW=1: print the driver's unfiltered output
set -euo pipefail
BB=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
HARNESS=$BB/../harness
T=$(mktemp "${TMPDIR:-/tmp}/bb-drive.XXXXXX")
trap 'rm -f "$T"' EXIT
sed -e "s#^\. \"\$(dirname \"\$0\")/_lib.sh\"#. \"$HARNESS/env/_lib.sh\"#" \
    -e "s#-u \"\$(id -u):\$(id -g)\" -e HOME=/tmp \\\\\$#-u \"\$(id -u):\$(id -g)\" -e HOME=/tmp -v \"$BB/profiles/${BB_PROFILE:-instance-launch-bb.json}:/params.json:ro\" -e CIC_REAL_INSTANCE_PARAMS=/params.json \\\\#" \
    "$HARNESS/env/drive.sh" > "$T"
grep -q 'CIC_REAL_INSTANCE_PARAMS=/params.json' "$T" || { echo "REFUSED: the harness driver has changed; re-read env/drive.sh" >&2; exit 2; }
if [ "${BB_DRIVE_RAW:-}" = 1 ]; then sed -i 's#| grep -E .*$##' "$T"; fi
bash "$T" "$@"
