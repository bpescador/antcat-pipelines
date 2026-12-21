#!/bin/bash
# run_grouped_write.sh -- one command on Brian's Mac for a reviewed apply_grouped_changes.rb write.
#
# Why (Brian, 24 Nov 2026): a paste per step and per machine was burning him out. The gates stay; the pasting goes.
# One run does, in order, and stops at the first failure:
#   1 send the runner, the input and the edit summaries to antcat-staging and antcat-prod (md5 checked there)
#   2 staging: hold file, check, write (groups staging's older data lacks are held; that is expected)
#   3 production: mysqldump, then the dry run with every row printed (rolls back, writes nothing)
#   4 ask "yes"; production canary (one group); ask "yes" after Brian has looked at the page
#   5 production: the rest (the canary group shows as held: already written)
#   6 logs to the Mac, md5 compared with the servers'
#   7 cleanup of both servers by name, staging hold removed
# Holds: /root/antcat-staging-hold on staging and /root/antcat-prod-hold on production (first line: who and why). The
# production hold stops the automatic deploy of antcat.org (AntCat PR #1636) while a write is in progress. A run refuses
# to start if either hold is set by anyone else, so two runs (or a run and someone's deploy) never overlap.
# Logs by run (29 Nov 2026): every log a step writes is recorded in $TAG.files on that server; the log and cleanup
# steps take only those files, so finishing one tag never removes another tag's logs (the A to C cleanup of 29 Nov
# removed D's staging logs, matched by pattern).
# Anything but "yes" stops the run with nothing further written; files and the hold then stay for a rerun.
#
# Usage:
#   bash run_grouped_write.sh INPUT.tsv TAG CANARY_GROUP SUMMARIES.env CANARY_URL [RUNNER.rb]
#     INPUT.tsv      the reviewed input (group, kind, record_id, label, field, old, new)
#     TAG            short name without spaces, e.g. idris3_20261124 (names the dump, the logs and the remote files)
#     CANARY_GROUP   the group written first, exactly as in the input
#     SUMMARIES.env  one KEY=value per line, no quotes: NAME_GENDER_SUMMARY=..., TAXON_NAME_SUMMARY=..., PROTONYM_SUMMARY=...
#                    (docker --env-file format, so parentheses and spaces need no quoting)
#     CANARY_URL     the antcat.org page to look at after the canary
#     RUNNER.rb      default: apply_grouped_changes.rb beside this script
#   TEN=group,group,...  (optional, in the environment; 17 Dec 2026, for large sets such as the linker write): after
#                    the canary these groups are written and shown, and a third "yes" is asked before the rest.
# Before running: the board note (staging in use) is posted and Brian has approved the input.
set -euo pipefail
test "$(uname)" = Darwin || { echo "Run this on the Mac."; exit 1; }
[ $# -ge 5 ] || { sed -n 2,26p "$0"; exit 1; }
INPUT=$1; TAG=$2; CANARY=$3; SUMS=$4; URL=$5
RUNNER=${6:-$(cd "$(dirname "$0")" && pwd)/apply_grouped_changes.rb}
case "$TAG" in *[!A-Za-z0-9_]*|"") echo "TAG: letters, digits and _ only"; exit 1;; esac
for f in "$INPUT" "$SUMS" "$RUNNER"; do test -f "$f" || { echo "missing $f"; exit 1; }; done
awk -F'\t' -v c="$CANARY" '$1==c{f=1} END{exit !f}' "$INPUT" || { echo "canary group not in the input: $CANARY"; exit 1; }
ST=root@143.244.182.132; PR=antcat; T=/var/www/antcat-2/tmp
IMD5=$(md5 -q "$INPUT"); RMD5=$(md5 -q "$RUNNER"); SMD5=$(md5 -q "$SUMS")
CAN=$(mktemp); printf 'ONLY=%s\n' "$CANARY" > "$CAN"
TEN=${TEN:-}; TENF=$(mktemp); printf 'ONLY=%s\n' "$TEN" > "$TENF"
if [ -n "$TEN" ]; then for g in $(echo "$TEN" | tr ',' ' '); do awk -F'\t' -v c="$g" '$1==c{f=1} END{exit !f}' "$INPUT" || { echo "TEN group not in the input: $g"; exit 1; }; done; fi
echo "input $IMD5 ($(($(wc -l < "$INPUT") - 1)) rows)  runner $RMD5  tag $TAG  canary: $CANARY"

# The remote part: same text for both servers; the first argument picks the step.
remote() { # host step
  ssh "$1" "bash -s -- $2 $TAG $IMD5 $RMD5 $SMD5" <<'REMOTE'
set -eo pipefail
STEP=$1; TAG=$2; IMD5=$3; RMD5=$4; SMD5=$5; T=/var/www/antcat-2/tmp; cd $T
run() { docker exec -u antcat -w /app -e RAILS_ENV=production -e INPUT=/app/tmp/$TAG.tsv --env-file $T/$TAG.env "$@" antcat-app bundle exec rails runner tmp/apply_grouped_changes.rb 2>&1 | grep -v DEBUG > $TAG.out
  grep -E "held|error|groups|written|would_write|Wrote" $TAG.out | short
  for u in $(sed -n 's|^Wrote /app/tmp/apply_grouped_changes_[a-z]*_\([0-9a-f-]*\)\.tsv$|\1|p' $TAG.out); do
    ls apply_grouped_changes_*_$u.tsv deleted_taxon_*_$u.json deleted_protonym_*_$u.json deleted_history_item_*_$u.json type_name_*_$u.json 2>/dev/null >> $TAG.files || true
  done; rm -f $TAG.out; }
# The hold of this server; refuse if someone else holds it.
hostvars() { case "$(hostname)" in antcat-staging) H=/root/antcat-staging-hold;; antcat-prod) H=/root/antcat-prod-hold;; *) echo "unknown host"; exit 1;; esac
  W="AntCat chat: grouped write $TAG"; }
hold() { hostvars
  # one line per AntCat run (two tags may be in flight, as on 29 Nov); any other line is someone else's hold
  if [ -e $H ] && grep -qv '^AntCat chat: grouped write ' $H; then echo "$(hostname) is held: $(grep -v '^AntCat chat: grouped write ' $H | head -1). Stopped."; exit 1; fi; }
sethold() { hold; grep -qxF "$W" $H 2>/dev/null || echo "$W" >> $H; }
dropold() { hostvars; grep -vxF "$W" $H > $H.new || true; if [ -s $H.new ]; then mv $H.new $H; else rm -f $H.new; rm -v $H; fi; }
# a large set prints its first 30 written groups, then every held or error line and the totals (27 Nov 2026: 10,759 groups)
# the "detail" lines (21 Dec 2026: what a record reads afterwards) follow their group and are not counted as groups
short() { awk '/^  (written|would_write) detail /{if (n<=30) print; next} /^  (written|would_write) /{n++; if (n<=30) print; else if (n==31) print "  ... (written groups after the first 30 not shown; totals below)"; next} {print}'; }
verify() { printf '%s  %s\n' $RMD5 apply_grouped_changes.rb $IMD5 $TAG.tsv $SMD5 $TAG.env | md5sum -c; chmod 644 apply_grouped_changes.rb $TAG.tsv $TAG.env $TAG.canary.env; [ ! -f $TAG.ten.env ] || chmod 644 $TAG.ten.env; }
case $STEP in
  holdcheck) hold; echo "$(hostname): free or held by this tag" ;;
  staging)
    test "$(hostname)" = antcat-staging; sethold
    verify; echo "-- staging check"; run -e MODE=check; echo "-- staging write"; run -e MODE=write ;;
  prodcheck)
    test "$(hostname)" = antcat-prod; sethold; echo "production hold set: $H"
    D=/var/backups/antcat-db/antcat-manual-pre-$TAG.sql.gz
    (umask 077 && docker exec antcat-db sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction antcat' 2>/dev/null | gzip > $D)
    gzip -t $D; ls -l $D
    verify; run -e MODE=check
    F="$(grep '^apply_grouped_changes_check_' $TAG.files | tail -1)"
    cut -f1,2,3,6,7,8 "$F" | awk 'NR<=41' | cut -c1-170   # awk reads to the end: head would end the pipe early (SIGPIPE under pipefail stopped the run of 27 Nov)
    [ "$(wc -l < "$F")" -gt 41 ] && { echo "  ... $(($(wc -l < "$F") - 41)) more rows in $F; held rows:"; cut -f1,2,3,6,7,8,9 "$F" | grep -v '^would_write' | tail -n +2 | cut -c1-200; } || true ;;
  canary)   test "$(hostname)" = antcat-prod; hold; run -e MODE=write --env-file $T/$TAG.canary.env ;;
  ten)      test "$(hostname)" = antcat-prod; hold; test -s $TAG.ten.env; run -e MODE=write --env-file $T/$TAG.ten.env ;;
  rest)     test "$(hostname)" = antcat-prod; hold; run -e MODE=write ;;
  logs)     test -s $TAG.files || { echo "no logs recorded for $TAG on $(hostname)" >&2; exit 1; }
            tar czf ${TAG}_logs_$(hostname).tgz $TAG.files $(cat $TAG.files); md5sum ${TAG}_logs_$(hostname).tgz | cut -c1-32 ;;
  cleanup)
    hostvars; rm -v $(cat $TAG.files) $TAG.files $TAG.tsv $TAG.env $TAG.canary.env ${TAG}_logs_$(hostname).tgz; rm -fv $TAG.ten.env
    ls $T/*.files 2>/dev/null | grep -q . || rm -v apply_grouped_changes.rb   # the runner stays while another tag still has logs here
    dropold; ls ;;
esac
REMOTE
}

# Refuse if anyone else holds either server, then send the files.
for h in $ST $PR; do remote $h holdcheck; done
for h in $ST $PR; do
  scp -q "$RUNNER" $h:$T/apply_grouped_changes.rb; scp -q "$INPUT" $h:$T/$TAG.tsv
  scp -q "$SUMS" $h:$T/$TAG.env; scp -q "$CAN" $h:$T/$TAG.canary.env
  [ -z "$TEN" ] || scp -q "$TENF" $h:$T/$TAG.ten.env
done
rm -f "$CAN" "$TENF"

# FROM=prod: staging was already checked and written by an earlier run of this TAG (its hold file stays set);
# go straight to the production dump and dry run.
if [ "${FROM:-}" = prod ]; then echo "===== 1. STAGING: written by an earlier run of $TAG; skipped (FROM=prod)"
else echo "===== 1. STAGING (check, then write)";                     remote $ST staging; fi
echo "===== 2. PRODUCTION: dump, then dry run (writes nothing)";     remote $PR prodcheck
read -r -p "Write the canary ($CANARY) to production? Type yes: " A
[ "$A" = yes ] || { echo "Stopped. Nothing written to production. Files and the staging hold stay for a rerun."; exit 0; }
echo "===== 3. PRODUCTION CANARY: $CANARY";                          remote $PR canary
echo "Look at $URL"
if [ -n "$TEN" ]; then
  read -r -p "Canary correct? Type yes to write the next groups ($TEN): " B
  [ "$B" = yes ] || { echo "Stopped after the canary. Files and the staging hold stay."; exit 0; }
  echo "===== 3b. PRODUCTION: the TEN groups";                          remote $PR ten
  for g in $(echo "$TEN" | tr ',' ' '); do case "$g" in link_*[0-9]) echo "  https://antcat.org/protonyms/${g#link_}";; esac; done
  read -r -p "These correct? Type yes to write the rest: " B
  [ "$B" = yes ] || { echo "Stopped after the TEN groups. Files and the staging hold stay."; exit 0; }
else
read -r -p "Canary correct? Type yes to write the rest: " B
[ "$B" = yes ] || { echo "Stopped after the canary. Files and the staging hold stay."; exit 0; }
fi
echo "===== 4. PRODUCTION REST (the canary group shows as held)";    remote $PR rest
echo "===== 5. LOGS TO THE MAC"
L=~/antcat/taxonworks_sync/etymology_write_logs; mkdir -p $L
MP=$(remote $PR logs); MS=$(remote $ST logs)
scp -q $PR:$T/${TAG}_logs_antcat-prod.tgz $L/; scp -q $ST:$T/${TAG}_logs_antcat-staging.tgz $L/
test "$(md5 -q $L/${TAG}_logs_antcat-prod.tgz)" = "$MP"; test "$(md5 -q $L/${TAG}_logs_antcat-staging.tgz)" = "$MS"
echo "logs on the Mac, md5 equal: prod $MP staging $MS"
echo "===== 6. CLEANUP";                                             remote $PR cleanup; remote $ST cleanup
echo "===== ALL DONE: $TAG"
