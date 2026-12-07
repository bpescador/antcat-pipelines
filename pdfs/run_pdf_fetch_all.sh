#!/bin/bash
# run_pdf_fetch_all.sh -- fetch a long list of reference PDFs from AntCat in parts, so a dropped connection
# costs one part, not the run, and a rerun goes on where it stopped.
#
# Why (Brian, 7 Dec 2026): the library should hold every PDF AntCat holds, so the papers are there before they
# are needed. 8,749 references in one stream over a slow line would start again from nothing if it dropped.
#
# Usage (Mac):
#   caffeinate -i bash run_pdf_fetch_all.sh IDS.txt TAG [PER_PART]
#     IDS.txt   AntCat reference ids (spaces, commas or new lines)
#     TAG       short name, letters, digits and _ ; PDFs land in ~/antcat/literature/incoming/TAG
#     PER_PART  ids per part (default 250)
#   MAX_MINUTES=60 in the environment: no new part is started after that many minutes (a slow line, a test hour);
#   the same command later goes on where it stopped.
# Each part is one run of run_pdf_fetch.sh (read only on the server; its two temp files are removed each time).
# A part that fails is tried 3 times, then the run stops; run the same command again to go on.
# At the end: TAG_not_fetched.tsv (no document / link only / S3 error) beside the PDFs.
set -euo pipefail
test "$(uname)" = Darwin || { echo "Run this on the Mac."; exit 1; }
[ $# -ge 2 ] || { sed -n 2,18p "$0"; exit 1; }
IDS=$1; TAG=$2; PER=${3:-250}
case "$TAG" in *[!A-Za-z0-9_]*|"") echo "TAG: letters, digits and _ only"; exit 1;; esac
test -s "$IDS" || { echo "missing or empty: $IDS"; exit 1; }
HERE=$(cd "$(dirname "$0")" && pwd)
ONE=$(ls "$HERE"/run_pdf_fetch*.sh | grep -v run_pdf_fetch_all | tail -1)
OUT=$HOME/antcat/literature/incoming/$TAG; PARTS=$OUT/_parts
mkdir -p "$PARTS"
if ! ls "$PARTS"/part_* >/dev/null 2>&1; then
  tr ', \t' '\n\n\n' < "$IDS" | grep -E '^[0-9]+$' | split -l "$PER" -a 3 - "$PARTS/part_"
fi
total=$(ls "$PARTS"/part_* | grep -vc '\.done$' || true)
n=0; START=$(date +%s)
for part in $(ls "$PARTS"/part_* | grep -v '\.done$'); do
  n=$((n + 1)); sfx=${part##*part_}
  if [ -f "$part.done" ]; then echo "part $n of $total ($sfx): done before"; continue; fi
  if [ -n "${MAX_MINUTES:-}" ] && [ $(( ($(date +%s) - START) / 60 )) -ge "$MAX_MINUTES" ]; then
    echo "===== TIME UP after $MAX_MINUTES min: $((n - 1)) of $total parts done, $(ls "$OUT" | grep -ci '\.pdf$') PDFs, $(du -sh "$OUT" | cut -f1). Run the same command again to go on."; exit 0
  fi
  ok=0
  for try in 1 2 3; do
    echo "===== part $n of $total ($sfx), try $try, $(date '+%H:%M:%S')"
    if PDF_OUT="$OUT" bash "$ONE" "$part" "${TAG}_$sfx"; then ok=1; break; fi
    echo "part $sfx failed; waiting 60 s"; sleep 60
  done
  [ $ok -eq 1 ] || { echo "===== STOPPED at part $sfx after 3 tries. Run the same command again to go on."; exit 1; }
  touch "$part.done"
  sleep 20   # a pause between parts, so the server's ssh rate limit is never near
done
grep -hE $'^[0-9]+\t''(no document|link only|S3 error)' "$OUT"/stream_${TAG}_*.log > "$OUT/${TAG}_not_fetched.tsv" || true
echo "===== ALL PARTS DONE: $TAG"
echo "PDFs: $(ls "$OUT" | grep -ci '\.pdf$')   not fetched: $(wc -l < "$OUT/${TAG}_not_fetched.tsv" | tr -d ' ')   size: $(du -sh "$OUT" | cut -f1)"
cut -f2 "$OUT/${TAG}_not_fetched.tsv" | cut -d: -f1 | sort | uniq -c
