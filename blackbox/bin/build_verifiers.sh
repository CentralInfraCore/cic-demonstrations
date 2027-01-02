#!/usr/bin/env bash
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
# Builds the two existing offline verifiers (m5verify, o1verify) from the pinned Relay tree, the way the harness builds them, into <work>/bin/verifiers,
# so that the offline stage needs no running stack.   build_verifiers.sh <work-dir>
set -euo pipefail
WORK=$(cd "${1:?work dir}" && pwd); . "$WORK/PINS.bb.env"
mkdir -p "$WORK/bin/verifiers"
for t in m5verify o1verify; do
  [ -x "$WORK/bin/verifiers/$t" ] || docker run --rm -i --network none --log-driver none -u "$(id -u):$(id -g)" -e HOME=/tmp -e GOFLAGS=-buildvcs=false -e GOTOOLCHAIN=local -e CGO_ENABLED=0 -e GOPROXY=off -e GOCACHE=/gc \
    -v "$WORK/cache/gomod:/go/pkg/mod:ro" -v "$WORK/cache/gocache:/gc" -v "$RELAY_TREE:/src:ro" -v "$WORK/bin/verifiers:/out" -w /src "$GO_IMAGE" go build -trimpath -o "/out/$t" "./cmd/$t" </dev/null
done
sha256sum "$WORK/bin/verifiers/"* | sed "s#$WORK/##"
