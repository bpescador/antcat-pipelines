#!/bin/bash
# run_pdf_access.sh -- one command on Brian's Mac: set who can open the PDFs of a list of references
# (set_pdf_access.rb). Derived from run_pdf_detach.sh:
#   production hold, check mode; "yes": the first row; "yes": the rest; verify; logs to the Mac; hold removed.
#   No dump: one field with a known old value, kept in the log; the way back is the same list with by_age.
# Usage: bash run_pdf_access.sh LIST.tsv ACCESS TAG     ACCESS: always_free, always_sign_in or by_age
set -euo pipefail
test "$(uname)" = Darwin || { echo "Run this on the Mac."; exit 1; }
[ $# -eq 3 ] || { sed -n 2,7p "$0"; exit 1; }
LIST=$1; ACCESS=$2; TAG=$3
case "$TAG" in *[!A-Za-z0-9_]*|"") echo "TAG: letters, digits and _ only"; exit 1;; esac
case "$ACCESS" in always_free|always_sign_in|by_age) ;; *) echo "ACCESS: always_free, always_sign_in or by_age"; exit 1;; esac
test -s "$LIST" || { echo "no list $LIST"; exit 1; }
RB=$(cd "$(dirname "$0")" && pwd)/set_pdf_access.rb; RMD5=$(md5 -q "$RB"); LMD5=$(md5 -q "$LIST")
PR=${ANTCAT_PROD:-antcat}; T=/var/www/antcat-2/tmp; D=pdfaccess_$TAG
L=$HOME/antcat/taxonworks_sync/pdf_upload_logs; mkdir -p "$L"
N=$(($(wc -l < "$LIST") - 1)); FIRST=$(sed -n 2p "$LIST" | cut -f1)
echo "script $RMD5; list $LMD5; $N references to $ACCESS; first $FIRST"

remote() { # remote STEP [ONLY]
  ssh "$PR" "bash -s -- $TAG $1 $RMD5 $LMD5 $ACCESS ${2:-}" <<'REMOTE'
set -eo pipefail
TAG=$1; STEP=$2; RMD5=$3; LMD5=$4; ACCESS=$5; ONLY=${6:-}; T=/var/www/antcat-2/tmp; D=pdfaccess_$TAG
W="AntCat: Operations: PDF access $TAG (set_pdf_access)"; H=/root/antcat-prod-hold
test "$(hostname)" = antcat-prod || { echo "not antcat-prod: $(hostname)"; exit 1; }
run() { docker exec -u antcat -w /app -e RAILS_ENV=production -e PDF_DIR=tmp/$D -e ACCESS=$ACCESS -e MODE=$1 -e ONLY=$ONLY antcat-app bundle exec rails runner tmp/$D/set.rb 2>&1 | grep -v DEBUG; }
cd $T
case $STEP in
  hold)
    if test -s $H && grep -vxF "$W" $H | grep -q .; then echo "production is held by someone else:"; cat $H; exit 1; fi
    grep -qxF "$W" $H 2>/dev/null || echo "$W" >> $H
    mkdir -p $D; echo "production hold set" ;;
  check|write|verify)
    grep -qxF "$W" $H
    printf '%s  %s\n%s  %s\n' $RMD5 $D/set.rb $LMD5 $D/list.tsv | md5sum -c --quiet
    chmod 644 $D/set.rb $D/list.tsv; chmod 777 $D
    run $STEP ;;
  logs) cat $D/access_write_*.tsv ;;
  cleanup)
    case "$D" in pdfaccess_[A-Za-z0-9_]*) rm -rf "${T:?}/$D" ;; esac ;;&
  unhold|cleanup)
    if [ -f $H ]; then grep -vxF "$W" $H > $H.new || true; if [ -s $H.new ]; then mv $H.new $H; else rm -f $H.new $H; fi; fi
    echo "hold of this run removed" ;;
esac
REMOTE
}
HELD=0
trap 'if [ "$HELD" = 1 ]; then remote unhold || echo "COULD NOT remove the production hold: remove the line of this run from /root/antcat-prod-hold"; fi' EXIT
stop() { echo "$1"; exit 0; }   # the EXIT trap removes the hold

HELD=1; remote hold
scp -q "$RB" "$PR:$T/$D/set.rb"; scp -q "$LIST" "$PR:$T/$D/list.tsv"
echo "===== 1 check, nothing is written"
remote check | tee "$L/${D}_check.txt"
grep -q '^totals:' "$L/${D}_check.txt" || stop "The check did not finish. Nothing written."
if grep -qE '^  (error|rejected)|STOPPED' "$L/${D}_check.txt"; then stop "The check found rejected rows or an error (above). Nothing written."; fi
read -r -p "Set the first one (reference $FIRST) to $ACCESS? Type yes: " A
[ "$A" = yes ] || stop "Stopped. Nothing written."
remote write "$FIRST" | tee "$L/${D}_first.txt"
grep -qE '^totals: (set|already)=1$' "$L/${D}_first.txt" || stop "The first one was not set (above). Stopped."
read -r -p "Set the rest? Type yes: " B
[ "$B" = yes ] || stop "Stopped after the first."
remote write | tee "$L/${D}_rest.txt"
if ! grep -q '^totals:' "$L/${D}_rest.txt" || grep -qE '^  (error|rejected)|STOPPED' "$L/${D}_rest.txt"; then stop "The rest did not finish cleanly (above)."; fi
echo "===== 2 verify, nothing is written"
remote verify | tee "$L/${D}_verify.txt"
grep -qE '^totals: already=[0-9]+( held=[0-9]+)?$' "$L/${D}_verify.txt" || stop "The verification found a difference (above)."
remote logs > "$L/${D}_written.tsv"; echo "log on the Mac: $L/${D}_written.tsv"
remote cleanup; HELD=0
echo "===== ALL DONE: $TAG"
