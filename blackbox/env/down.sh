#!/usr/bin/env bash
# Takes down what up.sh started: the Relay, the Vault (tokens revoked first), the mock and both networks.
#   down.sh <work-dir>
set -euo pipefail
. "$(dirname "$0")/_common.sh"
WORK=$(cd "${1:?work directory}" && pwd)
export PINS_FILE=$WORK/PINS.bb.env XDG_RUNTIME_DIR=$WORK/xdg
docker rm -f cic-bb-mock >/dev/null 2>&1 || true
docker network rm "$CTL_NET" >/dev/null 2>&1 || true
"$HARNESS/env/down.sh" 2>&1 | tail -1
