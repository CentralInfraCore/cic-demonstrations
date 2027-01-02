#!/usr/bin/env bash
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
# The whole black-box run: the mock's own tests, then BB-01..BB-09 each in a fresh isolated environment, the offline verification of what was kept,
# the evidence archive with SHA256SUMS, and the report. PASS, FAIL, SKIP and INCOMPLETE are kept apart; nothing is retried and no threshold is changed.
#   run_all.sh <work-dir (after env/setup.sh)> <evidence-dir> [group]
# group: all (default; the evidence dir must not exist) | mock | integration | faults | offline | report. The workflow runs the groups one after the
# other on the same work and evidence directories; "mock" creates the evidence directory, the others add to it.
set -uo pipefail
WORK=$(cd "${1:?work dir}" && pwd); EV=${2:?evidence dir}; GROUP=${3:-all}
case "$GROUP" in all|mock) [ ! -e "$EV" ] || { echo "REFUSED: $EV exists" >&2; exit 2; };; integration|faults|offline|report) [ -d "$EV/status" ] || { echo "REFUSED: $EV has no status directory (run the mock group first)" >&2; exit 2; };; *) echo "unknown group $GROUP" >&2; exit 2;; esac
want() { [ "$GROUP" = all ] || [ "$GROUP" = "$1" ]; }
BB=$(cd "$(dirname "$0")/.." && pwd); mkdir -p "$EV/status"
. "$WORK/PINS.bb.env"
[ -f "$EV/status/start-epoch" ] || date -u +%s > "$EV/status/start-epoch"; T0=$(cat "$EV/status/start-epoch")
stage() { # <name> <command...> : runs one stage, records exit code and duration, never stops the run
  local name=$1; shift; local t=$(date -u +%s)
  echo "== $name"; "$@" > "$EV/status/$name.log" 2>&1; local rc=$?
  printf '{"stage":"%s","exit":%s,"seconds":%s}\n' "$name" "$rc" "$(( $(date -u +%s) - t ))" > "$EV/status/$name.json"; tail -3 "$EV/status/$name.log" | cut -c1-200
  return 0
}
fresh() { bash "$BB/env/down.sh" "$WORK" >/dev/null 2>&1; bash "$BB/env/up.sh" "$WORK" "$1" > "$EV/status/up-$1.log" 2>&1; }
fresh_profile() { bash "$BB/env/down.sh" "$WORK" >/dev/null 2>&1; BB_PROFILE=$1 bash "$BB/env/up.sh" "$WORK" "$2" > "$EV/status/up-$2.log" 2>&1; }
if want mock; then
# 0. the mock's own tests and the pin and contract checks (no Relay needed)
stage 00-mock-tests python3 -B "$BB/bin/run_tests.py" --registry "$REGISTRY_TREE" --sdk-core "$SDK_CORE"
fi
if want integration; then
# 1. BB-01 twice, in two independent environments (same seed): the semantic result must be equal
for r in a b; do
  fresh bb01 && stage "01-observation-$r" python3 -B "$BB/scenarios/bb01_observation.py" "$WORK" "$EV/bb01-$r" --number-style integer
done
# 1b. numbers in the provider's answer (finding BB-F4): the Flex launch profile, whole numbers written 2 and 2.0, and an integer in sourceDetails
fresh_profile instance-launch-flex.json bb01xf && stage 01x-numeric-flex env BB_PROFILE=instance-launch-flex.json python3 -B "$BB/scenarios/bb01x_numeric.py" "$WORK" "$EV/bb01x-flex" flex
fresh bb01xm && stage 01x-numeric-micro python3 -B "$BB/scenarios/bb01x_numeric.py" "$WORK" "$EV/bb01x-micro" micro
# 2. BB-02, BB-04, BB-03 on one adopted world
fresh bb02 && stage 02-04-03-drift-and-execute python3 -B "$BB/scenarios/bb02_04_execute.py" "$WORK" "$EV/bb02-04-03"
# 3. BB-05, BB-06
fresh bb05 && stage 05-06-lifecycle python3 -B "$BB/scenarios/bb05_06_lifecycle.py" "$WORK" "$EV/bb05-06"
# 4. BB-07 history D1-D6 on all three objects, provider-generated identifiers, chained signatures with a throw-away key
fresh bb07 && stage 07-history-three env V0_KINDS=vcn,subnet,instance V0_CHAIN=1 bash "$BB/scenarios/bb07_history/run.sh" "$WORK" "$EV/bb07-three"
python3 -B "$BB/bin/bb07_status.py" "$EV/bb07-three" three > "$EV/bb07-three/result.json" 2>/dev/null
# 4a. the same history on VCN and Subnet only
fresh bb07b && stage 07-history-two env V0_KINDS=vcn,subnet V0_CHAIN=1 bash "$BB/scenarios/bb07_history/run.sh" "$WORK" "$EV/bb07-two"
python3 -B "$BB/bin/bb07_status.py" "$EV/bb07-two" two > "$EV/bb07-two/result.json" 2>/dev/null
# 4a'. negative control: the provider's own settle rule (a subnet is PROVISIONING for two reads) refuses the launch of the instance on it
fresh bb07u && stage 07-history-unsettled env V0_KINDS=vcn,subnet,instance V0_CHAIN=1 BB_SUBNET_SETTLE=2 bash "$BB/scenarios/bb07_history/run.sh" "$WORK" "$EV/bb07-unsettled"
python3 -B "$BB/bin/bb07_status.py" "$EV/bb07-unsettled" unsettled > "$EV/bb07-unsettled/result.json" 2>/dev/null
# 4b. a terminated VCN or Subnet that the provider keeps listed (an assumption of the catalog, measured here as a sensitivity)
fresh bb05s && stage 05s-terminated-listed python3 -B "$BB/scenarios/bb05s_terminated_listed.py" "$WORK" "$EV/bb05s"
bash "$BB/env/down.sh" "$WORK" >/dev/null 2>&1
fi
if want faults; then
# 5. BB-08 in its own fresh environments
stage 08-faults bash "$BB/scenarios/run_bb08.sh" "$WORK" "$EV/bb08"
bash "$BB/env/down.sh" "$WORK" >/dev/null 2>&1
fi
if want offline; then
# 6. BB-09 offline verification of everything kept, no stack running
stage 09a-build-verifiers bash "$BB/bin/build_verifiers.sh" "$WORK"
stage 09-offline-verification python3 -B "$BB/bin/verify_offline.py" "$EV" "$WORK" "$EV/bb09-offline.json"
fi
if want report; then
# 7. the archive meta, the report, the checksums. The exit status is the gate: 0 only when the report has PASS everywhere, 1 when it has FAIL, SKIP or
# INCOMPLETE, 3 when the archive is not publishable (the secret scan did not pass or could not run: no SHA256SUMS is written then).
rc=0
if python3 -B "$BB/bin/archive_meta.py" "$WORK" "$EV" "$T0"; then scan_ok=1; else scan_ok=0; rc=3; echo "REFUSED: the archive is not publishable (secret scan or archive meta failed)" >&2; fi
python3 -B "$BB/bin/report.py" "$EV"; rr=$?
[ "$rr" -eq 0 ] || { [ "$rc" -ne 0 ] || rc=1; }
if [ "$scan_ok" -eq 1 ]; then
  ( cd "$EV" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS ) || rc=3
  echo "evidence: $EV ($(wc -l < "$EV/SHA256SUMS") files)"
fi
echo "exit status of the report group: $rc"
exit "$rc"
fi
