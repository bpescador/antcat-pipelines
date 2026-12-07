#!/bin/bash
# run_pdf_fetch.sh -- one command on Brian's Mac: fetch the PDFs AntCat holds for a list of reference ids.
#
# Why (Brian, 6 Dec 2026): "each time we need them we need to look" -- the Mac library held 3,598 of AntCat's
# about 13,000 references, and every new job found papers it could not read. This wraps the steps of
# literature/README.md ("Fetching the PDFs from AntCat") so a top-up is one command, not a paste per step.
#
# READ ONLY on the server: stream_reference_pdfs.rb reads S3 and writes nothing; this script puts the runner and
# the id list in the server's tmp/ and removes both when it ends, however it ends.
#
# Usage:
#   bash run_pdf_fetch.sh IDS.txt TAG
#     IDS.txt  AntCat reference ids, separated by spaces, commas or new lines
#     TAG      short name, letters, digits and _ ; the PDFs land in ~/antcat/literature/incoming/TAG
#   PDF_OUT=DIR in the environment puts them in DIR instead (run_pdf_fetch_all.sh uses it for its parts).
# Needs beside this script: stream_reference_pdfs.rb and extract_streamed_pdfs.py (same folder, any suffix after
# the name, as copied with their commit). Afterwards the folder is added to the library with build_library.py.
set -euo pipefail
test "$(uname)" = Darwin || { echo "Run this on the Mac."; exit 1; }
[ $# -eq 2 ] || { sed -n 2,17p "$0"; exit 1; }
IDS=$1; TAG=$2
case "$TAG" in *[!A-Za-z0-9_]*|"") echo "TAG: letters, digits and _ only"; exit 1;; esac
test -s "$IDS" || { echo "missing or empty: $IDS"; exit 1; }
if grep -q '[^0-9[:space:],]' "$IDS"; then echo "$IDS must hold reference ids only"; exit 1; fi
HERE=$(cd "$(dirname "$0")" && pwd)
RB=$(ls "$HERE"/stream_reference_pdfs*.rb | tail -1); EX=$(ls "$HERE"/extract_streamed_pdfs*.py | tail -1)
PR=antcat; T=/var/www/antcat-2/tmp; OUT=${PDF_OUT:-$HOME/antcat/literature/incoming/$TAG}; LOG=$OUT/stream_$TAG.log
RMD5=$(md5 -q "$RB"); IMD5=$(md5 -q "$IDS"); N=$(tr ',' ' ' < "$IDS" | wc -w | tr -d ' ')
mkdir -p "$OUT"
echo "runner $(basename "$RB") $RMD5; ids $N from $(basename "$IDS") $IMD5; into $OUT"
trap 'ssh $PR "rm -f $T/pdf_$TAG.rb $T/pdf_$TAG.ids" && echo "server tmp cleaned"' EXIT
scp -q "$RB" $PR:$T/pdf_$TAG.rb
scp -q "$IDS" $PR:$T/pdf_$TAG.ids
ssh $PR "test \"\$(hostname)\" = antcat-prod && cd $T && printf '%s  %s\n%s  %s\n' $RMD5 pdf_$TAG.rb $IMD5 pdf_$TAG.ids | md5sum -c && chmod 644 pdf_$TAG.rb pdf_$TAG.ids"
caffeinate -i ssh $PR "docker exec -u antcat -w /app -e RAILS_ENV=production -e ONLY_FILE=tmp/pdf_$TAG.ids antcat-app bundle exec rails runner tmp/pdf_$TAG.rb" 2> "$LOG" | python3 "$EX" "$OUT"
# every file's size against the server's log; an INCOMPLETE one is set aside to be fetched again
bad=0
while IFS=$'\t' read -r rid name what; do
  case "$what" in
    INCOMPLETE*) mkdir -p "$OUT/_incomplete"; [ -f "$OUT/$name" ] && mv "$OUT/$name" "$OUT/_incomplete/"; echo "INCOMPLETE, set aside: $rid $name"; bad=1;;
    *" bytes")   want=${what% bytes}; have=$(stat -f %z "$OUT/$name" 2>/dev/null || echo missing)
                 [ "$have" = "$want" ] || { echo "SIZE DIFFERS: $rid $name server $want Mac $have"; bad=1; };;
  esac
done < <(grep -E '^[0-9]+'$'\t''.*'$'\t' "$LOG" || true)
echo "----- server's account:"; grep -E '^(copied|no document|link only|S3 error|INCOMPLETE|bytes|ids) ' "$LOG" || true
grep -E $'\t''(no document|link only|S3 error)' "$LOG" || true
[ $bad -eq 0 ] || { echo "===== FETCH NOT CLEAN: $TAG (see above; nothing is added to the library yet)"; exit 1; }
echo "===== DONE: $TAG, PDFs in $OUT, log $LOG"
