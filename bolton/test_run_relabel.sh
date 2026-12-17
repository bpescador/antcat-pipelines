#!/bin/bash
# test_run_relabel.sh -- runs the remote steps of run_relabel.sh against two fake servers (fake hostname and docker,
# temporary folders). The fake runner keeps a list of 14 "protonyms": a check lists those left, a write removes the
# ones it takes (ONLY, LIMIT or all), one stays held. Checks the order staging, dry run, canary, ten, rest, final,
# logs, cleanup; that the canary id is offered; that the final check finds nothing left; that a rerun keeps the first
# dump; that both servers end clean; and that anyone else's hold stops a run. Run by smoke.sh.
set -euo pipefail
cd "$(dirname "$0")"; M=$(mktemp -d); trap 'rm -rf "$M"' EXIT; mkdir -p $M/bin
sed -n "/<<'REMOTE'$/,/^REMOTE$/p" run_relabel.sh | sed '1d;$d' > $M/remote.sh
printf '#!/bin/bash\necho "$MOCKHOST"\n' > $M/bin/hostname
cat > $M/bin/docker <<'D'
#!/bin/bash
if printf '%s\n' "$@" | grep -q mysqldump; then echo "-- dump $(date +%s%N)"; exit 0; fi
mode=check; only=; limit=; for a in "$@"; do case $a in MODE=*) mode=${a#MODE=};; ONLY=*) only=${a#ONLY=};; LIMIT=*) limit=${a#LIMIT=};; esac; done
S=$MOCKT/../state; test -f $S || seq 101 114 > $S
u=$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n'); f=$MOCKT/relabel_ngc_labels_${mode}_$u.tsv
ids=$(cat $S); [ -n "$only" ] && ids=$(grep -x "$only" $S || true); [ -n "$limit" ] && ids=$(echo "$ids" | head -$limit)
printf 'result\tprotonym_id\tfield\tlabels\tbefore\tafter\tdetail\n' > $f
r=would_relabel; [ $mode = write ] && r=relabelled
for i in $ids; do printf '%s\t%s\tprimary_type_information_taxt\t1\tType-material: x\tPrimary type material: x\t\n' $r $i >> $f; done
printf 'held\t999\t\t0\t\t\tparatypes in the primary field (split by hand)\n' >> $f
if [ $mode = write ]; then for i in $ids; do grep -vx $i $S > $S.n || true; mv $S.n $S; done; fi
echo "MODE=$mode request_uuid=$u candidate protonyms=$(echo $ids | wc -w)"; echo "Wrote /app/tmp/$(basename $f)"; echo "request_uuid=$u"
D
chmod +x $M/bin/*
for h in antcat-staging antcat-prod; do mkdir -p $M/$h/tmp $M/$h/root
  sed -e "s|T=/var/www/antcat-2/tmp|T=$M/$h/tmp|" -e "s|/root/antcat-|$M/$h/root/antcat-|g" -e "s|/var/backups/antcat-db|$M/$h/root|" $M/remote.sh > $M/remote_$h.sh
  echo rb > $M/$h/tmp/relabel_ngc_labels.rb; done
R=$(echo rb | md5sum | cut -c1-32)
step() { MOCKHOST=$1 MOCKT=$M/$1/tmp PATH=$M/bin:$PATH bash $M/remote_$1.sh $2 tagR $R ${3:-} > $M/last 2>&1 || { cat $M/last; echo "FAIL: $1 $2"; exit 1; }; }
step antcat-staging holdcheck; step antcat-prod holdcheck; step antcat-staging staging
step antcat-prod prodcheck; grep -qx 'CANARY_ID=101' $M/last || { cat $M/last; echo "FAIL: canary id not offered"; exit 1; }
grep -q '999  paratypes in the primary field' $M/last || { echo "FAIL: held row not shown"; exit 1; }
D1=$(md5sum < $M/antcat-prod/root/antcat-manual-pre-tagR.sql.gz)
step antcat-prod canary 101; [ "$(wc -l < $M/antcat-prod/state)" = 13 ] || { echo "FAIL: canary wrote more or less than one"; exit 1; }
step antcat-prod prodcheck; [ "$(md5sum < $M/antcat-prod/root/antcat-manual-pre-tagR.sql.gz)" = "$D1" ] || { echo "FAIL: a rerun replaced the first dump"; exit 1; }
step antcat-prod ten; [ "$(wc -l < $M/antcat-prod/state)" = 3 ] || { echo "FAIL: ten"; exit 1; }
if MOCKHOST=antcat-prod MOCKT=$M/antcat-prod/tmp PATH=$M/bin:$PATH bash $M/remote_antcat-prod.sh final tagR $R > /dev/null 2>&1; then echo "FAIL: final passed with protonyms left"; exit 1; fi
step antcat-prod rest; step antcat-prod final; grep -q 'left to relabel: 0 fields' $M/last || { echo "FAIL: final"; exit 1; }
step antcat-prod logs; step antcat-staging logs
[ "$(tar tzf $M/antcat-prod/tmp/tagR_logs_antcat-prod.tgz | grep -c '^relabel_ngc_labels_')" -ge 6 ] || { echo "FAIL: prod logs"; exit 1; }
step antcat-prod cleanup; step antcat-staging cleanup
[ -z "$(ls -A $M/antcat-prod/tmp $M/antcat-staging/tmp | grep -v ':$' | grep .)" ] && ! ls $M/antcat-*/root/antcat-*-hold 2>/dev/null || { ls -A $M/antcat-*/tmp; echo "FAIL: servers not clean"; exit 1; }
test -s $M/antcat-prod/root/antcat-manual-pre-tagR.sql.gz || { echo "FAIL: the dump was removed"; exit 1; }
echo "AntWeb chat: deploy" > $M/antcat-prod/root/antcat-prod-hold
if MOCKHOST=antcat-prod MOCKT=$M/antcat-prod/tmp PATH=$M/bin:$PATH bash $M/remote_antcat-prod.sh holdcheck tagX $R > /dev/null 2>&1; then echo "FAIL: foreign hold ignored"; exit 1; fi
echo "run_relabel remote steps: OK"
