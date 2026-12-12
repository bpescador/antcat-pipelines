#!/usr/bin/env python3
"""A8 kind 1 workbook: "holotype (?)" in AntCat, syntypes on AntWeb. One row per protonym with the
original description's passage (a8_kind1_evidence.py) and the AntWeb pins. Writes CSV + week.json
for bolton/review_week.py.
  python3 a8_kind1_sheet.py EVIDENCE.tsv ANTWEB.tsv.gz OUTDIR N [--skip-ids FILE] [--part P] [--date 'D Mon YYYY']
"""
import csv, gzip, json, os, re, sys
from collections import Counter
csv.field_size_limit(10**9)
ev, awf, out, N = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
skip = set()
if '--skip-ids' in sys.argv:
    for f_ in sys.argv[sys.argv.index('--skip-ids') + 1].split(','):
        skip |= {l.strip() for l in open(f_) if l.strip()}
PART = int(sys.argv[sys.argv.index('--part') + 1]) if '--part' in sys.argv else 1
DATE = sys.argv[sys.argv.index('--date') + 1] if '--date' in sys.argv else '10 Dec 2026'
rows = [r for r in csv.DictReader(open(ev, encoding='utf-8'), delimiter='\t') if r['protonym_id'] not in skip]
codes = {c.strip().upper() for r in rows for c in r['codes'].split(',') if c.strip()}
aw = {}
with gzip.open(awf, 'rt', encoding='utf-8', errors='replace', newline='') as f:
    rd = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE); H = {h: i for i, h in enumerate(next(rd))}
    G = lambda row, k: row[H[k]] if len(row) > H[k] else ''
    for row in rd:
        c = G(row, 'code').upper()
        if c in codes:
            aw[c] = dict(ts=G(row, 'type_status'), life=G(row, 'life_stage') or G(row, 'caste'), dep=G(row, 'ownedby'),
                         loc=', '.join(x for x in (G(row, 'country'), G(row, 'adm1'), G(row, 'localityname')) if x),
                         coll=G(row, 'collectedby'), img=G(row, 'image_count'))
# order: passage found first; within that by author then year, so one author's habits come together
rank = {'found': 0, 'name not found': 1, 'not in library': 2}
rows.sort(key=lambda r: (rank[r['status']], (r['author'] or ''), r['year'] or '', r['protonym']))
pick = [r for r in rows if r['status'] == 'found'][:N]
outrows = []
for i, r in enumerate(pick, 1):
    pins = []
    for c in [x.strip().upper() for x in r['codes'].split(',') if x.strip()]:
        a = aw.get(c, {})
        pins.append(f"{c}: {a.get('ts', '?')}; {a.get('life') or 'caste not given'}; {a.get('dep') or 'no depository'}; "
                    f"{a.get('loc') or 'no locality'}{'; label imaged' if a.get('img') not in ('', '0', None) else ''}")
    other = '; '.join(x for x in re.split(r'; ', r['flags']) if 'holotype (?)' not in x)
    p = r['passage']
    outrows.append(dict(n=f"H{i:02d}", protonym_id=r['protonym_id'], protonym=r['protonym'],
                        authorship=f"{r['authorship']}: {r['pages']}", now=r['primary_now'],
                        antweb='\n'.join(pins) + (f"\nAlso flagged: {other}" if other else ''),
                        passage=f"[PDF p. {r['pdf_pages']}] " + (p if len(p) <= 2400 else p[:2399] + '…'),
                        url=f"https://antcat.org/protonyms/{r['protonym_id']}",
                        ref=f"https://antcat.org/references/{r['ref_id']}", min=9))
os.makedirs(out, exist_ok=True)
cols = list(outrows[0])
with open(f'{out}/a8_kind1_rows.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(outrows)
left = len(rows) - len(pick)
spec = {
 'title': f'AntCat for Bradley Reynolds: type specimens, "holotype (?)" against AntWeb syntypes, part {PART} ({DATE})',
 'link_note': 'The first column links to the AntCat protonym. Open a specimen as antweb.org/specimen/CODE; the original description is on the AntCat reference page.',
 'intro': [
  f"These are protonyms whose AntCat type material reads \"holotype (?)\" (Bolton's doubt whether the description was based on one specimen), "
  f"while AntWeb has one or more pins labelled syntype. The linker will not add the AntWeb codes until each is decided. 280 protonyms in all; "
  f"this part (part {PART}) has {len(outrows)} of those whose original description we found in the library, grouped by author.",
  "Each row shows the description as we read it (OCR, so words can be wrong; the PDF is on the AntCat reference page), and every AntWeb pin "
  "with its label status, caste, depository and locality.",
  "The question is one per protonym: was the name based on one specimen (then it is the holotype, and AntWeb's syntype label is wrong) "
  "or on more than one (then they are syntypes, and AntCat's \"holotype (?)\" is replaced)? Code Art. 73.1.2: a holotype only when the "
  "original publication states or implies a single specimen; otherwise all are syntypes (Art. 73.2)."],
 'assumptions': [
  "About 9 minutes a row (similar to your type-status rows, about 10 minutes each).",
  "Signs of one specimen: \"un seul exemplaire\", \"1 ♀\", a single measurement where the author gives ranges elsewhere, \"the type\". "
  "Signs of several: \"plusieurs\", a range of lengths, several localities or nests, more than one pin from the type locality on AntWeb.",
  f"Not in this part: {left} protonyms (the rest of the found descriptions, and those whose description is not in the library or where we "
  f"could not find the name in it). They follow in part {PART + 1}."],
 'days': [dict(tab='Holotype or syntypes', title=f'{len(outrows)} protonyms, "holotype (?)" in AntCat',
    csv=f'{out}/a8_kind1_rows.csv',
    what=["One row per protonym. Read the passage (and the PDF if the passage is cut or the OCR unclear) and the AntWeb pins.",
          "Holotype = the description rests on one specimen. Syntypes = more than one. Unsure = the paper does not say; give your reason in the note.",
          "If a pin on AntWeb is not from the type series at all (another locality, another name on its label), say so in the note."],
    columns=[['n', 'Row', 6], ['protonym', 'Name', 24], ['authorship', 'Original description', 18], ['now', 'AntCat primary now', 40],
             ['antweb', 'AntWeb pins: code, label, caste, depository, locality', 44], ['passage', 'What the description says (OCR)', 70]],
    inputs=[['Verdict', 16, ['Holotype', 'Syntypes', 'Unsure']], ['Note', 34, None]], link='url')]}
json.dump(spec, open(f'{out}/week.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(len(outrows), 'rows;', Counter(r['author'] for r in pick).most_common(8), '; left', left)
