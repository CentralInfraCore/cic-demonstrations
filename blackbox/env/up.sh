#!/usr/bin/env bash
# The isolated black-box environment: provider network, throw-away Vault, this run's release, the provider mock, the Relay.
#   up.sh <work-dir> [seed]        (setup.sh has been run on the work directory)
set -euo pipefail
. "$(dirname "$0")/_common.sh"
WORK=$(cd "${1:?work directory}" && pwd); SEED=${2:-bb}
export PINS_FILE=$WORK/PINS.bb.env XDG_RUNTIME_DIR=$WORK/xdg CIC_V0_CACHE=$WORK/cache
mkdir -p "$XDG_RUNTIME_DIR"; chmod 700 "$XDG_RUNTIME_DIR"
[ -f "$PINS_FILE" ] || fail "no pins file; run setup.sh first"
REL=bb1
log "network and throw-away Vault"
"$HARNESS/env/vault-up.sh" >/dev/null
log "the provider's identifiers of the operator's world (same seed, same creation order)"
mkdir -p "$WORK/out"; RT0=$XDG_RUNTIME_DIR/cic-demo; mkdir -p "$RT0"
python3 -I -B "$BB/bin/predict_ids.py" "$SEED" "$RT0/bb-ids.json" > "$WORK/out/predict.log" 2>&1 || { cat "$WORK/out/predict.log"; fail "predict ids"; }
cat "$WORK/out/predict.log" | cut -c1-200
log "this run's release (PKI, module install, trust inputs, keys; identifiers of the provider; API-conformant launch profile)"
"$BB/env/release.sh" "$REL" "$RT0/bb-ids.json" > "$WORK/out/release.log" 2>&1 || { tail -20 "$WORK/out/release.log"; fail "release"; }
tail -1 "$WORK/out/release.log"
log "provider mock"
"$BB/env/mock-up.sh" "$REL" "$SEED"
log "the Relay"
"$HARNESS/env/relay-up.sh" "$REL" relay > "$WORK/out/relay-up.log" 2>&1 || { tail -20 "$WORK/out/relay-up.log"; fail "relay"; }
tail -6 "$WORK/out/relay-up.log"
