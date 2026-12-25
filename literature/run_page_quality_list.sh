#!/usr/bin/env bash
# run_page_quality_list.sh -- check the text of every page in a list, in the order of the list (overnight, on the Mac).
# After run_page_quality.sh (description pages, 23 Dec 2026): the pages nobody has checked. Same method, same output.
# Writes only in OUT. No server, no AntCat, no change to the library. Keeps the Mac awake while it runs.
# Usage: bash literature/run_page_quality_list.sh OUT PAGES.tsv LANGUAGES.tsv [JOBS] [MAX_MINUTES]
# Stopped or out of time: run the same command again; finished pages are kept.
set -euo pipefail
OUT=${1%/}; LIST=$2; LANGS=$3
CORES=$(sysctl -n hw.ncpu 2>/dev/null || nproc); JOBS=${4:-$((CORES > 3 ? CORES - 2 : 1))}; MINUTES=${5:-900}
LIB=${ANTCAT_LIBRARY:-$HOME/antcat/literature}; PY=$LIB/.venv_page_quality/bin/python
HERE=$(cd "$(dirname "$0")" && pwd)
trap 'echo "STOPPED at line $LINENO. Nothing in the library or on AntCat was changed. Paste the lines above."' ERR
mkdir -p "$OUT"
exec > >(tee -a "$OUT/run.log") 2>&1
echo "===== 1 setup: $JOBS pages at a time, at most $MINUTES minutes; $(date)"
for f in "$LIST" "$LANGS" "$LIB/library.sqlite"; do test -s "$f" || { echo "missing: $f"; false; }; done
FREE=$(df -Pk "$OUT" | awk 'NR==2 {print int($4 / 1048576)}')
[ "$FREE" -ge 5 ] || { echo "only $FREE GB free"; false; }
"$PY" -c 'import cv2, numpy'
"$PY" "$HERE/page_quality.py" --self-test
AWAKE=; command -v caffeinate >/dev/null && AWAKE="caffeinate -is"
run() { $AWAKE "$PY" "$HERE/page_quality.py" --library "$LIB" --pages "$LIST" --languages "$LANGS" --jobs "$JOBS" "$@"; }
echo "===== 2 trial of 40 pages"
run --out "$OUT/trial" --limit 40
ERRORS=$(awk -F'\t' 'NR>1 && $5=="error"' "$OUT/trial/pages.tsv" | wc -l | tr -d ' ')
[ "$ERRORS" -le 2 ] || { echo "$ERRORS of the trial pages failed"; false; }
echo "TRIAL OK. The long part starts now; leave the Mac plugged in with the lid open."
echo "===== 3 all pages"
run --out "$OUT" --max-minutes "$MINUTES"
echo "===== RUN FINISHED $(date): $OUT/summary.txt"
