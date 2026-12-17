#!/bin/bash
# run_relabel.sh -- one command on Brian's Mac for the NGC-label relabel (relabel_ngc_labels.rb), task A3.
#
# Same shape and the same hold files as gender/run_grouped_write.sh (Brian, 24 Nov 2026: one command, the gates stay).
# One run does, in order, and stops at the first failure:
#   1 send the runner to antcat-staging and antcat-prod (md5 checked there)
#   2 staging: hold file, check, write (staging was relabelled on 11 Nov; anything new since is done now)
#   3 production: hold, mysqldump, then the dry run (rolls back, writes nothing): totals, every held row, 15 sample rows
#   4 ask "yes"; production canary: ONE protonym (the first candidate); ask "yes" after Brian has looked at its page
#   5 production: the next 10 protonyms, each field printed before and after; ask "yes"
#   6 production: the rest
#   7 a last check run: it must find nothing left to relabel but the held rows
#   8 logs to the Mac, md5 compared with the servers'; cleanup of both servers by name; holds removed
# Anything but "yes" stops the run with nothing further written; files and holds then stay for a rerun
# (a rerun is safe: a relabelled protonym is no longer a candidate).
# The runner needs no input file: it finds the species-group protonyms whose type fields start a sentence with
# "Type-X:" or "Paratype-X:" and changes only those labels (see its header). Held, never written: a primary field
# whose material names paratypes.
#
# Usage:   bash run_relabel.sh TAG            e.g. bash run_relabel.sh relabel_20261217
# Before running: the board note (staging and production in use) is posted and Brian has said go.
set -euo pipefail
test "$(uname)" = Darwin || { echo "Run this on the Mac."; exit 1; }
[ $# -ge 1 ] || { sed -n 2,22p "$0"; exit 1; }
TAG=$1
case "$TAG" in *[!A-Za-z0-9_]*|"") echo "TAG: letters, digits and _ only"; exit 1;; esac
RUNNER=$(cd "$(dirname "$0")" && pwd)/relabel_ngc_labels.rb
test -f "$RUNNER" || { echo "missing $RUNNER"; exit 1; }
ST=root@143.244.182.132; PR=antcat; T=/var/www/antcat-2/tmp
RMD5=$(md5 -q "$RUNNER")
echo "runner $RMD5  commit $(cd "$(dirname "$0")" && git rev-parse --short HEAD)  tag $TAG"

remote() { # host step [extra]
  ssh "$1" "bash -s -- $2 $TAG $RMD5 ${3:-}" <<'REMOTE'
set -eo pipefail
STEP=$1; TAG=$2; RMD5=$3; EXTRA=$4; T=/var/www/antcat-2/tmp; cd $T
# run MODE [docker -e args]: runs the runner, prints its totals, records its log in $TAG.files, sets LAST to the log
run() { M=$1; shift
  docker exec -u antcat -w /app -e RAILS_ENV=production -e MODE=$M "$@" antcat-app bundle exec rails runner tmp/relabel_ngc_labels.rb 2>&1 | grep -v DEBUG > $TAG.out || { cat $TAG.out; echo "the runner failed (its output is above)"; exit 1; }
  cat $TAG.out
  U=$(sed -n 's|^request_uuid=\([0-9a-f-]*\)$|\1|p' $TAG.out | tail -1)
  test -n "$U" || { echo "the runner printed no request_uuid: it did not finish"; exit 1; }
  LAST=relabel_ngc_labels_${M}_$U.tsv; test -f $LAST; echo $LAST >> $TAG.files; rm -f $TAG.out; }
show() { awk -F'\t' 'NR>1{printf "%s %s %s\n   before: %s\n   after:  %s\n", $1, $2, $3, substr($5,1,230), substr($6,1,230)}' "$1"; }
hostvars() { case "$(hostname)" in antcat-staging) H=/root/antcat-staging-hold;; antcat-prod) H=/root/antcat-prod-hold;; *) echo "unknown host"; exit 1;; esac
  W="AntCat chat: grouped write $TAG"; }
hold() { hostvars
  if [ -e $H ] && grep -qv '^AntCat chat: grouped write ' $H; then echo "$(hostname) is held: $(grep -v '^AntCat chat: grouped write ' $H | head -1). Stopped."; exit 1; fi; }
sethold() { hold; grep -qxF "$W" $H 2>/dev/null || echo "$W" >> $H; }
dropold() { hostvars; grep -vxF "$W" $H > $H.new || true; if [ -s $H.new ]; then mv $H.new $H; else rm -f $H.new; rm -v $H; fi; }
verify() { printf '%s  %s\n' $RMD5 relabel_ngc_labels.rb | md5sum -c; chmod 644 relabel_ngc_labels.rb; }
case $STEP in
  holdcheck) hold; echo "$(hostname): free or held by this tag" ;;
  staging)
    test "$(hostname)" = antcat-staging; sethold; verify
    echo "-- staging check"; run check; echo "-- staging write"; run write ;;
  prodcheck)
    test "$(hostname)" = antcat-prod; sethold; echo "production hold set: $H"
    D=/var/backups/antcat-db/antcat-manual-pre-$TAG.sql.gz
    # a rerun keeps the first dump: it is the state before anything was written
    if [ -s $D ]; then echo "dump of an earlier run of $TAG kept"; else
      (umask 077 && docker exec antcat-db sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction antcat' 2>/dev/null | gzip > $D); fi
    gzip -t $D; ls -l $D
    verify; run check
    echo "-- held rows (not written):"; awk -F'\t' '$1=="held"||$1=="error"{print "  " $2 "  " $7}' $LAST
    echo "-- 15 sample rows of the dry run:"; awk 'NR==1||(NR-2)%80==0' $LAST | awk 'NR<=16' > $TAG.sample; show $TAG.sample; rm -f $TAG.sample
    echo "CANARY_ID=$(awk -F'\t' '$1=="would_relabel"{print $2; exit}' $LAST)" ;;
  canary)   test "$(hostname)" = antcat-prod; hold; test -n "$EXTRA"; run write -e ONLY=$EXTRA; show $LAST ;;
  ten)      test "$(hostname)" = antcat-prod; hold; run write -e LIMIT=10; show $LAST ;;
  rest)     test "$(hostname)" = antcat-prod; hold; run write > /dev/null
            awk -F'\t' 'NR>1{c[$1]++} END{for (k in c) printf "  %-12s %6d fields\n", k, c[k]}' $LAST ;;
  final)    test "$(hostname)" = antcat-prod; hold; run check
            N=$(awk -F'\t' '$1=="would_relabel"' $LAST | wc -l); echo "left to relabel: $N fields"; test "$N" -eq 0 ;;
  logs)     test -s $TAG.files || { echo "no logs recorded for $TAG on $(hostname)" >&2; exit 1; }
            tar czf ${TAG}_logs_$(hostname).tgz $TAG.files $(cat $TAG.files); md5sum ${TAG}_logs_$(hostname).tgz | cut -c1-32 ;;
  cleanup)  hostvars; rm -v $(cat $TAG.files) $TAG.files relabel_ngc_labels.rb ${TAG}_logs_$(hostname).tgz; dropold ;;
esac
REMOTE
}

for h in $ST $PR; do remote $h holdcheck; done
for h in $ST $PR; do scp -q "$RUNNER" $h:$T/relabel_ngc_labels.rb; done

if [ "${FROM:-}" = prod ]; then echo "===== 1. STAGING: skipped (FROM=prod)"
else echo "===== 1. STAGING (check, then write)";                          remote $ST staging; fi
echo "===== 2. PRODUCTION: dump, then dry run (writes nothing)"
OUT=$(mktemp); remote $PR prodcheck | tee "$OUT" | grep -v '^CANARY_ID=' || true
CID=$(sed -n 's/^CANARY_ID=\([0-9]*\)$/\1/p' "$OUT"); grep -q '^CANARY_ID=' "$OUT" || { echo "The production dry run did not finish. Stopped; nothing written."; rm -f "$OUT"; exit 1; }
rm -f "$OUT"
if [ -z "$CID" ]; then echo "Nothing to relabel on production. Cleaning up."; remote $PR cleanup; [ "${FROM:-}" = prod ] || remote $ST cleanup; exit 0; fi
read -r -p "Write the canary (protonym $CID) to production? Type yes: " A
[ "$A" = yes ] || { echo "Stopped. Nothing written to production. Files and holds stay for a rerun."; exit 0; }
echo "===== 3. PRODUCTION CANARY: protonym $CID";                            remote $PR canary "$CID"
echo "Look at https://antcat.org/protonyms/$CID"
read -r -p "Canary correct? Type yes to write the next 10: " B
[ "$B" = yes ] || { echo "Stopped after the canary. Files and holds stay."; exit 0; }
echo "===== 4. PRODUCTION: the next 10 protonyms";                           remote $PR ten
read -r -p "These 10 correct? Type yes to write the rest: " C
[ "$C" = yes ] || { echo "Stopped after 11 protonyms. Files and holds stay."; exit 0; }
echo "===== 5. PRODUCTION: the rest";                                        remote $PR rest
echo "===== 6. PRODUCTION: last check (must find nothing left)";             remote $PR final
echo "===== 7. LOGS TO THE MAC"
L=~/antcat/snapshots/relabel_logs; mkdir -p $L
MP=$(remote $PR logs)
scp -q $PR:$T/${TAG}_logs_antcat-prod.tgz $L/; test "$(md5 -q $L/${TAG}_logs_antcat-prod.tgz)" = "$MP"
if [ "${FROM:-}" != prod ]; then MS=$(remote $ST logs); scp -q $ST:$T/${TAG}_logs_antcat-staging.tgz $L/; test "$(md5 -q $L/${TAG}_logs_antcat-staging.tgz)" = "$MS"; fi
echo "logs on the Mac in $L, md5 equal"
echo "===== 8. CLEANUP";                                                     remote $PR cleanup; [ "${FROM:-}" = prod ] || remote $ST cleanup
echo "===== ALL DONE: $TAG. The dump stays on antcat-prod: /var/backups/antcat-db/antcat-manual-pre-$TAG.sql.gz"
