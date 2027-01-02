#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# BB-07: the v0 demonstration D1-D6 (baseline 09 orchestration, unchanged scripts under ../baselines) against the black-box stack: the operator side
# acts on the stateful mock through its provider API (mockctl.py), and every provider write the Relay makes is counted from the provider's own audit.
# Derived from baselines/09-*/orchestration/demo/run_d1_d6.sh; the differences are the provider world and the write counter only.
#   run.sh <work-dir> <run-dir>     (run-dir must not exist; the black-box environment must be up: blackbox/env/up.sh <work-dir> <seed>)
set -uo pipefail
WORK=${1:?work dir}; RUN=${2:?run directory}; [ ! -e "$RUN" ] || { echo "REFUSED: $RUN exists" >&2; exit 2; }
BBS=$(cd "$(dirname "$0")" && pwd); BBDIR=$(cd "$BBS/../.." && pwd); REPO=$(cd "$BBDIR/.." && pwd)
ORCH=$(ls -d "$REPO"/baselines/09-*/orchestration)
export V0_HARNESS=$BBDIR/env/shim   # the orchestration calls $V0_HARNESS/env/drive.sh: the launch-profile driver of the black-box run
HARN=$REPO/harness
export PINS_FILE=$WORK/PINS.bb.env XDG_RUNTIME_DIR=$WORK/xdg CIC_V0_CACHE=$WORK/cache
mc() { python3 -B "$BBS/mockctl.py" "$WORK" "$@"; }
export V0_RELEASE=bb1 V0_TMP=$RUN/tmp
# the kinds of the scenario: V0_KINDS=vcn,subnet runs it on the network objects only (no instance); default all three
export V0_KINDS=${V0_KINDS:-vcn,subnet,instance}
case "$V0_KINDS" in *instance*) KL="vcn subnet instance"; KR="instance subnet vcn"; NK=three;; *) KL="vcn subnet"; KR="subnet vcn"; NK=two;; esac
H=$HARN; B=$ORCH/bin; DRV=$BBDIR/env/drive.sh
. "$H/env/_lib.sh"
mkdir -p "$RUN"/{tmp,evidence,out}; chmod 777 "$RUN/tmp"; : > "$RUN/log.txt"
IAC=$RUN/iac; git init -q -b main "$IAC"
# V0_CHAIN=1: the commits of the state and intent branches carry a chained signature (a synthetic throwaway key; never a Vault key)
if [ "${V0_CHAIN:-}" = vault ]; then
  # the real signer: the developer transit key of the Vault (token file from the environment, never printed); the trust anchor is that key's certificate
  python3 -I -c "
import sys; sys.path.insert(0, sys.argv[1] + '/lib')
from v0chain import VaultSigner, public_key_of_certificate
s = VaultSigner(); open(sys.argv[2], 'w').write(public_key_of_certificate(s.cert_pem) + '\\n')" "$ORCH" "$RUN/chain-trusted-keys.txt" || { echo "vault chain signer" >&2; exit 2; }
  export V0_CHAIN_SIGN=vault
fi
if [ "${V0_CHAIN:-}" = 1 ]; then
  python3 -I -c "
import sys; sys.path.insert(0, sys.argv[1] + '/lib')
from v0chain import LocalTestSigner
s = LocalTestSigner.generate(sys.argv[2]); open(sys.argv[3], 'w').write(s.public_key() + '\n')" "$ORCH" "$RUN/chain-test.key" "$RUN/chain-trusted-keys.txt" || { echo "chain key" >&2; exit 2; }
  export V0_CHAIN_SIGN=test V0_CHAIN_SIGNER_KEY=$RUN/chain-test.key
fi
export V0_RELAY_COMMIT=$(. "$PINS_FILE"; echo "$RELAY_COMMIT")
say() { printf '%s\n' "$*" | tee -a "$RUN/log.txt"; }
fail() { say "FAILED: $*"; rm -f "$RUN/chain-test.key"; mc relay-audit > "$RUN/out/provider-relay-audit.jsonl" 2>&1; BB_DRIVE_RAW=1 "$DRV" "$V0_RELEASE" relay end:instance "$RUN/evidence/end-instance.req.json" > "$RUN/out/drive-raw.out" 2>&1; for c in $(docker ps -a --format '{{.Names}}' | grep '^cic-demo-'); do docker logs "$c" > "$RUN/out/container-$c.log" 2>&1; docker inspect -f '{{.Name}} {{.State.Status}} exit={{.State.ExitCode}} oom={{.State.OOMKilled}}' "$c" >> "$RUN/out/containers.txt" 2>&1; done; "$H/env/down.sh" >/dev/null 2>&1; exit 1; }
field() { python3 -I -c "
import json,sys
l=sys.stdin.read().strip().replace('RESULT ','',1); a=json.loads(l) if l else {}
for p in '$1'.split('.'):
    a=a.get(p) if isinstance(a,dict) else None
print('' if a is None else (json.dumps(a) if isinstance(a,(dict,list)) else a))"; }
drv() { "$DRV" "$V0_RELEASE" relay "$@" 2>&1 | grep '^RESULT ' | head -1; }
writes() { mc writes; }
eval "$(python3 -I -c "import json,sys; i=json.load(open(sys.argv[1]))['ids']; print('VCN=%s SUB=%s INS=%s' % (i['vcn'], i['subnet'], i['instance']))" "$RT/bb-ids.json")"   # the identifiers of the provider the release binds

say "== D1 Bootstrap: the $NK objects exist at the provider before the Relay observes them"
[ -e "$RT/rel/$V0_RELEASE/release.json" ] || fail "the black-box environment is not up (blackbox/env/up.sh)"
SCOPE=$(python3 -I -c "import json; print(json.load(open('$RT/rel/$V0_RELEASE/release.json'))['vcn_scope_id'])")
WK=vcn,subnet,instance; [ "$NK" = two ] && WK=vcn,subnet
mc world $WK > "$RUN/out/world-ids.json" || fail "the operator's objects"
say "provider objects: $(mc objects)"
echo '{"note":"declared launch parameters: none for the synthetic run"}' > "$RUN/launch-params.json"; LP=$RUN/launch-params.json

say "== D2 Observe: $NK owner-signed adoptions, then snapshot S0"
A1=$(env CIC_DEMO_RESOURCE=$VCN "$DRV" "$V0_RELEASE" relay adopt:vcn 2>&1 | grep '^RESULT ' | head -1)
A2=$(env CIC_DEMO_RESOURCE=$SUB "$DRV" "$V0_RELEASE" relay adopt:subnet 2>&1 | grep '^RESULT ' | head -1)
A3=; [ "$NK" = two ] || A3=$(env CIC_DEMO_RESOURCE=$INS CIC_DEMO_EXPECT="cic-ref:$SCOPE:prod-subnet" "$DRV" "$V0_RELEASE" relay adopt:instance 2>&1 | grep '^RESULT ' | head -1)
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

say "== D3 Evolve: three external changes, each observed and versioned (CIC undoes none)"
mc set-tag vcn team net-a;      S1=$(snap S1 "$RUN/objects-old.json") || fail S1; say "S1 (vcn tag team=net-a) $S1"
[ "$(echo "$S1" | field snapshot_digest)" != "$(echo "$S0" | field snapshot_digest)" ] || fail "the change of S1 is not visible in its snapshot"
if [ "$NK" = two ]; then mc set-tag subnet env stage; T2="subnet"; else mc set-tag instance env stage; T2="instance"; fi
S2=$(snap S2 "$RUN/objects-old.json") || fail S2; say "S2 ($T2 tag env=stage) $S2"
[ "$(echo "$S2" | field snapshot_digest)" != "$(echo "$S1" | field snapshot_digest)" ] || fail "the change of S2 is not visible in its snapshot"
mc set-tag vcn team net-b;      S3=$(snap S3 "$RUN/objects-old.json") || fail S3; say "S3 (vcn tag team=net-b) $S3"
[ "$(echo "$S3" | field snapshot_digest)" != "$(echo "$S2" | field snapshot_digest)" ] || fail "the change of S3 is not visible in its snapshot"
for k in $KL; do drv list:$k > "$RUN/evidence/present-$k.line"; [ "$(field http < "$RUN/evidence/present-$k.line")" = 200 ] || fail "list $k"; done
say "provider writes by the Relay through D3: $(writes)"

say "== D4 Delete: $KR removed outside CIC; the Relay records the confirmed absence and ends the bindings"
mc remove $KR > "$RUN/out/remove.log" || fail "the operator removals: $(cat "$RUN/out/remove.log")"
say "provider objects: $(mc objects)"
python3 -I - "$RUN" "$KL" <<'PY'
import json, sys
run = sys.argv[1]; adopt = json.load(open(run + "/adopt.json"))
for k in sys.argv[2].split():
    present = json.loads(open("%s/evidence/present-%s.line" % (run, k)).read().replace("RESULT ", "", 1))["answer"]["evidence_base64"]
    json.dump({"present_evidence_base64": present, "binding_approval_digest": adopt[k]["approval"], "binding_decision_digest": adopt[k]["decision"],
               "resource_id": adopt[k]["resource_id"]}, open("%s/evidence/end-%s.req.json" % (run, k), "w"))
PY
chmod 644 "$RUN"/evidence/*.req.json
# a still-existing object, or a mismatching one, is refused (negative controls); then the endings, dependents first
"$DRV" "$V0_RELEASE" relay end:vcn "$RUN/evidence/end-vcn.req.json" > "$RUN/out/end-vcn.raw" 2>&1
neg=$(grep '^RESULT ' "$RUN/out/end-vcn.raw" | head -1)
say "ending the VCN before its dependents: http=$(echo "$neg" | field http) code=$(echo "$neg" | field answer.end.error.code)"
: > "$RUN/absent.json"; echo "[" > "$RUN/absent.json"; first=1
for k in $KR; do
  r=$("$DRV" "$V0_RELEASE" relay end:$k "$RUN/evidence/end-$k.req.json" 2>&1 | grep '^RESULT ' | head -1)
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
W_D4=$(writes); say "provider writes by the Relay through D4: $W_D4"
[ "$W_D4" = 0 ] || fail "the Relay wrote to the provider before an Approval of a create"

say "== D5 Select and promote: S2 (not S3, not the empty state)"
S2C=$(echo "$S2" | field state_commit)
P=$(python3 -I "$B/v0_promote.py" --iac "$IAC" --state-commit "$S2C") || fail "promotion"; say "promote $P"
IC=$(echo "$P" | field intent_commit)
python3 -I "$B/v0_execute_intent.py" --iac "$IAC" --intent-commit "$IC" --out "$RUN/out/dry.json" | tee -a "$RUN/log.txt"
say "provider writes after the dry run: $(writes)"

# the provider's timing: a created subnet is AVAILABLE when the next dependent step (the launch of the instance) reaches the provider. The mock counts
# settling in reads of the object, the Relay's create does not read it that often, so the default is an immediate settle; BB_SUBNET_SETTLE=2 keeps the
# mock's own rule, and the launch on a subnet that is still PROVISIONING is then refused by the provider (negative control, graded by bb07_status).
mc settle subnet "${BB_SUBNET_SETTLE:-0}" > /dev/null
mc settle vcn "${BB_SUBNET_SETTLE:-0}" > /dev/null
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
say "provider writes by the Relay in total: $(writes) (the creates: $NK)"
python3 -I "$B/v0_compare.py" --iac "$IAC" --selected "$S2C" --restored "$(echo "$S5" | field state_commit)" --not "$(echo "$S3" | field state_commit)" > "$RUN/out/compare.json"; CMP=$?
say "selected-versus-restored: $(python3 -I -c "import json; d=json.load(open('$RUN/out/compare.json')); print(d['verdict'], d['mismatches'], 'differs from S3:', len(d['differs_from']['differences']), 'differences')")"

say "== Offline verification"
"$H/measure/packages-verify.sh" "$V0_RELEASE" relay "$RUN/out/packages" > "$RUN/out/packages-verify.log" 2>&1; PV=$?
say "packages: $(cut -f4 "$RUN/out/packages/packages.tsv" | sort | uniq -c | tr '\n' ' ')"
python3 -I "$B/v0_verify_endings.py" "$RUN/out/packages/state" | tee "$RUN/out/endings.json" | tee -a "$RUN/log.txt"
if [ -n "${V0_CHAIN:-}" ]; then
  say "== Chained signatures of the state and intent branches"
  SH=$(git -C "$IAC" rev-parse state); IH=$(git -C "$IAC" rev-parse intent)
  python3 -I "$B/v0_verify_chain.py" --iac "$IAC" --trusted-key "$RUN/chain-trusted-keys.txt" --expect-head "state=$SH" --expect-head "intent=$IH" > "$RUN/out/chain-verify.json"; CV=$?
  say "chain verification (exit $CV): state $(python3 -I -c "import json; d=json.load(open('$RUN/out/chain-verify.json')); print(d['state']['count'], 'commits, ok=', d['state']['ok'], '| intent', d['intent']['count'], 'commits, ok=', d['intent']['ok'])")"
  # negative control on a copy: the tip of the state branch is rewritten (its message changed, the old signature kept): the verification must fail
  rm -rf "$RUN/out/tamper-iac"; git clone -q --mirror "$IAC" "$RUN/out/tamper-iac" 2>/dev/null
  python3 -I - "$RUN/out/tamper-iac" <<'PY'
import subprocess, sys
r = sys.argv[1]; g = lambda *a: subprocess.run(["git", "-C", r, *a], capture_output=True, text=True, env={"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_NAME": "x", "GIT_AUTHOR_EMAIL": "x@x", "GIT_COMMITTER_NAME": "x", "GIT_COMMITTER_EMAIL": "x@x", "PATH": "/usr/bin:/bin"}).stdout.strip()
tip = g("rev-parse", "refs/heads/state"); tree = g("rev-parse", tip + "^{tree}"); par = g("rev-parse", tip + "^"); msg = g("log", "-1", "--format=%B", tip)
new = g("commit-tree", tree, "-p", par, "-m", msg.replace("state: S5", "state: S5 (edited)", 1))
g("update-ref", "refs/heads/state", new)
PY
  python3 -I "$B/v0_verify_chain.py" --iac "$RUN/out/tamper-iac" --branch state --trusted-key "$RUN/chain-trusted-keys.txt" > "$RUN/out/chain-verify-tampered.json"; CT=$?
  say "tampered copy (the tip's message changed): verification exit $CT (it must be 1)"
  [ "$CV" = 0 ] && [ "$CT" = 1 ] || fail "chain verification: valid=$CV tampered=$CT"
  rm -f "$RUN/chain-test.key"   # a synthetic key was a throwaway
fi
say "state branch: $(git -C "$IAC" log --format='%h %s' state | tr '\n' '|' | cut -c1-600)"
say "intent branch: $(git -C "$IAC" log --format='%h %s' intent | tr '\n' '|' | cut -c1-300)"
mc live-ids > "$RUN/out/final-ids.json" 2>/dev/null; mc keep "$RUN" > /dev/null 2>&1; mc relay-audit > "$RUN/out/provider-relay-audit.jsonl" 2>&1
say "done"
