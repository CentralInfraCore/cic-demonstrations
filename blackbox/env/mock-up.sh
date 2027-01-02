#!/usr/bin/env bash
# Starts the provider mock on the isolated provider network. The OCI API listens only on the provider address (TLS, the endpoint
# certificate of this run's release); the control interface listens only on the control network, which the Relay is not attached to.
#   mock-up.sh <release-name> [seed]
set -euo pipefail
. "$(dirname "$0")/_common.sh"
. "$HARNESS/env/_lib.sh"
REL=$RT/rel/${1:?release name}; SEED=${2:-bb}
docker rm -f cic-bb-mock >/dev/null 2>&1 || true
docker network inspect "$CTL_NET" >/dev/null 2>&1 || docker network create --internal --subnet "$CTL_SUBNET" "$CTL_NET" >/dev/null
umask 077
openssl rand -hex 24 > "$RT/bb-ctl-token"
rm -rf "$RT/bb-state"; mkdir -p "$RT/bb-state"; chmod 700 "$RT/bb-state"
docker create --name cic-bb-mock --network "$DEMO_NET" --ip "$PROVIDER_IP" --log-driver json-file --read-only --tmpfs /tmp -u "$(id -u):$(id -g)" \
  -e HOME=/tmp -v "$BB/mock:/mock:ro" -v "$BB/catalog:/catalog:ro" -v "$REL/stub:/stub:ro" -v "$RT/bb-state:/state" -v "$RT/bb-ctl-token:/token:ro" \
  "$PY_IMAGE" python3 -I -B /mock/run.py --catalog /catalog/resources.json --state-dir /state --ctl-token-file /token --seed "$SEED" \
  --api "$PROVIDER_IP:443" --tls-cert /stub/server.pem --tls-key /stub/server.pem --ctl "$CTL_IP:$CTL_PORT" --expected-host "$PROVIDER_HOST" >/dev/null
docker network connect --ip "$CTL_IP" "$CTL_NET" cic-bb-mock
docker start cic-bb-mock >/dev/null
for _ in $(seq 1 40); do
  curl -s -o /dev/null -m 1 -H "x-ctl-token: $(cat "$RT/bb-ctl-token")" "http://$CTL_IP:$CTL_PORT/ctl/health" && break; sleep 0.5
done
curl -s -m 2 -H "x-ctl-token: $(cat "$RT/bb-ctl-token")" "http://$CTL_IP:$CTL_PORT/ctl/health" | head -c 300; echo
echo "mock up: OCI API $PROVIDER_IP:443 (TLS, host $PROVIDER_HOST), control $CTL_IP:$CTL_PORT (network $CTL_NET); state $RT/bb-state"
