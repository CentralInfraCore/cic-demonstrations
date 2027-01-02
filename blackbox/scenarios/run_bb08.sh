#!/usr/bin/env bash
# SPDX-License-Identifier: CC-BY-NC-SA-4.0
# BB-08 in its six fresh environments (reads, then one per write fault).   run_bb08.sh <work-dir> <out-dir>
set -uo pipefail
WORK=${1:?}; OUT=${2:?}; HERE=$(cd "$(dirname "$0")" && pwd)
[ ! -e "$OUT" ] || { echo "REFUSED: $OUT exists" >&2; exit 2; }
mkdir -p "$OUT"; rc=0
for c in read w1 w2 w3 w4 w5; do
  bash "$HERE/../env/down.sh" "$WORK" >/dev/null 2>&1
  bash "$HERE/../env/up.sh" "$WORK" "bb08$c" > "$OUT/up-$c.log" 2>&1 || { echo "bb08 $c: environment did not come up" >&2; rc=1; continue; }
  python3 -B "$HERE/bb08_faults.py" "$WORK" "$OUT/$c" "$c" | tee "$OUT/summary-$c.txt" || rc=1
done
bash "$HERE/../env/down.sh" "$WORK" >/dev/null 2>&1
exit $rc
