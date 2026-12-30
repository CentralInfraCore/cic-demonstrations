#!/usr/bin/env bash
# GENERATED from run_d1_d6_real.sh (header and the D5-to-end tail); resumes a real run at D5 after a stop at D5/D6, with the run's own state
# repository and snapshots. No adoption, no owner D1-D4 step is repeated. Same rules: a failure stops the run, no retry.
# SPDX-License-Identifier: AGPL-3.0-or-later
# The REAL-OCI v0 demonstration, D1-D6, driven from the owner's side of the machine. PORTED from run_d1_d6.sh, NOT YET RUN: a real run is
# the owner's act (see docs/v0-real-chain/futtatasi-checklist-v0-d1d6-2026-12-29.md); nothing here is executed by the assistant.
#   run_d1_d6_real.sh <absolute run-dir>        (must not exist)
# Needs: PINS_FILE (the pins of the run), V0_REAL_ENV (the real-chain env directory), the relay stack prepared by the owner (store open, swap
# off, writer token). D1, D3 and D4 are the owner's own writes (owner-v0.sh); the script waits for them at the marked points.
# The Relay's provider writes are not counted here: D1-D5 = 0 and D6 = 3 are shown independently by the OCI audit log (owner-v0.sh audit-writes).
set -uo pipefail
RUN=${1:?absolute run directory}; case "$RUN" in /*) ;; *) echo "REFUSED: the run directory must be absolute" >&2; exit 2;; esac
# a run directory exists only after an interrupted D1 (V0_RESUME=1): it may hold the owner's marks, but no snapshot repository and no release
[ -d "$RUN/iac/.git" ] && [ -s "$RUN/objects-old.json" ] && [ -s "$RUN/adopt.json" ] || { echo "REFUSED: $RUN is not a real run with its state repository" >&2; exit 2; }
ORCH=$(cd "$(dirname "$0")/.." && pwd)
: "${PINS_FILE:?the pins of the run}" "${V0_REAL_ENV:?the real-chain env directory}"
export PINS_FILE V0_REAL_ENV V0_DRIVE_STYLE=real XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
export V0_RELEASE=${V0_RELEASE:-v0d1d6-run}
. "$PINS_FILE"   # REAL, REAL_INSTANCE_PARAMS and the digests of the run
export CIC_REAL_RT   # the release of the run lives there (the executor reads release.json from it)
B=$ORCH/bin; E=$V0_REAL_ENV
mkdir -p "$RUN"/{evidence,out,owner}
IAC=$RUN/iac
say() { printf '%s\n' "$*" | tee -a "$RUN/log.txt"; }
fail() { say "FAILED: $*"; say "STOP: no retry. The relay stays up for inspection; close it by the checklist (token revocation first)."; exit 1; }
field() { python3 -I -c "
import json,sys
l=sys.stdin.read().strip().replace('RESULT ','',1); a=json.loads(l) if l else {}
for p in '$1'.split('.'):
    a=a.get(p) if isinstance(a,dict) else None
print('' if a is None else (json.dumps(a) if isinstance(a,(dict,list)) else a))"; }
drv() { "$E/drive-real.sh" "$V0_RELEASE" "$@" 2>&1 | grep '^RESULT ' | head -1; }
# an owner pause: the script cannot read a terminal when it runs in the background, so it waits for the owner's own step to leave its mark in
# $RUN/owner/owner-steps.log (owner-v0.sh writes it), or for the file $RUN/owner/confirm-<tag> (the owner's touch); 30 minutes at most, then it stops
pause() {
  say ">> OWNER STEP: $1"; say "   (in another terminal: $2)"
  local tag=$3 n=0
  while ! { grep -q -- "$tag" "$RUN/owner/owner-steps.log" 2>/dev/null || [ -e "$RUN/owner/confirm-$tag" ]; }; do
    sleep 5; n=$((n+1)); [ $n -lt 360 ] || fail "the owner step '$tag' did not happen within 30 minutes"
  done
  say "   owner step '$tag' seen"
}

export V0_KINDS=${V0_KINDS:-vcn,subnet,instance}
case "$V0_KINDS" in *instance*) KL="vcn subnet instance"; KR="instance subnet vcn"; NK=three;; *) KL="vcn subnet"; KR="subnet vcn"; NK=two;; esac
LP=$RUN/launch-params.json; [ -s "$LP" ] || fail "no launch-params.json in the run"
snap() { python3 -I "$B/v0_state_snapshot.py" --iac "$IAC" --label "$1" --objects "$2" --launch-params "$LP"; }
sc() { git -C "$IAC" log state --format='%H' --grep="^state: $1 " | head -1; }
S2C=$(sc S2); S3C=$(sc S3); [ -n "$S2C" ] && [ -n "$S3C" ] || fail "the state branch holds no S2 or S3"
S2="{\"label\": \"S2\", \"state_commit\": \"$S2C\"}"; S3="{\"label\": \"S3\", \"state_commit\": \"$S3C\"}"
rm -f "$RUN/owner/confirm-d5"   # the confirmation of D5 is given again for this resumed run
say "== RESUME at D5 (the D1-D4 results of this run are kept: S0-S4 on the state branch)"
say "== D5 Select and promote: S2 (not S3, not the empty state)"
S2C=$(echo "$S2" | field state_commit)
P=$(python3 -I "$B/v0_promote.py" --iac "$IAC" --state-commit "$S2C") || fail "promotion"; say "promote $P"
IC=$(echo "$P" | field intent_commit)
python3 -I "$B/v0_execute_intent.py" --iac "$IAC" --intent-commit "$IC" --out "$RUN/out/dry.json" > "$RUN/out/dry.stdout" 2>&1 || { cat "$RUN/out/dry.stdout" >> "$RUN/log.txt"; fail "the dry run of the intent"; }
cat "$RUN/out/dry.stdout" | tee -a "$RUN/log.txt"
pause "confirm D5: the dry run above sent nothing; the next step is the first Relay write to OCI ($NK creates)" "RUN=$RUN owner-v0.sh audit-writes   # must show 0 writes by the writer so far; then: touch $RUN/owner/confirm-d5" "d5"

say "== D6 Reconstruct: the owner authorises; the Relay creates and binds $KL from the intent"
python3 -I "$B/v0_execute_intent.py" --iac "$IAC" --intent-commit "$IC" --authorise --out "$RUN/out/execute.json" | tee -a "$RUN/log.txt" || { cat "$RUN/out/execute.json" >> "$RUN/log.txt" 2>/dev/null; fail "execution"; }
python3 -I - "$RUN" <<'PY'
import json, sys
run = sys.argv[1]; res = json.load(open(run + "/out/execute.json"))["results"]; old = json.load(open(run + "/objects-old.json"))
new = []
for o, r in zip(old, res):
    n = dict(o); n["resource_id"] = r["object"].split("|", 1)[1]; n["binding_approval"] = r["approval_digest"]
    if o["kind"] == "instance":
        n["relation_proof"] = "create-with-parent-role"
    new.append(n)
json.dump(new, open(run + "/objects-new.json", "w"), indent=1)
PY
S5=$(snap S5 "$RUN/objects-new.json") || fail "snapshot S5"; say "S5 (restored) $S5"
python3 -I "$B/v0_compare.py" --iac "$IAC" --selected "$S2C" --restored "$(echo "$S5" | field state_commit)" --not "$(echo "$S3" | field state_commit)" > "$RUN/out/compare.json"
say "selected-versus-restored: $(python3 -I -c "import json; d=json.load(open('$RUN/out/compare.json')); print(d['verdict'], d['mismatches'], 'differs from S3:', len(d['differs_from']['differences']), 'differences')")"

say "== Offline verification"
"$E/packages-verify-real.sh" "$V0_RELEASE" relay "$RUN/out/packages" > "$RUN/out/packages-verify.log" 2>&1
say "packages: $(cut -f4 "$RUN/out/packages/packages.tsv" | sort | uniq -c | tr '\n' ' ')"
python3 -I "$B/v0_verify_endings.py" "$RUN/out/packages/state" | tee "$RUN/out/endings.json" | tee -a "$RUN/log.txt"
say "state branch: $(git -C "$IAC" log --format='%h %s' state | tr '\n' '|' | cut -c1-600)"
say "intent branch: $(git -C "$IAC" log --format='%h %s' intent | tr '\n' '|' | cut -c1-300)"
say "done: the relay is still up; close it by the checklist (revoke the writer token first)"

