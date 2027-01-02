#!/usr/bin/env bash
# Prepares a work directory: the pinned sources, the evaluator, the WASM module built from the pinned module source, the images, the Go
# module cache, and the pins file the harness environment scripts read. It needs the network (clones, image pulls, Go modules); every
# later step runs without it.
#   setup.sh <work-dir>
set -euo pipefail
. "$(dirname "$0")/_common.sh"
WORK=${1:?work directory}; mkdir -p "$WORK"/{src,bin,out,tmp,artifacts}; WORK=$(cd "$WORK" && pwd)
export CIC_V0_CACHE=$WORK/cache; mkdir -p "$CIC_V0_CACHE"/{gomod,gocache,tinygo}
clone_at() {   # <repo> <dir> <commit>
  [ -d "$2/.git" ] || git clone -q --filter=blob:none "https://github.com/CentralInfraCore/$1.git" "$2"
  git -C "$2" fetch -q origin "$3" 2>/dev/null || true
  git -C "$2" checkout -q --detach "$3" || fail "cannot check out $1 at $3"
  [ "$(git -C "$2" rev-parse HEAD)" = "$3" ] || fail "$1 is not at $3"
  [ -z "$(git -C "$2" status --porcelain)" ] || fail "$2 is dirty"
}
log "1/5 pinned sources"
clone_at CIC_Relay "$WORK/src/relay" "$RELAY_COMMIT"
clone_at cic-module-oracle-cloud "$WORK/src/oracle" "$ORACLE_MODULE_COMMIT"
clone_at cic-schema-registry "$WORK/src/registry" "$REGISTRY_COMMIT"
clone_at cic-primitive-engine "$WORK/src/engine" "$ENGINE_COMMIT"
log "2/5 images"
for img in "$GO_IMAGE" "$ENGINE_GO_IMAGE" "$VAULT_IMAGE" "$PY_IMAGE" "$TINYGO_IMAGE"; do docker image inspect "$img" >/dev/null 2>&1 || docker pull -q "$img" >/dev/null; done
log "3/5 evaluator: rebuild from the pinned engine commit and compare its digest"
rm -rf "$WORK/tmp/engine-src"; mkdir -p "$WORK/tmp/engine-src" "$WORK/bin/engine"
git -C "$WORK/src/engine" archive HEAD | tar -x -C "$WORK/tmp/engine-src"
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e GOFLAGS=-buildvcs=false -e GOTOOLCHAIN=local -e CGO_ENABLED=0 -e GOMODCACHE=/tmp/gomod -e GOCACHE=/tmp/gocache \
  -v "$WORK/tmp/engine-src:/e" -v "$WORK/bin/engine:/out" -w /e/go "$ENGINE_GO_IMAGE" go build -trimpath -o /out/cic-primitive-eval ./cmd/cic-primitive-eval
[ "$(sha256sum "$WORK/bin/engine/cic-primitive-eval" | cut -d' ' -f1)" = "$ENGINE_SHA256" ] || fail "the rebuilt evaluator is not the pinned $ENGINE_SHA256"
log "4/5 WASM module from the pinned module source (TinyGo; the output is not byte-reproducible, so the artifact is pinned by the digest of this build)"
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e GOFLAGS=-buildvcs=false -e GOMODCACHE=/c/gomod -e GOCACHE=/c/gocache -e TINYGOCACHE=/c/tinygo \
  -v "$CIC_V0_CACHE:/c" -v "$WORK/src/oracle:/src:ro" -v "$WORK/artifacts:/out" -w /src/module "$TINYGO_IMAGE" tinygo build -o /out/oracle-module.wasm -target wasip1 -scheduler=none .
WASM_SHA=$(sha256sum "$WORK/artifacts/oracle-module.wasm" | cut -d' ' -f1)
TG=$(docker run --rm "$TINYGO_IMAGE" tinygo version)
python3 -I -c "
import json,sys
json.dump({'module_repository':'CentralInfraCore/cic-module-oracle-cloud','module_commit':sys.argv[1],'builder_image':sys.argv[2],'tinygo':sys.argv[3],
 'command':'tinygo build -target wasip1 -scheduler=none (cwd module/)','artifact':'oracle-module.wasm','sha256':sys.argv[4],'bytes':int(sys.argv[5]),
 'reproducible_bytes':False,'note':'TinyGo output embeds build state; a rebuild gives another raw digest. The artifact of a run is pinned by this digest.'},
 open(sys.argv[6],'w'),indent=1,sort_keys=True)" "$ORACLE_MODULE_COMMIT" "$TINYGO_IMAGE" "$TG" "$WASM_SHA" "$(stat -c %s "$WORK/artifacts/oracle-module.wasm")" "$WORK/artifacts/wasm-build.json"
log "   oracle-module.wasm sha256 $WASM_SHA"
log "5/6 the OCI SDK module at the pinned version (the API contract check reads its source; nothing of it runs)"
mkdir -p "$WORK/src/sdk-mod"
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e GOFLAGS=-buildvcs=false -e GOTOOLCHAIN=local -e GOMODCACHE=/m -e GOCACHE=/gc -e GOPATH=/tmp/gp \
  -v "$WORK/src/sdk-mod:/m" -v "$CIC_V0_CACHE/gocache:/gc" -w /tmp "$GO_IMAGE" sh -c 'mkdir -p /tmp/x && cd /tmp/x && go mod init bbsdk >/dev/null 2>&1 && go mod download github.com/oracle/oci-go-sdk/v65@v65.121.0'
SDK_CORE=$(ls -d "$WORK"/src/sdk-mod/github.com/oracle/oci-go-sdk/v65@v65.121.0/core)
log "   SDK core $SDK_CORE"
log "6/6 Go module cache and the pins file"
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e GOFLAGS=-buildvcs=false -e GOTOOLCHAIN=local -e GOMODCACHE=/go/pkg/mod -e GOCACHE=/gc \
  -v "$CIC_V0_CACHE/gomod:/go/pkg/mod" -v "$CIC_V0_CACHE/gocache:/gc" -v "$WORK/src/relay:/src:ro" -w /src "$GO_IMAGE" go mod download
PINS=$WORK/PINS.bb.env
{
  grep -v '^#' "$BB/env/pins.env"
  echo "REGISTRY_TREE=$WORK/src/registry"
  echo "RELAY_TREE=$WORK/src/relay"
  echo "ORACLE_TREE=$WORK/src/oracle"
  echo "ORACLE_WASM=$WORK/artifacts/oracle-module.wasm"
  echo "ENGINE_BIN=$WORK/bin/engine/cic-primitive-eval"
  echo "TARGET_JSON=$HARNESS/scenario/target.json"
  echo "TARGET_SUBNET_JSON=$HARNESS/scenario/target-subnet.json"
  echo "SDK_CORE=$SDK_CORE"
} > "$PINS"
log "pins file $PINS"
