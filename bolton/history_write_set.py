#!/usr/bin/env python3
"""
history_write_set.py -- the reviewed input for adding NGC citations that AntCat lacks to existing history lines.
READ ONLY: builds a TSV for gender/apply_grouped_changes.rb (kind history_item_add); writes nothing to AntCat.

  python3 bolton/history_write_set.py history_compare_all.tsv OUT.tsv HELD.tsv

Takes the rows compare_history.py marks "add citation" and keeps only the plain cases:
  - kind is one of Status as species, Subspecies of, Junior synonym of, Senior synonym of, Combination in,
    Unavailable (infrasubspecific) name;
  - AntCat has exactly one line of that kind for that other name (the new item joins it);
  - the reference was resolved by Bolton key or by author, year and letter, and is not older than the name;
  - the pages are plain (digits, commas, hyphens, roman numerals) and the NGC's note, if any, is one AntCat already
    writes after pages: (redescription), (in key), (in list), (in text), (footnote);
  - AntCat does not cite the same paper and page under another kind of the status block (species, subspecies,
    junior synonym): that is a conflict for a person, not an addition;
  - one row per protonym, line and reference.
Everything else goes to HELD.tsv with the reason. One group per protonym, so a protonym's additions are written
together or not at all.
"""
import csv, re, sys
from collections import Counter

csv.field_size_limit(10**9)
KINDS = {'status_as_species', 'subspecies_of', 'junior_synonym_of', 'senior_synonym_of', 'combination_in', 'unavailable_infrasub'}
NOTES = {'', '(redescription)', '(in key)', '(in list)', '(in text)', '(footnote)'}
PAGES = re.compile(r'^[0-9ivxlc]+(?:\s*[,\-–]\s*[0-9ivxlc]+)*$')


def main():
    src, out, held = sys.argv[1:4]
    rows = [r for r in csv.DictReader(open(src, encoding='utf-8'), delimiter='\t') if r['action'] == 'add citation']
    keep, hold, seen = [], [], set()
    for r in rows:
        why = ''
        if r['kind'] not in KINDS: why = 'kind left for a later set'
        elif not r['line_type']: why = 'more than one AntCat line for that name'
        elif r['elsewhere']: why = 'AntCat cites the paper and page under another status'
        elif r['ngc_note'] not in NOTES: why = f"note {r['ngc_note']}"
        elif not PAGES.match(r['ngc_pages']): why = 'pages not plain'
        elif r['ref_year'] and r['protonym_year'] and int(r['ref_year']) < int(r['protonym_year']): why = 'reference older than the name'
        key = (r['protonym_id'], r['line_type'], r['line_object_protonym_id'], r['line_object_taxon_id'], r['ref_id'])
        if not why and key in seen: why = 'same reference twice on the line'
        if why:
            hold.append(dict(r, held=why)); continue
        seen.add(key)
        pages = (r['ngc_pages'] + ' ' + r['ngc_note']).strip()
        spec = ';'.join(f'{k}={v}' for k, v in (('type', r['line_type']), ('object_protonym_id', r['line_object_protonym_id']),
                                                 ('object_taxon_id', r['line_object_taxon_id']), ('reference_id', r['ref_id']),
                                                 ('ref_key', r['ref_key']), ('pages', pages)))
        assert ';' not in pages and '\t' not in spec
        keep.append(dict(group=f"{r['antcat_protonym']} [{r['protonym_id']}]", kind='history_item_add', record_id=r['protonym_id'],
                         label=r['antcat_protonym'], field='citation', old='', new=spec))
    keep.sort(key=lambda k: (k['group'], k['new']))
    cols = ['group', 'kind', 'record_id', 'label', 'field', 'old', 'new']
    with open(out, 'w', newline='', encoding='utf-8') as f:
        f.write('\t'.join(cols) + '\n')
        for k in keep: f.write('\t'.join(k[c] for c in cols) + '\n')
    with open(held, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['held'] + list(rows[0].keys()), delimiter='\t'); w.writeheader(); w.writerows(hold)
    print(f"add citation rows {len(rows)}: write set {len(keep)} rows in {len({k['group'] for k in keep})} groups; held {len(hold)}")
    for k, v in Counter(h['held'].split(' (')[0] for h in hold).most_common(): print(f"  held {v:4d}  {k}")
    for k, v in Counter(re.search(r'type=(\w+)', x['new'])[1] for x in keep).most_common(): print(f"  {v:4d}  {k}")


if __name__ == '__main__':
    main()
