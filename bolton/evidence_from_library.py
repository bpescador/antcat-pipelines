#!/usr/bin/env python3
"""
evidence_from_library.py -- check NGC-against-AntCat differences in the cited papers themselves, before a person is
asked. READ ONLY. Runs where the literature library is (Brian's Mac: ~/antcat/literature, one text file per PDF page).

Why (Brian, 6 Dec 2026): the NGC gave Myrmapatetes filicornis as "combination in Brachymyrmex: Fisher et al. 2025: 329"
where the paper and AntCat have Brachyponera. Such slips can be settled from the paper's text, so every difference is
first compared with the OCR text of the cited paper; only what the text does not settle goes to the reviewer.

  python3 evidence_from_library.py history_compare_all.tsv LIBRARY_DIR OUT.tsv

For every row of compare_history.py whose result is "under another name" or "line missing", or that carries a status
conflict, the cited reference's pages are searched for the name itself (the protonym's epithet), the NGC's other name
and AntCat's other name. Words are matched by stem, since OCR and gender endings vary. Output, one row per citation:
  in_library       yes | no (AntCat holds no PDF for that reference in the library)
  ngc_name_pages   PDF pages where the NGC's other name stands within 300 characters of the name itself
  antcat_name_pages  the same for AntCat's other name
  verdict          paper has AntCat's name only | paper has the NGC's name only | paper has both | neither found |
                   name not found in the paper | not in library
  snippet          the closest passage, for reading
A verdict is evidence for a person or a later rule, never an edit by itself: OCR misses words, and "not found" is weak.
"""
import csv, os, re, sys, unicodedata

csv.field_size_limit(10**9)
ENDINGS = ('orum', 'arum', 'ensis', 'ense', 'us', 'um', 'is', 'es', 'ae', 'ii', 'a', 'e', 'i', 'o')


def fold(s):
    return unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()


def stem(word):
    w = re.sub(r'[^a-z]', '', fold(word))
    for e in ENDINGS:
        if w.endswith(e) and len(w) - len(e) >= 4:
            return w[:-len(e)]
    return w


def epithet(name):
    """last lower-case word of a name: 'Iridomyrmex maccooki' -> maccooki; 'mccooki Wheeler' -> mccooki"""
    ws = [w for w in re.sub(r'\([^)]*\)|</?i>|\*', ' ', name or '').replace(';', ' ').split() if re.fullmatch(r"[a-z][a-z\-]+", w)]
    ws = [w for w in ws if w not in ('var', 'subsp', 'st', 'r', 'f', 'nomen', 'oblitum', 'unnecessary', 'replacement', 'name', 'second', 'third', 'fourth')]
    return ws[-1] if ws else ''


def genus_word(name):
    """for a combination: the genus or subgenus word to look for"""
    m = re.search(r'\(([A-Z][a-z]+)\)', name or '')
    if m: return m.group(1)
    ws = [w for w in re.sub(r'</?i>|\*', '', name or '').split() if re.fullmatch(r'[A-Z][a-z]{3,}', w)]
    return ws[0] if ws else ''


def load_pages(lib, rid, cache={}):
    if rid not in cache:
        d = os.path.join(lib, 'pages', rid)
        pages = []
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith('.txt'):
                    t = open(os.path.join(d, f), encoding='utf-8', errors='replace').read()
                    pages.append((int(re.sub(r'\D', '', f) or 0), re.sub(r'-\n(?=[a-z])', '', t)))
        cache[rid] = pages
        if len(cache) > 40: cache.pop(next(iter(cache)))
    return cache[rid]


def near(text, a_rx, b_rx, span=300):
    """[(position, snippet)] where b stands within span characters of a"""
    out = []
    ft = fold(text)
    for m in re.finditer(a_rx, ft):
        lo, hi = max(0, m.start() - span), min(len(ft), m.end() + span)
        b = re.search(b_rx, ft[lo:hi])
        if b:
            s = max(0, min(m.start(), lo + b.start()) - 60); e = min(len(text), max(m.end(), lo + b.end()) + 60)
            out.append((m.start(), ' '.join(text[s:e].split())))
    return out


def main():
    src, lib, out = sys.argv[1:4]
    rows = [r for r in csv.DictReader(open(src, encoding='utf-8'), delimiter='\t')
            if r['result'] in ('under another name', 'line missing') or (r['action'].startswith('add citation') and r.get('elsewhere'))]
    res = []
    for r in rows:
        combo = r['kind'] == 'combination_in'
        own = epithet(r['antcat_protonym'])
        ngc = genus_word(r['target']) if combo else epithet(r['target'])
        ac_name = r['antcat_has'].split(':')[0] if r['antcat_has'] else ''
        ac = (genus_word(ac_name) if combo else epithet(ac_name)) if ac_name else ''
        e = dict(protonym_id=r['protonym_id'], antcat_protonym=r['antcat_protonym'], kind=r['kind'], result=r['result'],
                 ngc_target=r['target'], antcat_other=ac_name, citation=r['citation'], ref_id=r['ref_id'], ref_key=r['ref_key'],
                 in_library='no', ngc_name_pages='', antcat_name_pages='', verdict='not in library', snippet='')
        pages = load_pages(lib, r['ref_id']) if r['ref_id'] else []
        if pages and own:
            e['in_library'] = 'yes'
            own_rx = r'\b' + re.escape(stem(own)) + r'[a-z]{0,5}\b'
            def rx(w): return (r'\b' + re.escape(fold(w)[:max(5, len(w) - 2)]) + r'[a-z]*') if combo else (r'\b' + re.escape(stem(w)) + r'[a-z]{0,5}\b')
            hits_n, hits_a, snip = [], [], ''
            own_seen = False
            for no, text in pages:
                if re.search(own_rx, fold(text)): own_seen = True
                if ngc:
                    h = near(text, own_rx, rx(ngc))
                    if h: hits_n.append(no); snip = snip or f"[p{no}] {h[0][1]}"
                if ac and fold(ac) != fold(ngc):
                    h = near(text, own_rx, rx(ac))
                    if h: hits_a.append(no); snip = snip if (snip and not hits_n) or (snip and hits_n and not h) else (snip or f"[p{no}] {h[0][1]}")
            e['ngc_name_pages'] = ','.join(map(str, hits_n[:8])); e['antcat_name_pages'] = ','.join(map(str, hits_a[:8]))
            if not own_seen: e['verdict'] = 'name not found in the paper'
            elif hits_n and hits_a: e['verdict'] = 'paper has both'
            elif hits_a: e['verdict'] = "paper has AntCat's name only"
            elif hits_n: e['verdict'] = "paper has the NGC's name only" if ac else "paper has the NGC's name with this name"
            else: e['verdict'] = 'neither found near the name'
            e['snippet'] = snip[:600]
        res.append(e)
    with open(out, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(res[0].keys()), delimiter='\t'); w.writeheader(); w.writerows(res)
    from collections import Counter
    print(len(res), 'citations;', dict(Counter(e['verdict'] for e in res)))


if __name__ == '__main__':
    main()
