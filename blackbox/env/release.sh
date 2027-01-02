#!/usr/bin/env bash
# The black-box run's release. Same steps as harness/env/release.sh (unchanged, used by the baselines), with three differences, all on the side of
# the harness and none in a production component:
#   1. the identifiers of the adopted objects come from the provider (predict_ids.py), bound through the release builder's own mechanism
#      (CIC_DEMO_ADOPT_INSTANCE_ID / CIC_DEMO_ADOPT_SUBNET_ID and the targets' resource_id), not from the demonstration's fixed ones (BB-F1);
#   2. the instance is launched with an API-conformant launch profile through the builder's own CIC_REAL_INSTANCE_PARAMS mechanism (BB-F3);
#   3. the synthetic signers' authorisation window is the validity of the synthetic certificates (demo_kind_vectors_window.py, BB-F2).
#   release.sh <name> <ids.json from predict_ids.py>
set -euo pipefail
. "$(dirname "$0")/_common.sh"
. "$HARNESS/env/_lib.sh"
NAME=${1:?a name for this release directory}; IDS=${2:?ids.json}
eval "RELAY_TREE=$RELAY_TREE; ORACLE_TREE=$ORACLE_TREE; ORACLE_WASM=$ORACLE_WASM; ENGINE_BIN=$ENGINE_BIN; TARGET_JSON=$TARGET_JSON; TARGET_SUBNET_JSON=$TARGET_SUBNET_JSON; REGISTRY_TREE=$REGISTRY_TREE"
[ "$(sha256sum "$ENGINE_BIN" | cut -d" " -f1)" = "$ENGINE_SHA256" ] || { echo "REFUSED: the evaluator binary is not the pinned one" >&2; exit 2; }
for t in "$RELAY_TREE:$RELAY_COMMIT" "$ORACLE_TREE:$ORACLE_MODULE_COMMIT"; do
  d=${t%%:*}; want=${t##*:}
  [ "$(git -C "$d" rev-parse HEAD | cut -c1-${#want})" = "$want" ] || { echo "REFUSED: $d is not at the pinned commit $want" >&2; exit 2; }
  [ -z "$(git -C "$d" status --porcelain)" ] || { echo "REFUSED: $d has local changes" >&2; exit 2; }
done
mkdir -p "$RT/bin" "$RT/rel" "$RT/tpl" "$RT/vec" "$RT/bbin"
PARAMS=$BB/profiles/${BB_PROFILE:-instance-launch-bb.json}   # the launch profile of this release (the numeric scenario builds one with a Flex shape)
GO=(docker run --rm -i --network none --log-driver none -u "$(id -u):$(id -g)" -e HOME=/tmp -e GOFLAGS=-buildvcs=false -e GOTOOLCHAIN=local -e CGO_ENABLED=0 -e GOPROXY=off -e GOCACHE=/gc
  -v "${CIC_V0_CACHE:-$HOME/.cache/cic-v0}/gomod:/go/pkg/mod:ro" -v "${CIC_V0_CACHE:-$HOME/.cache/cic-v0}/gocache:/gc" -v "$RELAY_TREE:/src:ro" -w /src)
if [ ! -x "$RT/bin/relay" ]; then
  "${GO[@]}" -v "$RT/bin:/out" "$GO_IMAGE" go build -trimpath -o /out/relay ./cmd/relay </dev/null
  sha256sum "$RT/bin/relay" | cut -d' ' -f1 > "$RT/bin/relay.sha256"
fi
# the exported configuration template depends on the launch profile: it is written per profile, not shared with the fixed-identifier runs
TPL=$RT/tpl-bb-$(sha256sum "$PARAMS" | cut -c1-12)
if [ ! -f "$TPL/export-manifest.json" ]; then
  mkdir -p "$TPL"
  "${GO[@]}" -v "$ORACLE_TREE:/m:ro" -v "$ORACLE_WASM:/w.wasm:ro" -v "$TPL:/exp" -v "$PARAMS:/params.json:ro" -e CIC_REAL_INSTANCE_PARAMS=/params.json \
    -e CIC_ORACLE_MODULE=/m -e CIC_ORACLE_WASM=/w.wasm -e CIC_DEMO_EXPORT_DIR=/exp "$GO_IMAGE" go test -count=1 -run TestExportDemoConfiguration ./cmd/relay/ </dev/null | grep -v level=
fi
[ ! -e "$RT/rel/$NAME" ] || { echo "REFUSED: $RT/rel/$NAME exists" >&2; exit 2; }
# the targets: the demonstration's own files with ONLY resource_id replaced by the provider's identifier
python3 -I - "$IDS" "$TARGET_JSON" "$TARGET_SUBNET_JSON" "$(dirname "$TARGET_SUBNET_JSON")/target-instance.json" "$RT/bbin/$NAME" <<'PY'
import json, sys
ids, vcn, sub, ins, out = sys.argv[1:]
want = json.load(open(ids))["ids"]
for kind, src in (("vcn", vcn), ("subnet", sub), ("instance", ins)):
    t = json.load(open(src)); old = t["resource_id"]; t["resource_id"] = want[kind]
    open("%s-%s.json" % (out, kind), "w").write(json.dumps(t, sort_keys=True) + "\n")
    print("target %s: only resource_id changed (%s -> %s)" % (kind, old[-16:], want[kind][-16:]))
PY
rm -f "${RT:?}/vec/$NAME.json"
python3 -I -B "$BB/env/demo_kind_vectors_window.py" "$RELAY_TREE" "$RT/bbin/$NAME-vcn.json" "$RT/bbin/$NAME-subnet.json" "$REGISTRY_TREE" "$REGISTRY_COMMIT" "$RT/vec/$NAME.json" "$RT/bbin/$NAME-instance.json" >/dev/null
INS=$(python3 -I -c "import json,sys;print(json.load(open(sys.argv[1]))['ids']['instance'])" "$IDS"); SUB=$(python3 -I -c "import json,sys;print(json.load(open(sys.argv[1]))['ids']['subnet'])" "$IDS")
"${GO[@]}" -v "$ORACLE_TREE:/m:ro" -v "$ORACLE_WASM:/w.wasm:ro" -v "$ENGINE_BIN:/e:ro" -v "$RT/vec/$NAME.json:/v.json:ro" -v "$TPL:/tpl:ro" -v "$RT/rel:/out" -v "$PARAMS:/params.json:ro" \
  -e CIC_REAL_INSTANCE_PARAMS=/params.json -e CIC_ORACLE_MODULE=/m -e CIC_ORACLE_WASM=/w.wasm -e CIC_DEMO_ENGINE_BIN=/e -e CIC_M1_VECTORS=/v.json -e CIC_DEMO_TEMPLATE_DIR=/tpl -e CIC_DEMO_MOUNT=/demo \
  -e "CIC_DEMO_RELEASE_OUT=/out/$NAME" -e "CIC_DEMO_ADOPT_INSTANCE_ID=$INS" -e "CIC_DEMO_ADOPT_SUBNET_ID=$SUB" "$GO_IMAGE" go test -count=1 -run TestDemoWriteRelease ./cmd/relay/ </dev/null | grep -v level=
echo "release $RT/rel/$NAME written; relay binary sha256 $(cat "$RT/bin/relay.sha256")"
