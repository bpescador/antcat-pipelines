# build_tw_adjectives_set4.py -- READ ONLY. The TaxonWorks list for set 4 (29 Nov 2026): part of speech and the three
# forms for the 273 protonyms written by adjectives4abc/adjectives4d_20261129, with each taxon checked against its genus gender
# (valid names and synonyms must agree; obsolete combinations, unavailable names and misspellings keep their spelling).
# Usage: python3 build_tw_adjectives_set4.py EXPORT.jsonl INPUT_ABC.tsv INPUT_D.tsv REVIEW.tsv OUT.tsv
import csv, json, sys
exp, abc, d, rev, out = sys.argv[1:6]
P = {}
for l in open(exp):
    r = json.loads(l); P[r['protonym_id']] = r
ev = {}
for r in csv.DictReader(open(rev), delimiter='\t'):
    ev[int(r['protonym_id'])] = r['evidence']
rows = {}
for f in (abc, d):
    for r in csv.DictReader(open(f), delimiter='\t'):
        rows.setdefault(int(r['record_id']), {})[r['field']] = r['new']
assert len(rows) == 273, len(rows)
cols = ['change','antcat_protonym_id','antcat_protonym_name','authorship','year','part_of_speech','interpretation',
        'masculine','feminine','neuter','antcat_taxon_ids','antcat_current_names','basis','spelling_check']
w = csv.writer(open(out, 'w', newline=''), delimiter='\t', lineterminator='\n'); w.writerow(cols)
mism = 0
for pid in sorted(rows, key=lambda i: P[i]['name']):
    f = rows[pid]; p = P[pid]
    forms = {'masculine': f['masculine_epithet'], 'feminine': f['feminine_epithet'], 'neuter': f['neuter_epithet']}
    names, ids, bad, hist = [], [], [], []
    for t in p['taxa']:
        if t['type'] not in ('Species', 'Subspecies', 'Infrasubspecies'): continue
        ids.append(str(t['id'])); names.append(f"{t['name']} ({t['status']})")
        g = t.get('genus_gender'); ep = t['name'].split()[-1]
        if g in forms and ep != forms[g]:
            if t['status'] in ('valid', 'synonym'): bad.append(f"DISAGREES {t['name']}: genus {g}, form {forms[g]}")
            else: hist.append(t['name'])
    if bad: mism += 1
    basis = ev.get(pid) or 'compound in -ventris (Latin venter, belly), third-declension adjective -is, -is, -e'
    w.writerow(['part_of_speech', pid, p['name'], p['authorship_key'], p['year'], f['gender_agreement_type'],
                f['interpretation_status'], forms['masculine'], forms['feminine'], forms['neuter'],
                ' '.join(ids), '; '.join(names), basis, '; '.join(bad) or ('valid and synonym spellings agree; historical spelling kept: ' + ', '.join(hist) if hist else 'current spellings agree')])
print('rows', len(rows), 'protonyms whose current spelling differs from the form for its genus gender:', mism)
