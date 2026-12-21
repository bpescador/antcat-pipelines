#!/bin/bash
# test_run_grouped_write.sh -- runs the remote steps of run_grouped_write.sh against two fake servers (fake hostname
# and docker, temporary folders), in the order of 29 Nov 2026: tag D written on staging and stopped after its production
# dry run, tag A run to the end, then D resumed. Checks that A's cleanup leaves D's logs and hold lines alone, that D's
# logs come back from both servers, that both servers end clean, and that anyone else's hold stops a run. Run by smoke.sh.
set -euo pipefail
cd "$(dirname "$0")"; M=$(mktemp -d); trap 'rm -rf "$M"' EXIT; mkdir -p $M/bin
sed -n "/<<'REMOTE'$/,/^REMOTE$/p" run_grouped_write.sh | sed '1d;$d' > $M/remote.sh
printf '#!/bin/bash\necho "$MOCKHOST"\n' > $M/bin/hostname
cat > $M/bin/docker <<'D'
#!/bin/bash
if printf '%s\n' "$@" | grep -q mysqldump; then echo "-- dump"; exit 0; fi
mode=check; for a in "$@"; do case $a in MODE=*) mode=${a#MODE=};; esac; done
u=$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n'); f=apply_grouped_changes_${mode}_$u.tsv
printf 'result\tgroup\nwould_write\tG\n' > "$MOCKT/$f"; echo "  groups would_write 1"; echo "Wrote /app/tmp/$f"
D
chmod +x $M/bin/*
for h in antcat-staging antcat-prod; do mkdir -p $M/$h/tmp $M/$h/root
  sed -e "s|T=/var/www/antcat-2/tmp|T=$M/$h/tmp|" -e "s|/root/antcat-|$M/$h/root/antcat-|g" -e "s|/var/backups/antcat-db|$M/$h/root|" $M/remote.sh > $M/remote_$h.sh
  echo rb > $M/$h/tmp/apply_grouped_changes.rb
  for t in tagA tagD; do echo "in $t" > $M/$h/tmp/$t.tsv; echo S=1 > $M/$h/tmp/$t.env; echo ONLY=G > $M/$h/tmp/$t.canary.env; done; done
m() { md5sum | cut -c1-32; }; R=$(echo rb | m); S=$(echo S=1 | m)
step() { MOCKHOST=$1 MOCKT=$M/$1/tmp PATH=$M/bin:$PATH bash $M/remote_$1.sh $2 $3 $(echo "in $3" | m) $R $S > $M/last 2>&1 || { cat $M/last; echo "FAIL: $1 $2 $3"; exit 1; }; }
step antcat-staging staging tagD; step antcat-prod prodcheck tagD
for s in "antcat-staging holdcheck" "antcat-prod holdcheck" "antcat-staging staging" "antcat-prod prodcheck" "antcat-prod canary" "antcat-prod rest" "antcat-prod logs" "antcat-staging logs" "antcat-prod cleanup" "antcat-staging cleanup"; do step $s tagA; done
for h in antcat-staging antcat-prod; do
  [ "$(cat $M/$h/root/antcat-*-hold)" = "AntCat chat: grouped write tagD" ] || { echo "FAIL: $h hold after A"; exit 1; }
  [ "$(wc -l < $M/$h/tmp/tagD.files)" -ge 1 ] && test -f $M/$h/tmp/apply_grouped_changes.rb || { echo "FAIL: $h D logs or runner gone after A"; exit 1; }; done
for s in "antcat-prod canary" "antcat-prod rest" "antcat-prod logs" "antcat-staging logs"; do step $s tagD; done
[ "$(tar tzf $M/antcat-staging/tmp/tagD_logs_antcat-staging.tgz | grep -c '^apply_grouped_changes_')" = 2 ] || { echo "FAIL: D staging logs"; exit 1; }
step antcat-prod cleanup tagD; step antcat-staging cleanup tagD
[ -z "$(ls -A $M/antcat-prod/tmp $M/antcat-staging/tmp | grep -v ':$' | grep .)" ] && ! ls $M/antcat-*/root/antcat-*-hold 2>/dev/null || { echo "FAIL: servers not clean"; exit 1; }
echo "AntWeb chat: deploy" > $M/antcat-prod/root/antcat-prod-hold
if MOCKHOST=antcat-prod MOCKT=$M/antcat-prod/tmp PATH=$M/bin:$PATH bash $M/remote_antcat-prod.sh holdcheck tagX x $R $S > /dev/null 2>&1; then echo "FAIL: foreign hold ignored"; exit 1; fi
# the optional TEN step (17 Dec 2026): written between canary and rest, its env file removed by the cleanup
rm -f $M/antcat-prod/root/antcat-prod-hold
for h in antcat-staging antcat-prod; do echo rb > $M/$h/tmp/apply_grouped_changes.rb; echo "in tagT" > $M/$h/tmp/tagT.tsv; echo S=1 > $M/$h/tmp/tagT.env; echo ONLY=G > $M/$h/tmp/tagT.canary.env; done
echo ONLY=G2,G3 > $M/antcat-prod/tmp/tagT.ten.env
for s in "antcat-staging staging" "antcat-prod prodcheck" "antcat-prod canary" "antcat-prod ten" "antcat-prod rest" "antcat-prod logs" "antcat-staging logs" "antcat-prod cleanup" "antcat-staging cleanup"; do step $s tagT; done
[ -z "$(ls -A $M/antcat-prod/tmp $M/antcat-staging/tmp | grep -v ':$' | grep .)" ] || { echo "FAIL: servers not clean after a TEN run"; exit 1; }
rm -f $M/antcat-prod/tmp/tagU.ten.env; echo rb > $M/antcat-prod/tmp/apply_grouped_changes.rb
if MOCKHOST=antcat-prod MOCKT=$M/antcat-prod/tmp PATH=$M/bin:$PATH bash $M/remote_antcat-prod.sh ten tagU x $R $S > /dev/null 2>&1; then echo "FAIL: ten ran without its env file"; exit 1; fi
rm -f $M/antcat-prod/tmp/apply_grouped_changes.rb $M/antcat-prod/root/antcat-prod-hold
# the output of a large set: 30 groups with their detail lines, never 15 groups because details were counted (21 Dec 2026)
eval "$(grep '^short() ' run_grouped_write.sh)"
G=$(for i in $(seq 1 40); do printf '  would_write g%s (1 rows) \n  would_write detail %s: reads so\n' $i $i; done; echo '  held g41 (1 rows) why'); O=$(echo "$G" | short)
[ "$(echo "$O" | grep -c '^  would_write g')" = 30 ] && [ "$(echo "$O" | grep -c ' detail ')" = 30 ] && echo "$O" | grep -q '^  held g41' || { echo "FAIL: detail lines crowd out groups"; exit 1; }
echo "run_grouped_write remote steps: OK"
