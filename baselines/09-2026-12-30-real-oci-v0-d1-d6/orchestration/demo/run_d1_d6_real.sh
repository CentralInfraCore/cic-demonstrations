#!/usr/bin/env bash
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
[ ! -e "$RUN" ] || { [ "${V0_RESUME:-}" = 1 ] && [ ! -e "$RUN/iac" ] && [ ! -e "$RUN/evidence" ] || { echo "REFUSED: $RUN exists" >&2; exit 2; }; }
ORCH=$(cd "$(dirname "$0")/.." && pwd)
: "${PINS_FILE:?the pins of the run}" "${V0_REAL_ENV:?the real-chain env directory}"
export PINS_FILE V0_REAL_ENV V0_DRIVE_STYLE=real XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
export V0_RELEASE=${V0_RELEASE:-v0d1d6-run}
. "$PINS_FILE"   # REAL, REAL_INSTANCE_PARAMS and the digests of the run
export CIC_REAL_RT   # the release of the run lives there (the executor reads release.json from it)
B=$ORCH/bin; E=$V0_REAL_ENV
mkdir -p "$RUN"/{evidence,out,owner}; : > "$RUN/log.txt"
IAC=$RUN/iac; git init -q -b main "$IAC"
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
say "== D1 Bootstrap (owner): the $NK objects exist at OCI before the Relay observes them"
[ -s "$RUN/owner/ocids.env" ] || pause "create VCN, Subnet, Instance" "RUN=$RUN owner-v0.sh d1" "D1 done"
[ -s "$RUN/owner/ocids.env" ] || fail "no $RUN/owner/ocids.env: the owner's D1 step did not record the OCIDs"
. "$RUN/owner/ocids.env"; : "${VCN:?}" "${SUB:?}" "${SCOPE:?}"; [ "$NK" = two ] || : "${INS:?}"
# the release binds the identifiers of the adopted subnet and instance exactly (the host-sign policy refuses an identifier it does not bind)
export CIC_DEMO_ADOPT_INSTANCE_ID=$INS CIC_DEMO_ADOPT_SUBNET_ID=$SUB
# the target of the VCN is the earlier target with the OCID of the VCN of this run (nothing else changes); its digest and the one-field diff are recorded
python3 -I - "$RUN" "$VCN" "$REAL/target-vcn-writer.json" <<'PY' || fail "target"
import json, sys
run, vcn, base = sys.argv[1:]
t = json.load(open(base)); old = t["resource_id"]; t["resource_id"] = vcn
open(run + "/target-vcn-v0.json", "w").write(json.dumps(t, indent=1, sort_keys=True) + "\n")
print("target: only resource_id changed (%s... -> %s...)" % (old[:30], vcn[:30]))
PY
sha256sum "$RUN/target-vcn-v0.json" | tee -a "$RUN/log.txt"
export CIC_REAL_TARGET_VCN=$RUN/target-vcn-v0.json
"$E/release-real.sh" "$V0_RELEASE" > "$RUN/out/release.log" 2>&1 || fail "release: $(tail -3 "$RUN/out/release.log")"
"$E/relay-up-real.sh" "$V0_RELEASE" write > "$RUN/out/relay-up.log" 2>&1 || fail "relay-up: $(tail -3 "$RUN/out/relay-up.log")"
grep -q . "$RUN/out/relay-up.log" && say "relay up; admission lines: $(grep -c admitted "$RUN/out/relay-up.log")"
LPF=$REAL_INSTANCE_PARAMS
if [ "$NK" = two ]; then echo '{"note":"the scenario holds no instance: no launch parameters"}' > "$RUN/launch-params.json"; LPF=$RUN/launch-params.json
else python3 -I -c "import json,sys; json.dump({'launch_parameters_file': sys.argv[1], 'sha256': sys.argv[2]}, open(sys.argv[3], 'w'))" "$(basename "$LPF")" "$(sha256sum "$LPF" | cut -d' ' -f1)" "$RUN/launch-params.json"; fi
[ "$NK" = two ] || [ "$(sha256sum "$LPF" | cut -d' ' -f1)" = "$REAL_INSTANCE_PARAMS_SHA256" ] || fail "the launch parameter file is not the pinned one"
LP=$LPF

say "== D2 Observe: $NK owner-signed adoptions, then snapshot S0"
A1=$(env CIC_DEMO_RESOURCE=$VCN "$E/drive-real.sh" "$V0_RELEASE" adopt:vcn 2>&1 | grep '^RESULT ' | head -1)
A2=$(env CIC_DEMO_RESOURCE=$SUB "$E/drive-real.sh" "$V0_RELEASE" adopt:subnet 2>&1 | grep '^RESULT ' | head -1)
A3=; [ "$NK" = two ] || A3=$(env CIC_DEMO_RESOURCE=$INS CIC_DEMO_EXPECT="cic-ref:$SCOPE:prod-subnet" "$E/drive-real.sh" "$V0_RELEASE" adopt:instance 2>&1 | grep '^RESULT ' | head -1)
for n in $([ "$NK" = two ] && echo "1 2" || echo "1 2 3"); do eval "x=\$A$n"; [ "$(echo "$x" | field http)" = 200 ] || fail "adoption $n: ${x:0:300}"; done
python3 -I - "$RUN" "$VCN" "$SUB" "$INS" "$A1" "$A2" "$A3" "$NK" <<'PY'
import json, sys
run, vcn, sub, ins, a1, a2, a3, nk = sys.argv[1:]
def ap(a): d = json.loads(a.replace("RESULT ", "", 1)); return d["answer"]["approval_digest"], d["answer"]["adopt"]["decision_digest"]
objs = [{"role": "prod-vcn", "kind": "vcn", "resource_id": vcn, "parent_role": None}, {"role": "prod-subnet", "kind": "subnet", "resource_id": sub, "parent_role": "prod-vcn"},
        {"role": "prod-instance", "kind": "instance", "resource_id": ins, "parent_role": "prod-subnet"}]
if nk == "two":
    objs = objs[:2]
adopt = {}
for o, a in zip(objs, (a1, a2, a3)):
    o["binding_approval"], dec = ap(a); adopt[o["kind"]] = {"approval": o["binding_approval"], "decision": dec, "resource_id": o["resource_id"]}
json.dump(objs, open(run + "/objects-old.json", "w"), indent=1); json.dump(adopt, open(run + "/adopt.json", "w"), indent=1)
PY
snap() { python3 -I "$B/v0_state_snapshot.py" --iac "$IAC" --label "$1" --objects "$2" --launch-params "$LP"; }
S0=$(snap S0 "$RUN/objects-old.json") || fail "snapshot S0"; say "S0 $S0"

say "== D3 Evolve (owner): three external changes, each observed and versioned (CIC undoes none)"
pause "VCN tag team=net-a" "RUN=$RUN owner-v0.sh d3a" "D3a:"
S1=$(snap S1 "$RUN/objects-old.json") || fail S1; say "S1 (vcn tag team=net-a) $S1"
[ "$(echo "$S1" | field snapshot_digest)" != "$(echo "$S0" | field snapshot_digest)" ] || fail "the change of S1 is not visible in its snapshot"
T2=instance; [ "$NK" = two ] && T2=subnet
pause "$T2 tag env=stage" "RUN=$RUN owner-v0.sh d3b" "D3b:"
S2=$(snap S2 "$RUN/objects-old.json") || fail S2; say "S2 ($T2 tag env=stage) $S2"
[ "$(echo "$S2" | field snapshot_digest)" != "$(echo "$S1" | field snapshot_digest)" ] || fail "the change of S2 is not visible in its snapshot"
pause "VCN tag team=net-b" "RUN=$RUN owner-v0.sh d3c" "D3c:"
S3=$(snap S3 "$RUN/objects-old.json") || fail S3; say "S3 (vcn tag team=net-b) $S3"
[ "$(echo "$S3" | field snapshot_digest)" != "$(echo "$S2" | field snapshot_digest)" ] || fail "the change of S3 is not visible in its snapshot"
for k in $KL; do drv list:$k > "$RUN/evidence/present-$k.line"; [ "$(field http < "$RUN/evidence/present-$k.line")" = 200 ] || fail "list $k"; done

say "== D4 Delete (owner): $KR removed outside CIC; the Relay records the confirmed absence and ends the bindings"
pause "delete $KR (owner credentials)" "RUN=$RUN owner-v0.sh d4" "D4 done"
python3 -I - "$RUN" "$KL" <<'PY'
import json, sys
run = sys.argv[1]; adopt = json.load(open(run + "/adopt.json"))
for k in sys.argv[2].split():
    present = json.loads(open("%s/evidence/present-%s.line" % (run, k)).read().replace("RESULT ", "", 1))["answer"]["evidence_base64"]
    json.dump({"present_evidence_base64": present, "binding_approval_digest": adopt[k]["approval"], "binding_decision_digest": adopt[k]["decision"],
               "resource_id": adopt[k]["resource_id"]}, open("%s/evidence/end-%s.req.json" % (run, k), "w"))
PY
chmod 644 "$RUN"/evidence/*.req.json
"$E/drive-real.sh" "$V0_RELEASE" end:vcn "$RUN/evidence/end-vcn.req.json" > "$RUN/out/end-vcn.raw" 2>&1
neg=$(grep '^RESULT ' "$RUN/out/end-vcn.raw" | head -1)
say "ending the VCN before its dependents: http=$(echo "$neg" | field http) code=$(echo "$neg" | field answer.end.error.code)"
echo "[" > "$RUN/absent.json"; first=1
for k in $KR; do
  r=$("$E/drive-real.sh" "$V0_RELEASE" end:$k "$RUN/evidence/end-$k.req.json" 2>&1 | grep '^RESULT ' | head -1)
  [ "$(echo "$r" | field http)" = 200 ] && [ "$(echo "$r" | field answer.end.state)" = ENDED ] || fail "ending $k: ${r:0:300}"
  [ $first = 1 ] || echo "," >> "$RUN/absent.json"; first=0
  python3 -I -c "
import json,sys
d=json.loads(sys.argv[1].replace('RESULT ','',1))['answer']
print(json.dumps({'role':{'vcn':'prod-vcn','subnet':'prod-subnet','instance':'prod-instance'}['$k'],'kind':'$k','end_approval':d['approval_digest'],'evidence_digest':d['evidence_digest']}))" "$r" >> "$RUN/absent.json"
  say "ended $k: $(echo "$r" | field answer.approval_digest | cut -c1-19)"
done
echo "]" >> "$RUN/absent.json"
S4=$(python3 -I "$B/v0_state_snapshot.py" --iac "$IAC" --label S4 --absent "$RUN/absent.json" --launch-params "$LP") || fail "snapshot S4"; say "S4 (confirmed absence) $S4"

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
