#!/bin/bash
# run_reference_create.sh -- one command on Brian's Mac: create new references on AntCat from a checked list
# (create_references.rb), then put the PDFs in hand on them (run_pdf_upload.sh).
#   1 staging: check, then the real write (the test of the whole code path)
#   2 production: refuse if held by someone else, set the hold, mysqldump, check mode (writes nothing)
#   3 "yes", once: the first reference; its public page is read; ten more, read; the rest, read. Stops at the first
#     thing that is not right.
#   4 logs to the Mac, folders removed from both servers, hold removed
#   5 the upload set is built from the new reference numbers and given to run_pdf_upload.sh, which asks its own yes
# Usage: bash run_reference_create.sh DIR TAG
#   DIR   refs.json, new_names.json, and pdfs.tsv (key, path of the PDF below $HOME, md5, access), which may have
#         only its header line
set -euo pipefail
test "$(uname)" = Darwin || { echo "Run this on the Mac."; exit 1; }
[ $# -eq 2 ] || { sed -n 2,14p "$0"; exit 1; }
SRC=${1%/}; TAG=$2
case "$TAG" in *[!A-Za-z0-9_]*|"") echo "TAG: letters, digits and _ only"; exit 1;; esac
for f in refs.json new_names.json pdfs.tsv; do test -s "$SRC/$f" || { echo "missing $SRC/$f"; exit 1; }; done
HERE=$(cd "$(dirname "$0")" && pwd); RB=$HERE/create_references.rb; RMD5=$(md5 -q "$RB"); DMD5=$(md5 -q "$SRC/refs.json")
ST=${ANTCAT_STAGING:-root@143.244.182.132}; PR=${ANTCAT_PROD:-antcat}; T=/var/www/antcat-2/tmp; D=refs_$TAG
SITE=https://antcat.org; L=$HOME/antcat/taxonworks_sync/reference_create_logs/$TAG; mkdir -p "$L"
KEYS=$(python3 -c 'import json,sys; print("\n".join(r["key"] for r in json.load(open(sys.argv[1]))))' "$SRC/refs.json")
N=$(echo "$KEYS" | wc -l | tr -d ' '); FIRST=$(echo "$KEYS" | sed -n 1p); TEN=$(echo "$KEYS" | sed -n 2,11p | paste -sd, -)
SUM=${REF_SUMMARY:-Reference added: paper found by the search for ant papers AntCat lacks; citation checked}
echo "script $RMD5; list $DMD5; $N references; first: $FIRST"
echo "===== 0 the PDFs in hand"
tail -n +2 "$SRC/pdfs.tsv" | while IFS=$'\t' read -r key path sum _; do
  test "$(md5 -q "$HOME/$path")" = "$sum" || { echo "md5 differs or file missing: $path"; exit 1; }; done
echo "$(($(wc -l < "$SRC/pdfs.tsv") - 1)) PDFs match their md5"

remote() { # HOST STEP [ONLY]
  ssh "$1" "bash -s -- $TAG $2 $RMD5 $DMD5 ${3:-}" <<'REMOTE'
set -eo pipefail
TAG=$1; STEP=$2; RMD5=$3; DMD5=$4; ONLY=${5:-}; T=/var/www/antcat-2/tmp; D=refs_$TAG; W="AntCat chat: new references $TAG (create_references)"
case "$(hostname)" in antcat-staging) H=/root/antcat-staging-hold;; antcat-prod) H=/root/antcat-prod-hold;; *) echo "unknown host $(hostname)"; exit 1;; esac
run() { docker exec -u antcat -w /app -e RAILS_ENV=production -e REF_DIR=tmp/$D --env-file $T/$D/run.env "$@" antcat-app bundle exec rails runner tmp/$D/create_references.rb 2>&1 | grep -v DEBUG; }
drop() { if [ -f $H ]; then grep -vxF "$W" $H > $H.new || true; if [ -s $H.new ]; then mv $H.new $H; else rm -f $H.new $H; fi; fi; }
cd $T
case $STEP in
  hold)
    if test -s $H && grep -qvxF "$W" $H; then echo "$(hostname) is held by someone else:"; cat $H; exit 1; fi
    grep -qxF "$W" $H 2>/dev/null || echo "$W" >> $H; echo "$(hostname): hold set"; mkdir -p $D ;;
  verify)
    printf '%s  %s\n' $RMD5 $D/create_references.rb $DMD5 $D/refs.json | md5sum -c; chmod 644 $D/*; chmod 777 $D ;;
  staging)
    test "$(hostname)" = antcat-staging; grep -qxF "$W" $H
    echo "-- staging check"; run -e ANY_NEW=1 -e MODE=check; echo "-- staging write"; run -e ANY_NEW=1 -e MODE=write ;;
  prodcheck)
    test "$(hostname)" = antcat-prod; grep -qxF "$W" $H
    DUMP=/var/backups/antcat-db/antcat-manual-pre-refs-$TAG-$(date -u +%Y%m%dT%H%M%SZ).sql.gz; test ! -e $DUMP
    (umask 077 && docker exec antcat-db sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction antcat' 2>/dev/null | gzip > $DUMP)
    gzip -t $DUMP; ls -l $DUMP; run -e MODE=check ;;
  write)
    test "$(hostname)" = antcat-prod; grep -qxF "$W" $H
    if [ -n "$ONLY" ]; then run -e MODE=write -e ONLY=$ONLY; else run -e MODE=write; fi ;;
  logs)    cd $D; tar czf - references_*.tsv ;;
  cleanup) case "$D" in refs_[A-Za-z0-9_]*) rm -rf "$T/$D";; esac; drop; echo "$(hostname): folder and hold removed" ;;
  unhold)  drop; echo "$(hostname): hold removed" ;;
esac
REMOTE
}
HS=0; HP=0
trap '[ "$HP" = 1 ] && { remote $PR unhold || echo "COULD NOT remove the production hold"; }; [ "$HS" = 1 ] && { remote $ST unhold || echo "COULD NOT remove the staging hold"; }; true' EXIT
stop() { echo "$1"; exit 1; }
livecheck() { # every "written" line of the output: the public page shows its DOI
  local n=0 bad=0 res key det doi id page
  while IFS=$'\t' read -r res key det doi; do
    case "$res" in *written) ;; *) continue;; esac
    id=${det#reference }; n=$((n + 1)); page=$(curl -fsS -m 40 --retry 3 "$SITE/references/$id" || true)
    grep -qF "$doi" <<< "$page" || { echo "  NOT RIGHT: $SITE/references/$id does not show $doi"; bad=$((bad + 1)); }
    sleep 0.3
  done < "$1"
  echo "live check: $n pages read, $bad not right"; [ "$n" -gt 0 ] && [ "$bad" -eq 0 ]
}
printf 'SUMMARY=%s (%s)\n' "$SUM" "$TAG" > "$L/run.env"
send() { scp -q "$RB" "$SRC/refs.json" "$SRC/new_names.json" "$L/run.env" "$1:$T/$D/"; remote "$1" verify; }

echo "===== 1 staging: check, then write"
HS=1; remote $ST hold; send $ST
remote $ST staging > "$L/staging.txt" 2>&1 || { tail -n 30 "$L/staging.txt"; stop "Staging failed. Production not touched."; }
grep -E '^totals|^new authors|held|rejected|error|STOPPED' "$L/staging.txt" || true
grep -qE '^  error|STOPPED' "$L/staging.txt" && stop "Error on staging. Production not touched."
[ "$(grep -c '^totals:' "$L/staging.txt")" = 2 ] && grep -qE '^totals:.* (written|held)=' "$L/staging.txt" || stop "Staging did not finish its write. Production not touched."

echo "===== 2 production: hold, dump, check (writes nothing)"
HP=1; remote $PR hold; send $PR
remote $PR prodcheck > "$L/prod_check.txt" 2>&1 || { tail -n 30 "$L/prod_check.txt"; stop "The check failed. Nothing written."; }
grep -E 'antcat-manual|^totals|^new authors|held|rejected|error|STOPPED' "$L/prod_check.txt" || true
grep -qE '^  (held|rejected|error)|STOPPED' "$L/prod_check.txt" && stop "Rows are held or rejected (above). Nothing written on production."
grep -q "would_write=$N\$" "$L/prod_check.txt" || stop "Not all $N rows would be written. Nothing written on production."
read -r -p "Create these $N references on AntCat? The script checks the first, then ten, then all. Type yes: " A
[ "$A" = yes ] || stop "Stopped. Nothing written on production."

step() { # NAME ONLY
  remote $PR write "$2" > "$L/$1.txt" 2>&1 || { tail -n 20 "$L/$1.txt"; stop "Stopped at $1."; }
  grep -E '^totals|error|rejected|STOPPED' "$L/$1.txt" || true
  grep -qE '^  (error|rejected)|STOPPED' "$L/$1.txt" && stop "Stopped at $1 (above)."
  livecheck "$L/$1.txt" || stop "Stopped after $1: a page is not right."
}
echo "===== 3 production: the first"; step first "$FIRST"; grep -m1 written "$L/first.txt"
if [ -n "$TEN" ]; then echo "===== ten more"; step ten "$TEN"; fi
if [ "$N" -gt 11 ]; then echo "===== the rest (the first eleven show as held)"; step rest ""; fi

echo "===== 4 logs and cleanup"
remote $PR logs > "$L/prod_logs.tgz"; tar tzf "$L/prod_logs.tgz" | wc -l
grep -hE '^  written' "$L/first.txt" "$L/ten.txt" "$L/rest.txt" 2>/dev/null | sed 's/^  //' > "$L/created.tsv" || true
remote $PR cleanup; HP=0; remote $ST cleanup; HS=0
echo "created: $(wc -l < "$L/created.tsv" | tr -d ' ') of $N references; list $L/created.tsv"

echo "===== 5 the PDFs"
U=$L/upload; rm -rf "$U"; mkdir -p "$U"
python3 - "$L/created.tsv" "$SRC/pdfs.tsv" "$U" <<'PY'
import csv, hashlib, os, shutil, sys
ids = {r[1]: r[2].split()[1] for r in csv.reader(open(sys.argv[1], encoding='utf8'), delimiter='\t')}
out = []
for r in csv.DictReader(open(sys.argv[2], encoding='utf8'), delimiter='\t'):
    if r['key'] not in ids: sys.exit('no reference was created for ' + r['key'])
    p = os.path.join(os.path.expanduser('~'), r['path']); name = '%s_%s.pdf' % (r['key'], ids[r['key']])
    shutil.copyfile(p, os.path.join(sys.argv[3], name))
    md5 = hashlib.md5(open(os.path.join(sys.argv[3], name), 'rb').read()).hexdigest()
    assert md5 == r['md5'], name
    out.append((os.path.getsize(p), ids[r['key']], name, md5, r['access']))
out.sort()
with open(os.path.join(sys.argv[3], 'manifest.tsv'), 'w') as f:
    f.write('reference_id\tfile_name\tmd5\tbytes\taccess\n')
    for size, i, name, md5, access in out: f.write('\t'.join([i, name, md5, str(size), access]) + '\n')
print(len(out), 'PDFs ready')
PY
[ "$(wc -l < "$U/manifest.tsv")" -gt 1 ] || { echo "===== ALL DONE: $TAG (no PDFs)"; exit 0; }
PDF_SUMMARY="PDF added: open copy from the publisher, checked against the reference" bash "$HERE/run_pdf_upload.sh" "$U" "$TAG"
