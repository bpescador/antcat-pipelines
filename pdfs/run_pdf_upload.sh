#!/bin/bash
# run_pdf_upload.sh -- one command on Brian's Mac: put a folder of confirmed PDFs on their AntCat references.
#
# Why (Brian, 7 Dec 2026): the PDFs the AntWiki collection has and AntCat lacks go on AntCat. The files are
# confirmed by content first (confirm_antwiki_matches.py); this sends them and attaches them with
# attach_reference_pdfs.rb through the gates:
#   1 the files on the Mac against the manifest (md5)
#   2 staging, READ ONLY: its S3 settings are printed and the script runs in check mode without files. Nothing is
#     written on staging: its storage may be production's bucket, so a test upload there is not safe.
#   3 production: refuse if held by someone else, set the hold (stops the automatic deploy), disk space, send the
#     files (rsync, resumes), md5 on the server, mysqldump, check mode (writes nothing)
#   4 "yes": the canary (first row) is written; open its page, click the PDF
#   5 "yes": ten more;  6 "yes": the rest
#   7 logs to the Mac, the folder removed from both servers, hold removed
# Anything but "yes" stops with nothing further written; the hold is removed, the files stay for a rerun
# (a rerun holds what is already on AntCat: "has a document already").
#
# Usage: bash run_pdf_upload.sh UPLOAD_DIR TAG
#   UPLOAD_DIR  manifest.tsv (reference_id, file_name, md5, bytes) and the PDFs, named [a-z0-9_-]+.pdf
#   TAG         letters, digits and _
set -euo pipefail
test "$(uname)" = Darwin || { echo "Run this on the Mac."; exit 1; }
[ $# -eq 2 ] || { sed -n 2,20p "$0"; exit 1; }
SRC=${1%/}; TAG=$2
case "$TAG" in *[!A-Za-z0-9_]*|"") echo "TAG: letters, digits and _ only"; exit 1;; esac
test -s "$SRC/manifest.tsv" || { echo "no manifest.tsv in $SRC"; exit 1; }
HERE=$(cd "$(dirname "$0")" && pwd)
RB=$(ls "$HERE"/attach_reference_pdfs*.rb | tail -1); RMD5=$(md5 -q "$RB")
ST=${ANTCAT_STAGING:-root@143.244.182.132}; PR=${ANTCAT_PROD:-antcat}; T=${ANTCAT_TMP:-/var/www/antcat-2/tmp}; D=pdfup_$TAG
L=$HOME/antcat/taxonworks_sync/pdf_upload_logs; mkdir -p "$L"
N=$(($(wc -l < "$SRC/manifest.tsv") - 1)); BYTES=$(awk -F'\t' 'NR>1{s+=$4} END{print s+0}' "$SRC/manifest.tsv")
CANARY=$(sed -n 2p "$SRC/manifest.tsv" | cut -f1); BATCH=$(sed -n 3,12p "$SRC/manifest.tsv" | cut -f1 | paste -sd, -)
echo "runner $(basename "$RB") $RMD5; $N PDFs, $((BYTES / 1000000)) MB; tag $TAG; canary reference $CANARY"

echo "===== 1 the files on the Mac against the manifest"
tail -n +2 "$SRC/manifest.tsv" | while IFS=$'\t' read -r rid name sum bytes; do
  test "$(md5 -q "$SRC/$name")" = "$sum" || { echo "md5 differs or file missing: $name"; exit 1; }
done
echo "all $N files match"
# The edit summary on each reference's activity: PDF_SUMMARY if set (one line, no tab; ' (set TAG)' is added),
# else the text of the first set. Added 17 Dec 2026: the fixed text named set antwiki1 for every set.
DEFAULT_SUMMARY='PDF added from the AntWiki PDF collection (file confirmed by its title, author and page count)'
S=${PDF_SUMMARY:-$DEFAULT_SUMMARY}
case "$S" in *$'\t'*|*$'\n'*) echo "PDF_SUMMARY: one line, no tab"; exit 1;; esac
printf 'SUMMARY=%s (set %s)\n' "$S" "$TAG" > "$SRC/attach.env"
echo "edit summary: $S (set $TAG)"
cp "$RB" "$SRC/attach.rb"

remote() { # remote HOST STEP [ONLY]
  ssh "$1" "bash -s -- $TAG $2 $RMD5 $BYTES ${3:-}" <<'REMOTE'
set -eo pipefail
TAG=$1; STEP=$2; RMD5=$3; BYTES=$4; ONLY=${5:-}; T=${ANTCAT_TMP:-/var/www/antcat-2/tmp}; D=pdfup_$TAG; W="AntCat chat: PDF upload $TAG (attach_reference_pdfs)"
case "$(hostname)" in antcat-staging) H=/root/antcat-staging-hold;; antcat-prod) H=/root/antcat-prod-hold;; *) echo "unknown host $(hostname)"; exit 1;; esac
run() { docker exec -u antcat -w /app -e RAILS_ENV=production -e PDF_DIR=tmp/$D --env-file $T/$D/attach.env "$@" antcat-app bundle exec rails runner tmp/$D/attach.rb 2>&1 | grep -v DEBUG; }
others() { test -s $H && grep -vxF "$W" $H | grep -q . ; }
cd $T
case $STEP in
  staging)
    test "$(hostname)" = antcat-staging
    printf '%s  %s\n' $RMD5 $D/attach.rb | md5sum -c; chmod 755 $D; chmod 644 $D/*; chmod 777 $D
    run -e MODE=check -e FILES=skip ;;
  hold)
    test "$(hostname)" = antcat-prod
    if others; then echo "production is held by someone else:"; cat $H; exit 1; fi
    avail=$(df --output=avail -B1 $T | tail -1); need=$((BYTES + 3000000000))
    [ "$avail" -gt "$need" ] || { echo "not enough disk on production: $avail bytes free, $need needed"; exit 1; }
    echo "disk: $((avail / 1000000)) MB free"
    grep -qxF "$W" $H 2>/dev/null || echo "$W" >> $H; echo "production hold set: $H"; mkdir -p $D ;;
  prodcheck)
    test "$(hostname)" = antcat-prod; grep -qxF "$W" $H
    printf '%s  %s\n' $RMD5 $D/attach.rb | md5sum -c
    (cd $D && tail -n +2 manifest.tsv | awk -F'\t' '{print $3"  "$2}' | md5sum -c --quiet) && echo "all files on the server match the manifest"
    chmod 644 $D/*; chmod 777 $D
    # 17 Dec 2026: the dump is named for this script and the time; the same TAG used for a detach and an upload
    # had made the upload's dump overwrite the detach's. A dump is never overwritten.
    DUMP=/var/backups/antcat-db/antcat-manual-pre-upload-$TAG-$(date -u +%Y%m%dT%H%M%SZ).sql.gz
    test ! -e $DUMP
    (umask 077 && docker exec antcat-db sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction antcat' 2>/dev/null | gzip > $DUMP)
    gzip -t $DUMP; ls -l $DUMP
    run -e MODE=check ;;
  write)
    test "$(hostname)" = antcat-prod; grep -qxF "$W" $H
    if [ -n "$ONLY" ]; then run -e MODE=write -e ONLY=$ONLY; else run -e MODE=write; fi ;;
  logs)
    cd $D; tar czf ../${D}_logs_$(hostname).tgz manifest.tsv attach_*.tsv; md5sum ../${D}_logs_$(hostname).tgz | cut -c1-32 ;;
  cleanup)
    case "$D" in pdfup_[A-Za-z0-9_]*) ;; *) echo "refusing to remove $D"; exit 1;; esac
    rm -r "$T/$D"; rm -f $T/${D}_logs_$(hostname).tgz
    if [ -f $H ]; then grep -vxF "$W" $H > $H.new || true; if [ -s $H.new ]; then mv $H.new $H; else rm -f $H.new $H; fi; fi
    echo "$(hostname): folder removed, hold of this run removed"; ls $T ;;
  unhold)
    if [ -f $H ]; then grep -vxF "$W" $H > $H.new || true; if [ -s $H.new ]; then mv $H.new $H; else rm -f $H.new $H; fi; fi
    echo "$(hostname): hold of this run removed (files stay for a rerun)" ;;
esac
REMOTE
}
HELD=0
trap 'if [ "$HELD" = 1 ]; then remote $PR unhold || echo "COULD NOT remove the production hold: remove the line of this run from /root/antcat-prod-hold"; fi' EXIT
stop() { echo "$1"; exit 0; }   # the EXIT trap removes the hold
getlogs() { remote "$1" logs > "$L/.sum"; scp -q "$1:$T/${D}_logs_$2.tgz" "$L/"; test "$(md5 -q "$L/${D}_logs_$2.tgz")" = "$(cat "$L/.sum")" && echo "logs on the Mac, md5 equal: $L/${D}_logs_$2.tgz"; rm -f "$L/.sum"; }

echo "===== 2 staging, read only: S3 settings and the script in check mode without files"
ssh $ST "mkdir -p $T/$D"
scp -q "$SRC/manifest.tsv" "$SRC/attach.rb" "$SRC/attach.env" $ST:$T/$D/
remote $ST staging | tee "$L/${D}_staging_check.txt" | tail -n 12
grep -m1 '^MODE=' "$L/${D}_staging_check.txt" | sed 's/^.* S3 configured=/staging: S3 configured=/' || true
grep -q '^totals:' "$L/${D}_staging_check.txt" || { echo "the script did not finish on staging; stopped before production"; exit 1; }
if grep -qE '^  (error|rejected)|STOPPED' "$L/${D}_staging_check.txt"; then
  echo "(rows staging's older data cannot do are expected to differ; an error here stops the run)"
  grep -q 'error' "$L/${D}_staging_check.txt" && { echo "error on staging; stopped before production"; exit 1; }
fi

echo "===== 3 production: hold, disk, files, md5, dump, check mode"
HELD=1; remote $PR hold   # HELD first: a run that stops inside this step still takes its own line off (24 Dec 2026)
rsync -a --partial "$SRC"/ "$PR:$T/$D/"
remote $PR prodcheck | tee "$L/${D}_prod_check.txt" | tail -n 25
grep -m1 '^MODE=' "$L/${D}_prod_check.txt" | sed 's/^.* S3 configured=/production: S3 configured=/' || true
grep -q '^totals:' "$L/${D}_prod_check.txt" || stop "The check did not finish. Nothing written."
if grep -qE '^  (error|rejected)|STOPPED' "$L/${D}_prod_check.txt"; then stop "The check found rejected rows or an error (above). Nothing written."; fi

read -r -p "Write the canary (reference $CANARY) to production? Type yes: " A
[ "$A" = yes ] || stop "Stopped. Nothing written to production."
remote $PR write "$CANARY" | tee "$L/${D}_canary.txt"
grep -q 'written=1' "$L/${D}_canary.txt" || stop "The canary was not written (above). Stopped."
echo "Canary: open https://antcat.org/references/$CANARY and click its PDF link."
read -r -p "Canary correct? Type yes to write ten more: " B
[ "$B" = yes ] || stop "Stopped after the canary."
remote $PR write "$BATCH" | tee "$L/${D}_batch.txt"
grep -qE 'error|size_mismatch|STOPPED' "$L/${D}_batch.txt" && stop "The batch stopped at an error (above)."
echo "Batch: look at two or three of https://antcat.org/references/ID for the ids above."
read -r -p "Batch correct? Type yes to write the rest: " C
[ "$C" = yes ] || stop "Stopped after the batch."
remote $PR write | tee "$L/${D}_rest.txt" | tail -n 40
grep -qE 'error|size_mismatch|STOPPED' "$L/${D}_rest.txt" && stop "The rest stopped at an error (above); what was written before it stays."

echo "===== 7 logs and cleanup"
getlogs $PR antcat-prod
remote $PR cleanup; HELD=0
remote $ST cleanup
echo "===== ALL DONE: $TAG"
