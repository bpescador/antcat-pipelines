#!/bin/bash
# run_grouped_check.sh -- CHECK ONLY: the production dry run of one or more apply_grouped_changes.rb inputs, nothing written.
#
# Why (Brian, 17 Dec 2026): "No production changes yet. Show me the dry-run results." run_grouped_write.sh writes staging and
# sets a production hold before its dry run; this script does neither. It touches production only to read:
#   1 refuses if anyone holds antcat-prod (/root/antcat-prod-hold), so it never runs beside a write or a deploy
#   2 records the database state: the highest PaperTrail version id and the newest protonym updated_at
#   3 sends the runner and each input to antcat-prod tmp/ (md5 checked there) and runs MODE=check, which always rolls back
#   4 records the database state again and stops with an error if anything changed
#   5 copies the check logs to the Mac (md5 compared), removes every file it sent or made, and lists tmp/ to show it
# The staging server is not touched at all. No dump is needed: nothing is written.
#
# Usage:  bash run_grouped_check.sh TAG OUTDIR INPUT.tsv [INPUT.tsv ...]
#   TAG     letters, digits and _ (names the remote files); OUTDIR folder on the Mac for the logs
#   RUNNER  (environment) default: apply_grouped_changes.rb beside this script
set -euo pipefail
test "$(uname)" = Darwin || { echo "Run this on the Mac."; exit 1; }
[ $# -ge 3 ] || { sed -n 2,15p "$0"; exit 1; }
TAG=$1; OUT=$2; shift 2
case "$TAG" in *[!A-Za-z0-9_]*|"") echo "TAG: letters, digits and _ only"; exit 1;; esac
RUNNER=${RUNNER:-$(cd "$(dirname "$0")" && pwd)/apply_grouped_changes.rb}
test -f "$RUNNER"; for f in "$@"; do test -f "$f" || { echo "missing $f"; exit 1; }; done
PR=antcat; T=/var/www/antcat-2/tmp; RMD5=$(md5 -q "$RUNNER"); mkdir -p "$OUT"
echo "CHECK ONLY. runner $RMD5  tag $TAG  inputs $#"
state() { ssh $PR 'test "$(hostname)" = antcat-prod && docker exec antcat-db sh -c '"'"'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -N antcat -e "select max(id) from versions; select max(updated_at) from protonyms; select count(*) from protonyms"'"'"' 2>/dev/null | tr "\n" " "'; }
ssh $PR 'test "$(hostname)" = antcat-prod && if [ -e /root/antcat-prod-hold ]; then echo "antcat-prod is held: $(head -1 /root/antcat-prod-hold). Stopped."; exit 1; fi'
BEFORE=$(state); echo "database before: versions max id, protonyms max updated_at, protonyms count = $BEFORE"
scp -q "$RUNNER" $PR:$T/${TAG}_runner.rb
SUMS=""; N=0
for f in "$@"; do N=$((N+1)); scp -q "$f" $PR:$T/${TAG}_in$N.tsv; SUMS="$SUMS $(md5 -q "$f") ${TAG}_in$N.tsv"; done
ssh $PR "bash -s -- $TAG $RMD5 $N $SUMS" <<'REMOTE'
set -eo pipefail
TAG=$1; RMD5=$2; N=$3; shift 3; T=/var/www/antcat-2/tmp; cd $T
test "$(hostname)" = antcat-prod
printf '%s  %s\n' $RMD5 ${TAG}_runner.rb | md5sum -c
while [ $# -gt 1 ]; do printf '%s  %s\n' $1 $2 | md5sum -c; shift 2; done
chmod 644 ${TAG}_runner.rb ${TAG}_in*.tsv
: > $TAG.files
for i in $(seq 1 $N); do
  echo "-- input $i"
  docker exec -u antcat -w /app -e RAILS_ENV=production -e MODE=check -e INPUT=/app/tmp/${TAG}_in$i.tsv -e PROTONYM_SUMMARY=check \
    antcat-app bundle exec rails runner tmp/${TAG}_runner.rb 2>&1 | grep -v DEBUG | grep -v '^  would_write ' > $TAG.out \
    || { cat $TAG.out; echo "the runner failed (output above)"; exit 1; }
  cat $TAG.out
  L=$(sed -n 's|^Wrote /app/tmp/\(apply_grouped_changes_check_[0-9a-f-]*\.tsv\)$|\1|p' $TAG.out | tail -1)
  test -n "$L" && test -f "$L" && mv "$L" ${TAG}_check$i.tsv && echo ${TAG}_check$i.tsv >> $TAG.files
done
rm -f $TAG.out
tar czf ${TAG}_logs.tgz $(cat $TAG.files); md5sum ${TAG}_logs.tgz
REMOTE
AFTER=$(state); echo "database after:  $AFTER"
MP=$(ssh $PR "md5sum $T/${TAG}_logs.tgz" | cut -c1-32)
scp -q $PR:$T/${TAG}_logs.tgz "$OUT/"; test "$(md5 -q "$OUT/${TAG}_logs.tgz")" = "$MP"
( cd "$OUT" && tar xzf ${TAG}_logs.tgz ) && echo "logs on the Mac, md5 equal: $OUT/${TAG}_logs.tgz"
ssh $PR "cd $T && rm -v ${TAG}_runner.rb ${TAG}_in*.tsv ${TAG}_check*.tsv ${TAG}_logs.tgz $TAG.files && echo '-- left in tmp/ by this tag:' && (ls | grep -F '$TAG' || echo none)"
[ "$BEFORE" = "$AFTER" ] || { echo "THE DATABASE STATE CHANGED DURING THE CHECK: before [$BEFORE] after [$AFTER]. An editor saving on antcat.org meanwhile also does this; paste this output to the chat."; exit 1; }
echo "===== CHECK ONLY DONE: $TAG. Database unchanged; nothing of this tag left on the server; staging not touched."
