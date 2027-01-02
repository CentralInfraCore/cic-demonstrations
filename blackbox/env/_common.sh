# shellcheck shell=bash
# Shared by the black-box environment scripts.
BB=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
HARNESS=$(cd "$BB/../harness" && pwd)
. "$BB/env/pins.env"
log() { printf '[%s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }
fail() { log "FAILED: $*"; exit 1; }
