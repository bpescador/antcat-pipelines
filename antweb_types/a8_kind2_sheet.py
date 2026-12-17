#!/usr/bin/env python3
"""A8 kind 2 workbook: AntCat has a definite holotype in one depository; AntWeb has pins labelled
syntype in another. One row per protonym with the original description's passage
(a8_kind1_evidence.py --ids) and the AntWeb pins. Writes CSV + week.json for bolton/review_week.py.
  python3 a8_kind2_sheet.py select ADDS.csv ANTWEB.tsv.gz IDS_OUT [--ledger LEDGER.tsv]
  python3 a8_kind2_sheet.py sheet EVIDENCE.tsv ANTWEB.tsv.gz OUTDIR N --date 'D Mon YYYY' [--part P] [--skip-ids F1,F2]
select: protonyms flagged "depository differs for a single specimen" whose AntCat material is a
holotype without "(?)" and whose flagged pins are all labelled syntype on AntWeb; protonyms
already in the decision ledger are left out.
"""
import csv, gzip, json, os, re, sys
from collections import Counter
csv.field_size_limit(10**9)
FLAG = re.compile(r'depository differs for a single specimen: AntCat (.+?), AntWeb (.+?) \((\S+?)\)')

def antweb(path, codes):
    aw = {}
    with gzip.open(path, 'rt', encoding='utf-8', errors='replace', newline='') as f:
        rd = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE); H = {h: i for i, h in enumerate(next(rd))}
        G = lambda row, k: row[H[k]] if len(row) > H[k] else ''
        for row in rd:
            c = G(row, 'code').upper()
            if c in codes:
                aw[c] = dict(ts=G(row, 'type_status'), life=G(row, 'life_stage') or G(row, 'caste'), dep=G(row, 'ownedby'),
                             loc=', '.join(x for x in (G(row, 'country'), G(row, 'adm1'), G(row, 'localityname')) if x),
                             img=G(row, 'image_count'))
    return aw

def material(primary):
    m = re.search(r'Primary type material: ([^.]*)', primary)
    return m.group(1) if m else ''

if sys.argv[1] == 'select':
    adds, awf, out = sys.argv[2:5]
    done = set()
    if '--ledger' in sys.argv:
        done = {r['antcat_protonym_id'] for r in csv.DictReader(open(sys.argv[sys.argv.index('--ledger') + 1], encoding='utf-8'), delimiter='\t')}
    rows = [r for r in csv.DictReader(open(adds, encoding='utf-8')) if FLAG.search(r['review_flags'])]
    codes = {m.group(3).upper() for r in rows for m in FLAG.finditer(r['review_flags'])}
    aw = antweb(awf, codes)
    keep = []
    for r in rows:
        mat = material(r['primary_now'])
        if 'holotype' not in mat or '(?)' in mat: continue
        pins = [m.group(3).upper() for m in FLAG.finditer(r['review_flags'])]
        if not all(aw.get(c, {}).get('ts', '').lower().startswith('syntype') for c in pins): continue
        if r['protonym_id'] in done: continue
        keep.append(r['protonym_id'])
    open(out, 'w').write('\n'.join(keep) + '\n')
    print(len(rows), 'flagged;', len(keep), 'holotype in AntCat, syntype pins elsewhere;', len(done), 'ledger ids skipped')
    sys.exit(0)

assert sys.argv[1] == 'sheet', 'first argument: select or sheet'
ev, awf, out, N = sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5])
DATE = sys.argv[sys.argv.index('--date') + 1]
PART = int(sys.argv[sys.argv.index('--part') + 1]) if '--part' in sys.argv else 1
skip = set()
if '--skip-ids' in sys.argv:
    for f_ in sys.argv[sys.argv.index('--skip-ids') + 1].split(','):
        skip |= {l.strip() for l in open(f_) if l.strip()}
rows = [r for r in csv.DictReader(open(ev, encoding='utf-8'), delimiter='\t') if r['protonym_id'] not in skip]
total = len(rows)
aw = antweb(awf, {c.strip().upper() for r in rows for c in r['codes'].split(',') if c.strip()})
rank = {'found': 0, 'name not found': 1, 'not in library': 2}
rows.sort(key=lambda r: (rank[r['status']], (r['author'] or ''), r['year'] or '', r['protonym']))
pick = [r for r in rows if r['status'] == 'found'][:N]
outrows = []
for i, r in enumerate(pick, 1):
    other_dep = {m.group(3).upper(): m.group(2) for m in FLAG.finditer(r['flags'])}
    pins = []
    for c in [x.strip().upper() for x in r['codes'].split(',') if x.strip()]:
        a = aw.get(c, {})
        pins.append(f"{c}: {a.get('ts', '?')}; {a.get('life') or 'caste not given'}; {a.get('dep') or 'no depository'}"
                    f"{' (NOT the AntCat depository)' if c in other_dep else ''}; {a.get('loc') or 'no locality'}"
                    f"{'; label imaged' if a.get('img') not in ('', '0', None) else ''}")
    p = r['passage']
    outrows.append(dict(n=f"D{i:02d}", protonym_id=r['protonym_id'], protonym=r['protonym'],
                        authorship=f"{r['authorship']}: {r['pages']}", now=r['primary_now'], antweb='\n'.join(pins),
                        passage=f"[PDF p. {r['pdf_pages']}] " + (p if len(p) <= 2400 else p[:2399] + '…'),
                        url=f"https://antcat.org/protonyms/{r['protonym_id']}", min=10))
os.makedirs(out, exist_ok=True)
with open(f'{out}/a8_kind2_rows.csv', 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, fieldnames=list(outrows[0])); w.writeheader(); w.writerows(outrows)
left = len(rows) - len(pick)
spec = {
 'title': f'AntCat for Bradley Reynolds: type specimens, holotype in one museum, AntWeb syntypes in another, part {PART} ({DATE})',
 'link_note': 'The first column links to the AntCat protonym. Open a specimen as antweb.org/specimen/CODE and look at its label image; the original description is on the AntCat reference page.',
 'intro': [
  f"These are protonyms where AntCat records a holotype (no question mark) in one depository, while AntWeb has one or more pins labelled "
  f"syntype in a different depository. Both cannot be right. {total} protonyms of this kind are open; this part (part {PART}) has {len(outrows)} "
  f"of those whose original description we found in the library, grouped by author.",
  "Each row shows AntCat's primary type line, every AntWeb pin (label status, caste, depository, locality; the pins in the other depository "
  "are marked), and the description as we read it (OCR, so words can be wrong; the PDF is on the AntCat reference page).",
  "Unlike the \"holotype (?)\" sheets, Bolton gives the holotype here without doubt, so the question is about the AntWeb pins: what are the "
  "pins in the other museum? The label images and the localities usually decide it."],
 'assumptions': [
  "About 10 minutes a row: read the passage, open the label image of each marked pin, compare its locality and collector with the type locality.",
  "Evidence that counts: the pin's locality, collector and date against the description; the words on its labels (\"Typus\", \"Cotypus\", "
  "a determination label in the author's hand); the number and castes of specimens the description mentions; where the author's material went.",
  f"Not in this part: {left} protonyms of this kind. They follow in part {PART + 1}. Your notes go into our decision record, so nothing "
  f"you settle here is asked again."],
 'days': [dict(tab='Holotype and other pins', title=f'{len(outrows)} protonyms: holotype in AntCat, syntype pins in another museum',
    csv=f'{out}/a8_kind2_rows.csv',
    what=["One row per protonym. Choose what the pins in the other museum are:",
          "Pin is the holotype = the holotype is in the AntWeb depository, AntCat's depository is wrong (say which pin if there are several). "
          "Not type material = other locality, collector or date, or specimens the description does not cover. "
          "Syntypes = the description rests on more than one specimen, so AntCat's \"holotype\" is wrong and these are syntypes. "
          "Paratype or other = type material, but not the name-bearing type (say what). Unsure = give your reason.",
          "The verdict is for the marked pins (the ones in the other museum). In the next two columns give, by code, the pin you take to be the holotype "
          "(wherever it is, also when it is the one in AntCat's museum) and every pin that is not type material. Anything else goes in the note."],
    columns=[['n', 'Row', 6], ['protonym', 'Name', 24], ['authorship', 'Original description', 18], ['now', 'AntCat primary now', 40],
             ['antweb', 'AntWeb pins: code, label, caste, depository, locality', 46], ['passage', 'What the description says (OCR)', 70]],
    inputs=[['Verdict', 20, ['Pin is the holotype', 'Not type material', 'Syntypes', 'Paratype or other', 'Unsure']],
            ['Holotype pin (code), if you can tell', 18, None], ['Pins that are not type material (codes)', 22, None], ['Note', 36, None]], link='url')]}
json.dump(spec, open(f'{out}/week.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(len(outrows), 'rows;', Counter(r['author'] for r in pick).most_common(8), '; left', left)
