#!/usr/bin/env python3
"""
typestatus_week5.py -- Bradley's type week 5 (from 2026-12-07). READ ONLY: day CSVs plus week.json for
bolton/review_week.py; nothing is written to AntCat, AntWeb or TaxonWorks.

  python3 antweb_types/typestatus_week5.py --returned WEEK4_RETURNED.xlsx --merged typestatus_merged.csv \
      --protonyms PROTONYMS.jsonl[.gz] --labels NGC_LABELS.csv --out WEEKDIR
  python3 bolton/review_week.py --spec WEEKDIR/week.json --xlsx WEEK5.xlsx

Days (sized from Bradley's week 4 actual times: 12.5 min per rank-conflict code):
  Day 1, Day 2  the 25 rank-conflict codes left "later" in week 4's All rows tab, one row per protonym
  Day 3, Day 4  AntCat's own space-form labels ("Type depositories:", "Type locality:"): the label rule he agreed on
                10 Nov says each such field should carry a note explaining why primary and secondary cannot be
                split. One row per protonym, with its type notes, so he can say "explained" or give the note.
                Plus the fields the relabel cannot do by rule (paratypes in the primary field).
  All rows      week 4's All rows tab carried over (answers and states), for reference
--protonyms is a fresh bolton/export_protonyms.rb export; --labels is bolton/ngc_labels.py run on that same export.
"""
import argparse, csv, gzip, json, os, re
from collections import OrderedDict
import openpyxl

csv.field_size_limit(10**9)
ANS = ['AntCat', 'AntWeb', 'AntWeb (partially)', 'Unsure']


def rd(p): return list(csv.DictReader(open(p, encoding='utf-8')))


def wr(p, rows, cols):
    with open(p, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore'); w.writeheader(); w.writerows(rows)


def all_rows(xlsx):
    ws = openpyxl.load_workbook(xlsx, read_only=True)['All rows']
    rows = list(ws.iter_rows(values_only=True))
    h = next(i for i, r in enumerate(rows) if r and r[0] == 'State')
    H = rows[h]
    return [dict(zip(H, r)) for r in rows[h + 1:] if r and r[2]]


def main():
    ap = argparse.ArgumentParser()
    for k in ('returned', 'merged', 'protonyms', 'labels', 'out'):
        ap.add_argument('--' + k, required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    op = gzip.open if a.protonyms.endswith('.gz') else open
    P = {}
    for line in op(a.protonyms, 'rt', encoding='utf-8'):
        if line.strip():
            p = json.loads(line); P[str(p['protonym_id'])] = p
    M = {d['code'].upper(): d for d in rd(a.merged)}
    A = all_rows(a.returned)

    # --- Days 1 and 2: rank conflicts left for later
    later = [d for d in A if d['State'] == 'later' and d['Type'] == 'rank']
    by = OrderedDict()
    for d in sorted(later, key=lambda d: (d['AntCat lists it under'] or '', d['Code'])):
        m = M.get(d['Code'].upper())
        assert m, f"code {d['Code']} not in merged"
        pid = m['holding_id']
        by.setdefault(pid, []).append((d, m))
    rank = []
    missing = []
    for pid, items in by.items():
        p = P.get(str(pid))
        if p is None:
            missing.append(pid); continue
        prim, sec = p.get('primary_type_taxt') or '', p.get('secondary_type_taxt') or ''
        codes = [d['Code'] for d, _ in items]
        # still a conflict in today's AntCat? the code must still be in one of the two fields
        where = ['primary' if c.upper() in prim.upper() else 'secondary' if c.upper() in sec.upper() else 'gone' for c in codes]
        rank.append(dict(ref=codes[0], codes=', '.join(f"{c} ({(m['antweb_typestatus'] or '').split(' of ')[0]}; AntCat {w})"
                                                       for (d, m), c, w in zip(items, codes, where)),
                         n=len(codes), protonym=f"{p['name']} ({pid})", antweb_says=items[0][1]['antweb_typestatus'],
                         primary=prim, secondary=sec, gone=';'.join(c for c, w in zip(codes, where) if w == 'gone'),
                         url=items[0][1]['antweb_url'], min=12.5 * len(codes)))
    assert not missing, f"protonyms not in the export: {missing}"
    half, acc, d1 = sum(r['n'] for r in rank) / 2, 0, []
    for r in rank:
        if acc >= half: break
        d1.append(r); acc += r['n']
    d2 = rank[len(d1):]

    # --- Days 3 and 4: space-form labels, one row per protonym
    L = rd(a.labels)
    lab = OrderedDict()
    for x in L:
        if 'space-form label kept' in x['flag'] or 'paratypes in the primary field' in x['flag']:
            lab.setdefault(x['protonym_id'], []).append(x)
    rows = []
    for pid, xs in lab.items():
        p = P[pid]
        notes = p.get('type_notes_taxt') or ''
        kind = 'split by hand' if any('paratypes in the primary' in x['flag'] for x in xs) else 'note check'
        rows.append(dict(ref=pid, kind=kind, protonym=f"{p['name']} ({p.get('author') or ''} {p.get('year') or ''})".strip(),
                         labels='; '.join(sorted({l for x in xs for l in x['labels'].split('; ') if l})),
                         primary=p.get('primary_type_taxt') or '', secondary=p.get('secondary_type_taxt') or '',
                         notes=notes, has_notes='yes' if notes.strip() else 'no',
                         url=f'https://antcat.org/protonyms/{pid}', min=15 if kind == 'split by hand' else 5))
    rows.sort(key=lambda r: (r['kind'] != 'split by hand', r['has_notes'] == 'yes', r['protonym']))
    mid = (len(rows) + 1) // 2
    d3, d4 = rows[:mid], rows[mid:]

    CR = ['ref', 'codes', 'n', 'protonym', 'antweb_says', 'primary', 'secondary', 'gone', 'url', 'min']
    CL = ['ref', 'kind', 'protonym', 'labels', 'primary', 'secondary', 'notes', 'has_notes', 'url', 'min']
    wr(f'{a.out}/day1.csv', d1, CR); wr(f'{a.out}/day2.csv', d2, CR)
    wr(f'{a.out}/day3.csv', d3, CL); wr(f'{a.out}/day4.csv', d4, CL)
    allr = [dict(state=d['State'], type=d['Type'], code=d['Code'], antweb_typestatus=d['AntWeb says'],
                 antcat_holding=d['AntCat lists it under'], answer=d['Your answer'] or '', notes=d['Your notes'] or '',
                 antweb_url=(M.get(d['Code'].upper()) or {}).get('antweb_url', '')) for d in A]
    for r in allr:
        if r['state'] == 'later': r['state'] = 'in this week'
        elif r['state'] == 'in this week': r['state'] = 'answered in week 4'
    wr(f'{a.out}/all_rows.csv', allr, ['state', 'type', 'code', 'antweb_typestatus', 'antcat_holding', 'answer', 'notes', 'antweb_url'])

    n_rank = sum(r['n'] for r in rank)
    rank_cols = [['ref', 'First code', 15], ['codes', 'Codes (AntWeb status; field in AntCat)', 34], ['protonym', 'AntCat protonym', 26],
                 ['antweb_says', 'AntWeb says (first code)', 30], ['primary', 'AntCat primary type', 50],
                 ['secondary', 'AntCat secondary type', 40]]
    lab_cols = [['ref', 'Protonym id', 11], ['kind', 'Task', 12], ['protonym', 'AntCat protonym', 28], ['labels', 'Label(s)', 18],
                ['primary', 'AntCat primary type', 50], ['secondary', 'AntCat secondary type', 40],
                ['notes', 'AntCat type notes', 40], ['has_notes', 'Type notes?', 9]]
    spec = {
        'title': 'AntWeb vs AntCat type status, week 5',
        'link_note': 'On Days 1 and 2 the first column links to the AntWeb specimen; on Days 3 and 4 to the AntCat protonym. '
                     'AntCat protonym ids are in brackets: antcat.org/protonyms/ID.',
        'intro': [
            "Week 4 is done. From your answers: 38 type-status corrections are in TaxonWorks (AntWeb shows them after its nightly "
            "reload); 158 MZSP corrections went to Gabi Camacho for MZSP's own upload; the AntCat fixes you found were made "
            "(Formica aenescens and the cursor subspecies, FANTWEB00055, FOCOL0390, the three paratypes moved to the secondary field). "
            "Michele is checking the CAS specimens where a holotype and paratypes share a pin.",
            "Answers only, as in week 4: we apply TaxonWorks changes from your answers and routine AntCat ones by script.",
            "Days 1 and 2 finish the AntWeb vs AntCat rank conflicts. Days 3 and 4 are the AntCat labels without a hyphen that you "
            "asked to keep in week 3: for each, say whether a type note already explains why the data cannot be split into primary "
            "and secondary, and if not, give the note.",
            "Next: a new sample of the specimen linker (its drafting fixes first), then the NGC history comparison by kind."],
        'assumptions': [
            "Times come from your week 4 actual times: about 12.5 minutes per rank-conflict code. The label rows are new: we "
            "guess 5 minutes each (15 for a field to split by hand); please fill in your actual time."],
        'days': [
            dict(tab=f'Day {i}', title=f'Rank conflicts, {sum(r["n"] for r in rows_)} codes on {len(rows_)} protonyms',
                 csv=f'{a.out}/day{i}.csv',
                 what=["AntWeb and AntCat disagree on whether the specimen is a primary type (holotype, lectotype, syntype) or a "
                       "secondary one (paratype, paralectotype). The codes column says which AntCat field lists each code today.",
                       "One row per protonym. If the codes need different answers, say so in the note."],
                 columns=rank_cols, inputs=[['Correct?', 14, ANS], ['Note (what is right, with the source)', 40, None]],
                 link='url') for i, rows_ in ((1, d1), (2, d2))] + [
            dict(tab=f'Day {i}', title=f'Labels without a hyphen, {len(rows_)} protonyms', csv=f'{a.out}/day{i}.csv',
                 what=["These fields use AntCat's own labels (\"Type depositories:\", \"Type locality:\"), kept where the data cannot "
                       "be split into primary and secondary. You agreed in week 3 that each should carry a note saying why.",
                       "Answer Explained (a type note already says why), Note needed (give the note text), or Split (the data can be "
                       "split after all: give the split). Rows marked \"split by hand\" have paratypes in the primary field.",
                       "Rows without type notes come first."],
                 columns=lab_cols,
                 inputs=[['Answer', 14, ['Explained', 'Note needed', 'Split', 'Unsure']], ['Note text or split', 44, None]],
                 link='url') for i, rows_ in ((3, d3), (4, d4))] + [
            dict(tab='All rows', title='Every type-status row so far, with your answers and what was done', csv=f'{a.out}/all_rows.csv',
                 reference=True,
                 what=["state: corrected in TaxonWorks, sent to an AntWeb uploader, resolved by 8 Nov, answered in week 4, or in this week."],
                 columns=[['state', 'State', 26], ['type', 'Type', 12], ['code', 'Code', 15], ['antweb_typestatus', 'AntWeb says', 34],
                          ['antcat_holding', 'AntCat lists it under', 28], ['answer', 'Your answer', 12], ['notes', 'Your notes', 40]],
                 link='antweb_url')]}
    json.dump(spec, open(f'{a.out}/week.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    gone = [r['gone'] for r in rank if r['gone']]
    print(f"Day 1 {len(d1)} protonyms ({sum(r['n'] for r in d1)} codes); Day 2 {len(d2)} ({sum(r['n'] for r in d2)}); "
          f"rank codes {n_rank}; codes no longer in AntCat's type fields: {gone or 'none'}")
    print(f"Day 3 {len(d3)} protonyms; Day 4 {len(d4)}; split by hand {sum(r['kind'] == 'split by hand' for r in rows)}; "
          f"without type notes {sum(r['has_notes'] == 'no' for r in rows)}")


if __name__ == '__main__':
    main()
