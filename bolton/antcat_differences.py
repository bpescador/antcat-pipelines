#!/usr/bin/env python3
"""
antcat_differences.py -- the register of history lines AntCat changed on purpose, with the reason. READ ONLY on AntCat.

Why (Brian, 29 Dec 2026): "if you don't document all these changes when we compare with bolton's next version of NGC
we will be wondering why we are missing or are different from bolton". Every line changed, moved or deleted after the
cited paper was read is listed here with what it said before (usually what the NGC says), what it says now and why.
bolton/compare_history.py --decided REGISTER sets these lines apart from the open differences.

  python3 bolton/antcat_differences.py --logs DIR --exports PREFIX [PREFIX ...] --hand HAND.tsv --out REGISTER.tsv
      [--reasons FILE ...] [--current PREFIX]
  --logs      the write logs, *_logs_antcat-prod.tgz and *_logs_prod_*.tgz (apply_grouped_changes_write_*.tsv in them)
  --exports   prefixes of bolton/history_items_export.rb's files, oldest first; they give type, name and reference of a line
  --hand      changes made by hand on the site, same columns as the register (a header and one row per line)
  --reasons   reasons_block*.tsv: a reason per line; else the run's reason in RUNS
  --current   also write the last export with every later logged and hand change applied, under this prefix (to test a
              comparison before the next real export)

A run that is not in RUNS stops the program: give it a date, a reason and who decided first.
"""
import argparse, csv, glob, io, json, os, re, sys, tarfile

csv.field_size_limit(10**9)
COLS = ['date', 'run', 'action', 'item_id', 'protonym_id', 'protonym', 'type', 'other_name', 'object_protonym_id',
        'object_taxon_id', 'old_reference_id', 'old_ref_key', 'old_bolton_key', 'old_pages', 'new_type',
        'new_reference_id', 'new_ref_key', 'new_pages', 'moved_to_protonym_id', 'old_text', 'new_text', 'reason', 'decided']
READ = 'cited page read; '
# run tag -> (date, why the line was changed)
RUNS = {
    'dl_cal_logs_prod_20261122': ('2026-11-22', 'Calyptites: text of the line corrected'),
    'ngc_citations1_20261206': ('2026-12-06', 'citation of the June 2026 NGC added (no difference from Bolton)'),
    'set9_four_20261217': ('2026-12-17', 'text line corrected with the name correction of that set'),
    'brevinodis_20261221': ('2026-12-21', 'lines of the homonyms called brevinodis put on the right name'),
    'dbchecks2_20261221': ('2026-12-21', 'found by the AntCat database scripts'),
    'homonyms3_20261222': ('2026-12-22', "Brian's decisions on the homonym sheet"),
    'types29_20261224': ('2026-12-24', 'type designation line corrected after reading the paper'),
    'types30_20261225': ('2026-12-25', 'type designation line corrected after reading the paper'),
    'types33_20261226': ('2026-12-26', 'type designation line added or corrected after reading the paper'),
    'types34_20261226': ('2026-12-26', 'type designation line corrected after reading the paper'),
    'types39_20261226': ('2026-12-26', 'type designation line added after reading the paper'),
    'types47_20261227': ('2026-12-27', 'type designation line added after reading the paper'),
    'types50_20261227': ('2026-12-27', 'type designation line added after reading the paper'),
    'history_refs_20261228': ('2026-12-28', READ + 'the line cited another paper of the same author'),
    'wrong_paper_20261229': ('2026-12-29', READ + 'the line cited another paper of the same author; the paper now cited has the name on that page'),
    'citations75_20261229': ('2026-12-29', READ + 'wrong paper or wrong page'),
    'pages76_20261229': ('2026-12-29', READ + 'wrong paper or wrong page'),
    'mackay77_20261229': ('2026-12-29', READ + 'Mackay & Mackay 2002: the pages were those of the 2001 manuscript; now the pages of the published book'),
    'stage1_20261229': ('2026-12-29', READ + 'two lines for one paper contradicted each other; the one the page does not support was deleted'),
    'cite_20261229': ('2026-12-29', READ + 'wrong paper or page, or a repeated line whose right twin stays'),
    'cite84_20261229': ('2026-12-29', READ + 'the name stands on the page before or after the one cited'),
    'cite85_20261229': ('2026-12-29', READ + 'page corrected, or the citation belongs to another name and stands there'),
    'cite86_20261229': ('2026-12-29', READ + 'species or subspecies as the page has it; page corrected; or the citation stands on the right name'),
}


def rd(path):
    return list(csv.DictReader(open(path, encoding='utf-8'), delimiter='\t', quoting=csv.QUOTE_NONE))


def plain(s): return re.sub(r'<[^>]*>', '', s or '')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--logs', required=True); ap.add_argument('--exports', nargs='+', required=True)
    ap.add_argument('--hand', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--reasons', nargs='*', default=[]); ap.add_argument('--current')
    a = ap.parse_args()

    ex = [{k: rd(f'{p}_{k}.tsv') for k in ('history_items', 'protonyms', 'references', 'taxa')} for p in a.exports]
    items, P, R, T = {}, {}, {}, {}
    for e in ex:                                     # the newest export that has a record wins
        items.update({h['id']: h for h in e['history_items']})
        P.update({x['id']: plain(x['name']) for x in e['protonyms']})
        R.update({x['id']: x for x in e['references']})
        T.update({x['id']: plain(x['name']) for x in e['taxa']})
    last = {h['id']: dict(h) for h in ex[-1]['history_items']}

    why = {}
    for f in a.reasons:
        for r in csv.reader(open(f, encoding='utf-8'), delimiter='\t', quoting=csv.QUOTE_NONE):
            if len(r) >= 9 and r[2].isdigit(): why[r[2]] = r[8]
            elif len(r) == 3 and r[0].isdigit(): why[r[0]] = r[2]

    runs = {}                                        # run -> its written rows, each once, and the deleted records
    for f in glob.glob(os.path.join(a.logs, '*prod*.tgz')):
        run = re.sub(r'(_logs_antcat-prod)?\.tgz$', '', os.path.basename(f))
        rows, seen, gone = [], set(), {}
        t = tarfile.open(f)
        for m in t.getmembers():
            b = os.path.basename(m.name)
            if b.startswith('deleted_history_item_') and b.endswith('.json'):
                j = json.loads(t.extractfile(m).read().decode()); gone[re.search(r'item_(\d+)_', b)[1]] = j
            if '_write_' in b and b.endswith('.tsv'):
                for r in csv.DictReader(io.StringIO(t.extractfile(m).read().decode()), delimiter='\t', quoting=csv.QUOTE_NONE):
                    if r.get('result') == 'written' and (r.get('kind') or '').startswith(('history_item', 'reference_section')):
                        k = tuple(r.get(c) or '' for c in ('group', 'kind', 'record_id', 'field', 'old', 'new'))
                        if k not in seen: seen.add(k); rows.append(r)
        if rows: runs[run] = (rows, gone)
    unknown = sorted(set(runs) - set(RUNS))
    if unknown: sys.exit('no date and reason in RUNS for: ' + ', '.join(unknown))

    out = []

    def row(run, action, hid, base, **kw):
        op, ot = base.get('object_protonym_id') or '', base.get('object_taxon_id') or ''
        d = dict.fromkeys(COLS, '')
        rid = base.get('reference_id') or ''
        d.update(date=RUNS[run][0], run=run, action=action, item_id=hid, protonym_id=base.get('protonym_id') or '',
                 protonym=P.get(base.get('protonym_id') or '', ''), type=base.get('type') or '',
                 other_name=P.get(op) or T.get(ot) or plain(base.get('text_value')), object_protonym_id=op, object_taxon_id=ot,
                 old_reference_id=rid, old_pages=base.get('pages') or '', reason=why.get(hid) or RUNS[run][1], decided='Brian')
        d.update(kw)
        for s in ('old', 'new'):
            x = R.get(d[s + '_reference_id'], {})
            d[s + '_ref_key'] = plain(x.get('key', ''))
        d['old_bolton_key'] = R.get(d['old_reference_id'], {}).get('bolton_key', '')
        out.append(d)

    order = sorted(runs, key=lambda r: (RUNS[r][0], list(RUNS).index(r)))
    for run in order:
        rows, gone = runs[run]
        by = {}
        for r in rows: by.setdefault((r['kind'], r['record_id']), []).append(r)
        for (kind, rid), rs in by.items():
            cur = last.get(rid) if RUNS[run][0] >= '2026-12-28' else None
            base = dict(items.get(rid, {}))
            if rid in gone: base = {**base, **{k: ('' if v is None else str(v)) for k, v in gone[rid].items() if not isinstance(v, (dict, list))}}
            if kind == 'history_item':
                ch = {r['field']: (r['old'] or '', r['new'] or '') for r in rs}
                old = {**base, **{f: v[0] for f, v in ch.items()}}
                new = {**base, **{f: v[1] for f, v in ch.items()}}
                row(run, 'changed', rid, old, new_type=new['type'] if 'type' in ch else '',
                    new_reference_id=new.get('reference_id') or '', new_pages=new.get('pages') or '')
                if cur is not None: cur.update({f: v[1] for f, v in ch.items()})
            elif kind == 'history_item_delete':
                row(run, 'deleted', rid, base, old_text=(rs[0]['old'] if rs[0]['field'] == 'taxt' else ''))
                if cur is not None: last.pop(rid, None)
            elif kind == 'history_item_move':
                row(run, 'moved', rid, {**base, 'protonym_id': rs[0]['old']}, moved_to_protonym_id=rs[0]['new'],
                    new_reference_id=base.get('reference_id') or '', new_pages=base.get('pages') or '')
            elif kind == 'history_item_taxt':
                for r in rs: row(run, 'text changed', rid, base, old_text=r['old'], new_text=r['new'])
                if cur is not None: cur['taxt'] = rs[-1]['new']
            elif kind in ('history_item_create', 'history_item_add'):
                for n, r in enumerate(rs):
                    if kind == 'history_item_create': s = {**json.loads(r['new']), 'type': r['field']}
                    else: s = dict(x.split('=', 1) for x in r['new'].split(';'))
                    s = {k: str(v) for k, v in s.items()}
                    m = re.search(r'(?:created item|item) (\d+)', r.get('detail') or '')
                    row(run, 'added', m[1] if m else '', {**s, 'protonym_id': rid, 'reference_id': '', 'pages': ''},
                        new_reference_id=s.get('reference_id', ''), new_pages=s.get('pages', ''), new_text=s.get('taxt', ''))
                    if RUNS[run][0] >= '2026-12-28':
                        nid = m[1] if m else f'{run}-{rid}-{n}'
                        last[nid] = {**dict.fromkeys(ex[-1]['history_items'][0], ''), **{k: v for k, v in s.items() if k in ex[-1]['history_items'][0]},
                                     'id': nid, 'protonym_id': rid}
            else:
                for r in rs: row(run, 'references section', rid, {'type': r['kind']}, old_text=r['old'], new_text=r['new'], protonym=r['label'])
    for h in rd(a.hand):
        d = dict.fromkeys(COLS, ''); d.update(h)
        for s in ('old', 'new'): d[s + '_ref_key'] = d[s + '_ref_key'] or plain(R.get(d[s + '_reference_id'], {}).get('key', ''))
        d['old_bolton_key'] = d['old_bolton_key'] or R.get(d['old_reference_id'], {}).get('bolton_key', '')
        d['protonym'] = d['protonym'] or P.get(d['protonym_id'], '')
        d['other_name'] = d['other_name'] or P.get(d['object_protonym_id']) or T.get(d['object_taxon_id'], '')
        out.append(d)
        if d['date'] >= '2026-12-28':
            if d['action'] in ('deleted', 'moved'): last.pop(d['item_id'], None)
            elif d['action'] == 'changed' and d['item_id'] in last:
                last[d['item_id']].update({k: d['new_' + k] for k in ('type', 'reference_id', 'pages') if d['new_' + k]})
            if d['action'] == 'moved':
                x = items[d['item_id']]; last['moved-' + d['item_id']] = {**x, 'id': 'moved-' + d['item_id'], 'protonym_id': d['moved_to_protonym_id']}

    out.sort(key=lambda d: (d['date'], d['run'], d['protonym'], d['item_id']))
    clean = lambda s: re.sub(r'[\t\r\n]+', ' ', s or '')
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write('\t'.join(COLS) + '\n')
        for d in out: f.write('\t'.join(clean(d[c]) for c in COLS) + '\n')
    n = {}
    for d in out: n[d['action']] = n.get(d['action'], 0) + 1
    print(len(out), 'changes in the register:', n, 'from', len(runs), 'runs and', a.hand)
    miss = [d['item_id'] for d in out if d['action'] in ('changed', 'deleted') and not d['protonym_id']]
    print('lines whose name is not known:', len(miss), miss[:10])
    if a.current:
        for k in ('protonyms', 'references', 'taxa'):
            open(f'{a.current}_{k}.tsv', 'w', encoding='utf-8').write(open(f'{a.exports[-1]}_{k}.tsv', encoding='utf-8').read())
        c = list(ex[-1]['history_items'][0])
        with open(f'{a.current}_history_items.tsv', 'w', encoding='utf-8') as f:
            f.write('\t'.join(c) + '\n')
            for h in last.values(): f.write('\t'.join(clean(h.get(x)) for x in c) + '\n')
        print('current state written:', len(last), 'lines, the export had', len(ex[-1]['history_items']))


if __name__ == '__main__':
    main()
