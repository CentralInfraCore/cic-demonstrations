#!/usr/bin/env bash
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
# Reproduces one synthetic v0 baseline from a clean directory: clones the pinned repositories, builds the evaluator and checks its pinned
# digest, warms the Go module cache, starts the isolated demo network and the throw-away Vault, writes the run's own release, runs the
# recorded measurements in the recorded order and compares every log with the recorded one (compare.py).
#
#   reproduce.sh <baseline> [<work-dir>]        baseline: pinned4 | relation4 | relation5 | f04
#
# Needs: git, docker (a daemon the current user can use), python3, openssl, network access to github.com and the registries of the images.
# Nothing here needs a key, a token or a credential; the Vault is a throw-away dev instance and its keys are made for this run.
# Exit status 0 only if every step ran with exit 0 AND every recorded log compares EQUAL.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
BASE=${1:?baseline: pinned4 | relation4 | relation5 | f04}
WORK=${2:-$PWD/cic-repro-$BASE}
CFG=$HERE/baselines/$BASE.env
[ -f "$CFG" ] || { echo "unknown baseline $BASE" >&2; exit 2; }
# shellcheck disable=SC1090
. "$CFG"
# Require all references before cloning sources or starting Docker.
NAMES=(01-three-objects 02-kind-recovery-subnet 03-kind-recovery-instance 04-boot-volume-controls 05-kind-negative 06-recovery 07-lifecycle 08-adoption-lifecycle 09-packages-verify 10-semantic-negative 11-recovery-negative 12-relation-controls 13-recovery-gate)
[ "$BASE" != pinned4 ] || NAMES=(01-three-objects 02-kind-recovery-subnet 03-kind-recovery-instance 04-boot-volume-controls 05-kind-negative 06-recovery 07-lifecycle 08-adoption-lifecycle 09-packages-verify 10-semantic-negative 11-recovery-negative 13-recovery-gate)
for n in "${NAMES[@]}"; do
  ref=$HERE/expected/$BASE/$n.log
  if [ ! -f "$ref" ] || [ ! -r "$ref" ]; then
    echo "REPRODUCTION: INCOMPLETE ($BASE) — missing or unreadable reference: $ref" >&2
    exit 1
  fi
done
for c in git docker python3 openssl sha256sum; do command -v "$c" >/dev/null || { echo "missing: $c" >&2; exit 2; }; done
docker info >/dev/null 2>&1 || { echo "the docker daemon is not usable by this user" >&2; exit 2; }
: "${XDG_RUNTIME_DIR:=/run/user/$(id -u)}"; export XDG_RUNTIME_DIR
[ -d "$XDG_RUNTIME_DIR" ] || { echo "XDG_RUNTIME_DIR ($XDG_RUNTIME_DIR) does not exist" >&2; exit 2; }
# pinned toolchain (the same image digest and flags the baselines were run with)
GO_IMAGE=golang@sha256:18ca4da30c300da23df0aa5a8e4c2bd2d1bffdebdd157069347b9460a121273a
ENGINE_GO_IMAGE=golang@sha256:957952ae74dc010608717144399a59a2c6e82ea03d63be1c7ff6577c5a135f93
VAULT_IMAGE=hashicorp/vault:2.0.3
ENGINE_COMMIT=91c412d
ENGINE_SHA256=16089aba96fd69741b93f014008d6bc97d4646e239fba8c75b3def47f81c9eef
mkdir -p "$WORK"/{src,bin,out,tmp}; WORK=$(cd "$WORK" && pwd)
export CIC_V0_CACHE=$WORK/cache; mkdir -p "$CIC_V0_CACHE"/{gomod,gocache}
log() { printf '[%s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }
fail() { log "FAILED: $*"; exit 1; }

clone_at() {   # <repo> <dir> <commit>
  [ -d "$2/.git" ] || git clone -q "https://github.com/CentralInfraCore/$1.git" "$2"
  git -C "$2" fetch -q origin "$3" 2>/dev/null || true
  git -C "$2" checkout -q --detach "$3" || fail "cannot check out $1 at $3"
  [ "$(git -C "$2" rev-parse HEAD | cut -c1-${#3})" = "$3" ] || fail "$1 is not at $3"
  [ -z "$(git -C "$2" status --porcelain)" ] || fail "$2 is dirty"
}
log "1/7 pinned sources"
clone_at CIC_Relay "$WORK/src/relay" "$RELAY_COMMIT"
clone_at cic-module-oracle-cloud "$WORK/src/oracle" "$ORACLE_MODULE_COMMIT"
clone_at cic-schema-registry "$WORK/src/registry" "$REGISTRY_COMMIT"
clone_at cic-primitive-engine "$WORK/src/engine" "$ENGINE_COMMIT"

log "2/7 evaluator: rebuild from the pinned engine commit and compare its digest"
docker image inspect "$ENGINE_GO_IMAGE" >/dev/null 2>&1 || docker pull -q "$ENGINE_GO_IMAGE" >/dev/null
rm -rf "$WORK/tmp/engine-src"; mkdir -p "$WORK/tmp/engine-src" "$WORK/bin/engine"
git -C "$WORK/src/engine" archive HEAD | tar -x -C "$WORK/tmp/engine-src"
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e GOFLAGS=-buildvcs=false -e GOTOOLCHAIN=local -e CGO_ENABLED=0 -e GOMODCACHE=/tmp/gomod -e GOCACHE=/tmp/gocache \
  -v "$WORK/tmp/engine-src:/e" -v "$WORK/bin/engine:/out" -w /e/go "$ENGINE_GO_IMAGE" go build -trimpath -o /out/cic-primitive-eval ./cmd/cic-primitive-eval
[ "$(sha256sum "$WORK/bin/engine/cic-primitive-eval" | cut -d' ' -f1)" = "$ENGINE_SHA256" ] || fail "the rebuilt evaluator is not the pinned $ENGINE_SHA256"
log "   evaluator sha256 $ENGINE_SHA256 (bit-identical rebuild)"

log "3/7 the executed WASM module artefact"
[ "$(sha256sum "$HERE/artifacts/$WASM_FILE" | cut -d' ' -f1)" = "$WASM_SHA256" ] || fail "artefact $WASM_FILE is not the pinned $WASM_SHA256"
log "   $WASM_FILE sha256 $WASM_SHA256 (the recorded build; TinyGo output is not byte-reproducible, see the baseline document)"

log "4/7 images and the Go module cache (network is used here once; every later Go step runs with no network)"
for img in "$GO_IMAGE" "$VAULT_IMAGE" python:3.11; do docker image inspect "$img" >/dev/null 2>&1 || docker pull -q "$img" >/dev/null; done
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e GOFLAGS=-buildvcs=false -e GOTOOLCHAIN=local -e GOMODCACHE=/go/pkg/mod -e GOCACHE=/gc \
  -v "$CIC_V0_CACHE/gomod:/go/pkg/mod" -v "$CIC_V0_CACHE/gocache:/gc" -v "$WORK/src/relay:/src:ro" -w /src "$GO_IMAGE" go mod download

log "5/7 pins file"
PINS=$WORK/PINS.$BASE.env
cat > "$PINS" <<PINEOF
RELAY_COMMIT=$RELAY_COMMIT
ORACLE_MODULE_COMMIT=$ORACLE_MODULE_COMMIT
REGISTRY_COMMIT=$REGISTRY_COMMIT
REGISTRY_TREE=$WORK/src/registry
GO_IMAGE=$GO_IMAGE
VAULT_IMAGE=$VAULT_IMAGE
DEMO_NET=cic-demo-net
DEMO_SUBNET=198.51.100.0/24
VAULT_IP=198.51.100.2
PROVIDER_IP=198.51.100.10
PROVIDER_HOST=iaas.eu-frankfurt-1.oraclecloud.com
RELAY_TREE=$WORK/src/relay
ORACLE_TREE=$WORK/src/oracle
ORACLE_WASM=$HERE/artifacts/$WASM_FILE
ENGINE_BIN=$WORK/bin/engine/cic-primitive-eval
ENGINE_SHA256=$ENGINE_SHA256
TARGET_JSON=$HERE/scenario/target.json
TARGET_SUBNET_JSON=$HERE/scenario/target-subnet.json
PINEOF
export PINS_FILE=$PINS

log "6/7 isolated network, throw-away Vault, this run's release"
"$HERE/env/vault-up.sh"
"$HERE/env/release.sh" "$BASE"
if [ -n "${RELAY_BINARY_SHA256:-}" ]; then
  GOT=$(cat "$XDG_RUNTIME_DIR/cic-demo/bin/relay.sha256")
  [ "$GOT" = "$RELAY_BINARY_SHA256" ] && log "   relay binary sha256 equals the recorded one" || log "   NOTE: relay binary sha256 $GOT differs from the recorded $RELAY_BINARY_SHA256 (the build is trimpath/CGO-off from the pinned tree; the module cache or builder may differ)"
fi

log "7/7 the recorded measurements, in the recorded order"
RT=$XDG_RUNTIME_DIR/cic-demo; B=$RT/runs/$BASE; mkdir -p "$B"
STEPS=(
  "three-objects.sh $BASE $B/three"
  "kind-recovery.sh $BASE subnet $B/subnet"
  "kind-recovery.sh $BASE instance $B/instance"
  "boot-volume-controls.sh $BASE $B/boot"
  "kind-negative.sh $BASE $B/kneg"
  "recovery.sh $BASE $B/recovery"
  "lifecycle.sh $BASE $B/lifecycle"
  "adoption-lifecycle.sh $BASE $B/adoption"
  "packages-verify.sh $BASE relay $B/packages"
  "semantic-negative.sh $BASE"
)
[ "$BASE" = pinned4 ] || STEPS+=("recovery-negative.sh $BASE" "relation-controls.sh $BASE $B/relation")
[ "$BASE" != pinned4 ] || STEPS+=("recovery-negative.sh $BASE")
STEPS+=("recovery-gate.sh $BASE")
OK=0; BAD=0; : > "$WORK/out/SUMMARY.txt"
cd "$HERE"
for i in "${!STEPS[@]}"; do
  s=${STEPS[$i]}; n=${NAMES[$i]}; L=$WORK/out/$n.log
  read -ra A <<< "$s"; A[0]="measure/${A[0]}"
  { echo "=== $s"; set +e; timeout 1300 "${A[@]}" 2>&1 | cut -c1-300; echo "exit ${PIPESTATUS[0]}"; set -e; } > "$L"
  rc=$(tail -1 "$L" | sed -n 's/^exit //p')
  if [ -d "$HERE/expected/$BASE" ] && [ -f "$HERE/expected/$BASE/$n.log" ]; then
    if python3 -I "$HERE/compare.py" "$HERE/expected/$BASE/$n.log" "$L" > "$WORK/out/$n.compare" 2>&1; then c=EQUAL; else c=DIFFERENT; fi
  else c=NO-RECORDED-LOG; fi
  if [ "$rc" = 0 ] && [ "$c" = EQUAL ]; then OK=$((OK+1)); else BAD=$((BAD+1)); fi
  printf '%-28s exit=%s compare=%s\n' "$n" "$rc" "$c" | tee -a "$WORK/out/SUMMARY.txt"
done
"$HERE/env/down.sh" >/dev/null 2>&1 || true
log "steps ok: $OK, not ok: $BAD (expected $EXPECT_STEPS steps)"
[ "$BAD" = 0 ] && [ "$OK" = "$EXPECT_STEPS" ] && { echo "REPRODUCTION: PASS ($BASE)"; exit 0; }
echo "REPRODUCTION: FAIL ($BASE) — see $WORK/out/"; exit 1
