#!/usr/bin/env python3
"""A8 kind 1: protonyms whose AntCat material reads "holotype (?)" while AntWeb has syntypes.
For each, find the original description in the Mac literature library and pull the passage
around the name (type material, locality, specimen counts). READ ONLY.
  python3 a8_kind1_evidence.py ADDS.csv COMPLETENESS.jsonl TYPEINFO.jsonl LIBRARY OUT.tsv [--ids FILE]
--ids FILE: one protonym id per line; takes those protonyms instead of the kind 1 rows.
"""
import csv, json, re, sqlite3, sys, unicodedata, os
csv.field_size_limit(10**9)
adds, comp, typ, lib, out = sys.argv[1:6]
fold = lambda s: unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
rows = list(csv.DictReader(open(adds, encoding='utf-8')))
if '--ids' in sys.argv:   # any set of protonyms (A8 kind 2 and later kinds)
    IDS = {l.strip() for l in open(sys.argv[sys.argv.index('--ids') + 1]) if l.strip()}
    rows = [r for r in rows if r['protonym_id'] in IDS]
else:
    rows = [r for r in rows if re.search(r'vs AntCat material holotype \(\?\)', r['review_flags'])]
want = {r['protonym_id'] for r in rows}
C = {}
for l in open(comp, encoding='utf-8'):
    d = json.loads(l)
    if str(d['protonym_id']) in want: C[str(d['protonym_id'])] = d
T = {}
for l in open(typ, encoding='utf-8'):
    d = json.loads(l)
    if str(d['protonym_id']) in want: T[str(d['protonym_id'])] = d
db = sqlite3.connect(os.path.join(lib, 'library.sqlite'))
inlib = {r[0]: r[1] for r in db.execute('select ref_id, pages from refs')}
def page_text(ref, p):
    f = os.path.join(lib, 'pages', str(ref), f'p{p:04d}.txt')
    return open(f, encoding='utf-8', errors='replace').read() if os.path.exists(f) else ''
STEMS = ('orum', 'arum', 'ensis', 'us', 'um', 'is', 'es', 'ae', 'ii', 'a', 'e', 'i')
def stem(w):
    w = fold(w)
    for e in STEMS:
        if w.endswith(e) and len(w) - len(e) >= 4: return w[:-len(e)]
    return w
res = []
for r in rows:
    pid = r['protonym_id']; c = C.get(pid, {}); t = T.get(pid, {})
    ref = c.get('pdf_reference_id') or c.get('authorship_reference_id'); pages = str(c.get('pages') or '')
    ep = (c.get('epithet') or r['protonym'].split()[-1])
    st = stem(ep)
    status, pdfpages, passage = 'not in library', '', ''
    if ref and ref in inlib:
        status = 'name not found'
        n = inlib[ref] or 0
        m = re.match(r'(\d+)', pages); pg = int(m.group(1)) if m else None
        pm = re.match(r'(\d+)', str(c.get('reference_pagination') or '')); start = int(pm.group(1)) if pm else None
        # candidate pdf pages: offset guess first, then every page
        order = []
        if pg and start and c.get('pdf_reference_id') == c.get('authorship_reference_id'):
            g = pg - start + 1
            order += [x for x in (g, g + 1, g - 1, g + 2) if 1 <= x <= n]
        order += [x for x in range(1, n + 1) if x not in order]
        for p in order:
            tx = page_text(ref, p); ft = fold(tx)
            i = ft.find(st)
            if i < 0: continue
            hits = [mm.start() for mm in re.finditer(re.escape(st), ft)]
            # prefer the hit followed by "n. sp", "nov", "sp. n" etc.
            best = next((h for h in hits if re.search(r'(n\.\s*s?p|nov|sp\.\s*n|n\.\s*var|var\.\s*n|st\.\s*n|subsp\.\s*n|r\.\s*n)', ft[h:h + 60])), hits[0])
            nxt = page_text(ref, p + 1) if p < n else ''
            passage = (tx + '\n' + nxt)[max(0, best - 150): best + 2600]
            status = 'found'; pdfpages = f'{p}' + (f'-{p+1}' if nxt else '')
            break
    codes = r['specimen_codes']
    res.append(dict(protonym_id=pid, protonym=r['protonym'], author=t.get('author'), year=t.get('year'),
                    authorship=c.get('authorship_key'), pages=pages, ref_id=ref, status=status, pdf_pages=pdfpages,
                    primary_now=r['primary_now'], secondary_now=r['secondary_now'], codes=codes, flags=r['review_flags'],
                    passage=re.sub(r'\s+', ' ', passage)))
with open(out, 'w', newline='', encoding='utf-8') as f:
    w = csv.DictWriter(f, fieldnames=list(res[0]), delimiter='\t'); w.writeheader(); w.writerows(res)
from collections import Counter
print(len(res), Counter(x['status'] for x in res))
