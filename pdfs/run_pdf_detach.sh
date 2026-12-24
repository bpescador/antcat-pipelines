#!/bin/bash
# run_pdf_detach.sh -- one command on Brian's Mac: take wrongly attached PDFs off their AntCat references
# (detach_reference_pdfs.rb), with the gates of run_pdf_upload.sh, from which this is derived:
#   staging read only (the script in check mode; staging's older data has none of these documents, so its rows are
#   rejected there, which is expected); production hold, mysqldump, check mode; "yes": the first row; "yes": the rest;
#   logs to the Mac, cleanup, hold removed. Anything but "yes" stops with nothing further removed.
# Usage: bash run_pdf_detach.sh DIR TAG      DIR holds manifest.tsv (reference_id, file_name, document_id)
set -euo pipefail
test "$(uname)" = Darwin || { echo "Run this on the Mac."; exit 1; }
[ $# -eq 2 ] || { sed -n 2,7p "$0"; exit 1; }
SRC=${1%/}; TAG=$2
case "$TAG" in *[!A-Za-z0-9_]*|"") echo "TAG: letters, digits and _ only"; exit 1;; esac
test -s "$SRC/manifest.tsv" || { echo "no manifest.tsv in $SRC"; exit 1; }
HERE=$(cd "$(dirname "$0")" && pwd)
RB=$(ls "$HERE"/detach_reference_pdfs*.rb | tail -1); RMD5=$(md5 -q "$RB")
ST=${ANTCAT_STAGING:-root@143.244.182.132}; PR=${ANTCAT_PROD:-antcat}; T=${ANTCAT_TMP:-/var/www/antcat-2/tmp}; D=pdfdown_$TAG
L=$HOME/antcat/taxonworks_sync/pdf_upload_logs; mkdir -p "$L"
N=$(($(wc -l < "$SRC/manifest.tsv") - 1)); BYTES=0
CANARY=$(sed -n 2p "$SRC/manifest.tsv" | cut -f1)
echo "runner $(basename "$RB") $RMD5; $N PDFs to take off; tag $TAG; first reference $CANARY"

# The edit summary on each reference's activity: PDF_SUMMARY if set (one line, no tab; ' (set TAG)' is added),
# else the text of the first set. Added 17 Dec 2026: the fixed text named set antwiki1 for every set.
DEFAULT_SUMMARY='PDF removed: the file put here on 7 Dec 2026 (set antwiki1) belongs to another reference or is only part of this work'
S=${PDF_SUMMARY:-$DEFAULT_SUMMARY}
case "$S" in *$'\t'*|*$'\n'*) echo "PDF_SUMMARY: one line, no tab"; exit 1;; esac
printf 'SUMMARY=%s (set %s)\n' "$S" "$TAG" > "$SRC/attach.env"
echo "edit summary: $S (set $TAG)"
cp "$RB" "$SRC/attach.rb"

remote() { # remote HOST STEP [ONLY]
  ssh "$1" "bash -s -- $TAG $2 $RMD5 $BYTES ${3:-}" <<'REMOTE'
set -eo pipefail
TAG=$1; STEP=$2; RMD5=$3; BYTES=$4; ONLY=${5:-}; T=${ANTCAT_TMP:-/var/www/antcat-2/tmp}; D=pdfdown_$TAG; W="AntCat chat: PDF removal $TAG (detach_reference_pdfs)"
case "$(hostname)" in antcat-staging) H=/root/antcat-staging-hold;; antcat-prod) H=/root/antcat-prod-hold;; *) echo "unknown host $(hostname)"; exit 1;; esac
run() { docker exec -u antcat -w /app -e RAILS_ENV=production -e PDF_DIR=tmp/$D --env-file $T/$D/attach.env "$@" antcat-app bundle exec rails runner tmp/$D/attach.rb 2>&1 | grep -v DEBUG; }
others() { test -s $H && grep -vxF "$W" $H | grep -q . ; }
cd $T
case $STEP in
  staging)
    test "$(hostname)" = antcat-staging
    printf '%s  %s\n' $RMD5 $D/attach.rb | md5sum -c; chmod 755 $D; chmod 644 $D/*; chmod 777 $D
    run -e MODE=check ;;
  hold)
    test "$(hostname)" = antcat-prod
    if others; then echo "production is held by someone else:"; cat $H; exit 1; fi
    grep -qxF "$W" $H 2>/dev/null || echo "$W" >> $H; echo "production hold set: $H"
    mkdir -p $D ;;
  prodcheck)
    test "$(hostname)" = antcat-prod; grep -qxF "$W" $H
    printf '%s  %s\n' $RMD5 $D/attach.rb | md5sum -c
    chmod 644 $D/*; chmod 777 $D
    # 17 Dec 2026: the dump is named for this script and the time; the same TAG used for a detach and an upload
    # had made the upload's dump overwrite the detach's. A dump is never overwritten.
    DUMP=/var/backups/antcat-db/antcat-manual-pre-detach-$TAG-$(date -u +%Y%m%dT%H%M%SZ).sql.gz
    test ! -e $DUMP
    (umask 077 && docker exec antcat-db sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction antcat' 2>/dev/null | gzip > $DUMP)
    gzip -t $DUMP; ls -l $DUMP
    run -e MODE=check ;;
  write)
    test "$(hostname)" = antcat-prod; grep -qxF "$W" $H
    if [ -n "$ONLY" ]; then run -e MODE=write -e ONLY=$ONLY; else run -e MODE=write; fi ;;
  logs)
    cd $D; tar czf ../${D}_logs_$(hostname).tgz manifest.tsv detach_*.tsv; md5sum ../${D}_logs_$(hostname).tgz | cut -c1-32 ;;
  cleanup)
    case "$D" in pdfdown_[A-Za-z0-9_]*) ;; *) echo "refusing to remove $D"; exit 1;; esac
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

echo "===== 2 staging, read only: the script in check mode (its rows are expected to be rejected or held there)"
ssh $ST "mkdir -p $T/$D"
scp -q "$SRC/manifest.tsv" "$SRC/attach.rb" "$SRC/attach.env" $ST:$T/$D/
remote $ST staging | tee "$L/${D}_staging_check.txt" | tail -n 12
grep -q '^totals:' "$L/${D}_staging_check.txt" || { echo "the script did not finish on staging; stopped before production"; exit 1; }
grep -q '^  error' "$L/${D}_staging_check.txt" && { echo "error on staging; stopped before production"; exit 1; }

echo "===== 3 production: hold, dump, check mode"
HELD=1; remote $PR hold   # HELD first: a run that stops inside this step still takes its own line off (24 Dec 2026)
scp -q "$SRC/manifest.tsv" "$SRC/attach.rb" "$SRC/attach.env" "$PR:$T/$D/"
remote $PR prodcheck | tee "$L/${D}_prod_check.txt" | tail -n 25
grep -q '^totals:' "$L/${D}_prod_check.txt" || stop "The check did not finish. Nothing written."
if grep -qE '^  (error|rejected)|STOPPED' "$L/${D}_prod_check.txt"; then stop "The check found rejected rows or an error (above). Nothing written."; fi

grep -q "would_remove=$N\$" "$L/${D}_prod_check.txt" || stop "The check did not say would_remove=$N. Nothing removed."
read -r -p "Remove the first one (reference $CANARY) on production? Type yes: " A
[ "$A" = yes ] || stop "Stopped. Nothing removed."
remote $PR write "$CANARY" | tee "$L/${D}_first.txt"
grep -q 'removed=1' "$L/${D}_first.txt" || stop "The first one was not removed (above). Stopped."
echo "Open https://antcat.org/references/$CANARY : the PDF link should be gone."
read -r -p "Correct? Type yes to remove the rest: " B
[ "$B" = yes ] || stop "Stopped after the first."
remote $PR write | tee "$L/${D}_rest.txt"
grep -qE '^  (error|rejected)|STOPPED' "$L/${D}_rest.txt" && stop "The rest stopped at an error or a rejected row (above)."

echo "===== 7 logs and cleanup"
getlogs $PR antcat-prod
remote $PR cleanup; HELD=0
remote $ST cleanup
echo "===== ALL DONE: $TAG"
