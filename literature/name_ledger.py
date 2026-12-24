#!/usr/bin/env python3
"""
name_ledger.py -- one row for every protonym, saying how its original description was located, and none left out.

Why: Brian, 23 Dec 2026: "for the type and etymology work ... we really need to find them all or the whole process
will fall apart." On 23 Dec 33 names the software had not found were looked for by eye: all 33 are printed on the
cited page. They were missed for small capitals, names split across a line, a margin or two pages, long s, ligatures,
accents, hyphens, short names and Roman page numbers. This script knows those cases, and it says "confirmed" only on
strict evidence; everything else is a row to be read by eye.

Evidence, strictest first (column `state`)
  text      the name, whole and exactly spelled, is on the cited page (or begins there and ends on the next), and the
            position of that page is certain: its printed number is on it, or two other names or page numbers agree
  eye       confirmed by a person or an AI reading the page image (--eye file; it overrules everything else)
  loose     on the cited page, but only with OCR errors allowed, or too short a word to be sure
  beside    whole and exact, on a page next to the cited one
  unplaced  whole and exact in the PDF, but which page is the cited one is not certain
  elsewhere whole and exact in the PDF, away from the cited page
  missing   not found in the text of the PDF
  no_pdf    no PDF of the reference (or of the work it is part of) in the library
  no_page   a PDF, but no page number in the citation
Only `text` and `eye` are confirmed. `context` says whether the genus, its initial, the species it belongs to, or
"n. sp." stands beside the name: a confirmed name without it (a common word such as "minor") is checked first when a
sample is read by eye. `page_text` is page_quality.py's verdict on the page's text: a confirmed name on a "weak" page
is located, but its text is not fit to be quoted before the image has been read.

Usage
  python3 name_ledger.py --library-db library.sqlite --protonyms PROTONYMS.tsv --quality OUT_OF_PAGE_QUALITY \\
      --out ledger.tsv [--eye eye.tsv]
  python3 name_ledger.py --self-test
Read only for the library. Standard library only.
"""
import argparse, collections, csv, os, re, sqlite3, sys, unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from page_locator import edit_distance_le, NEW_SPECIES_RE  # noqa: E402

csv.field_size_limit(sys.maxsize)
LIG = str.maketrans({'œ': 'oe', 'Œ': 'Oe', 'æ': 'ae', 'Æ': 'Ae', 'ß': 'ss', 'ﬁ': 'fi', 'ﬂ': 'fl', 'ﬀ': 'ff', 'ſ': 's', 'ø': 'o', 'ł': 'l'})
ROMAN = re.compile(r'(?=[ivxlcdm])(m{0,3})(cm|cd|d?c{0,4})(xc|xl|l?x{0,4})(ix|iv|v?i{0,4})$')
# rows that add_confirmed_names.py puts into the search index: our words, never evidence
MARK = '[AntCat names located on this page by the name ledger'
FIELDS = ['protonym_id', 'name', 'word', 'ref_id', 'ref_key', 'cited_pages', 'pdf_ref_id', 'state', 'pdf_page',
          'expected_pdf_pages', 'page_evidence', 'context', 'page_text', 'other_pages', 'note']


def fold(s):
    s = unicodedata.normalize('NFKD', (s or '').translate(LIG))
    return ''.join(c for c in s if not unicodedata.combining(c)).lower()


def spellings(word):
    """the word and its umlaut spellings: AntCat's moebii is printed möbii, which folds to mobii"""
    w = re.sub(r'[^a-z]', '', fold(word))
    out = [w]
    for a, b in (('ae', 'a'), ('oe', 'o'), ('ue', 'u')):
        if a in w:
            out.append(w.replace(a, b))
    return list(dict.fromkeys(out))


def roman(s):
    s = s.lower().replace('j', 'i')
    m = ROMAN.match(s)
    if not m or not s:
        return None
    val = {'i': 1, 'v': 5, 'x': 10, 'l': 50, 'c': 100, 'd': 500, 'm': 1000}
    total = 0
    for i, c in enumerate(s):
        total += -val[c] if i + 1 < len(s) and val[s[i + 1]] > val[c] else val[c]
    return total


def cited(pages):
    """first page of a citation -> ('a', 296) arabic, ('r', 46) Roman, or None. 'cix, fig. 3' is Roman 109, not 3"""
    m = re.match(r'\s*(?:pp?\.\s*)?\[?\(?([ivxlcdmj]+)\b', pages or '', re.I)
    if m and roman(m.group(1)):
        return 'r', roman(m.group(1))
    m = re.search(r'(?<![\w.])(\d+)', re.sub(r'\b(figs?|pls?|plates?|tabs?|text-figs?|tafel|taf)\.?\s*[\d, -]+', ' ', pages or '', flags=re.I))
    return ('a', int(m.group(1))) if m else None


def edge_labels(text):
    """printed page numbers in the first and last three lines -> {('a', n), ('r', n)}"""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    edge = lines[:3] + lines[-3:] if len(lines) > 6 else lines
    out = set()
    for line in edge:
        for m in re.finditer(r'(?<![\w/.,:-])(\d{1,4})(?![\w/,:-]|\.\d)', line):
            if int(m.group(1)):
                out.add(('a', int(m.group(1))))
        for m in re.finditer(r'(?<![\w.])([ivxlcdm]{1,9}|[IVXLCDM]{1,9})(?![\w])', line):
            if len(m.group(1)) > 1 and roman(m.group(1)):
                out.add(('r', roman(m.group(1))))
    return out


def numbers_from_neighbours(labels, n_pages, reach=8, need=3):
    """the printed number of each page from the numbers read on it and around it: (kind, number) -> [pages].
    For long works and extracts, where one offset does not hold from cover to cover."""
    out = collections.defaultdict(list)
    for p in range(1, n_pages + 1):
        for kind in 'ar':
            v = collections.Counter()
            for q in range(max(1, p - reach), min(n_pages, p + reach) + 1):
                for k, n in labels.get(q, ()):
                    if k == kind:
                        v[n - q] += 1
            best = v.most_common(2)
            if best and best[0][1] >= need and (len(best) == 1 or best[0][1] >= 1.5 * best[1][1]) and p + best[0][0] > 0:
                out[(kind, p + best[0][0])].append(p)
    return out


class Page:
    __slots__ = ('raw', 'words', 'joined')

    def __init__(self, texts):
        self.raw = [fold(t) for t in texts if t.strip()]
        self.words = set()
        for t in self.raw:
            t = re.sub(r'-\s*\n\s*', '', t.replace('\u00ad', ''))
            self.words.update(re.findall(r'[a-z]+', t))
        self.joined = [re.sub(r'[^a-z]', '', t) for t in self.raw]


def has(page, forms):
    """'exact' | 'joined' | ''   joined: letters run together, for split and hyphenated names; long words only"""
    if page is None:
        return ''
    if any(f in page.words for f in forms):
        return 'exact'
    if any(len(f) >= 7 and f in j for f in forms for j in page.joined):
        return 'joined'
    return ''


def split_over(a, b, forms):
    """a name that starts at the foot of page a and ends at the head of page b: gra- | hamstownensis"""
    if a is None or b is None:
        return False
    for f in forms:
        for i in range(2, len(f) - 1):
            if any(re.search(r'(?<![a-z])' + f[:i] + r'\s*-\s*\W*(\w{0,12}\W+){0,6}$', t) for t in a.raw) and \
               any(re.search(r'(?<![a-z])' + f[i:] + r'(?![a-z])', t[:400]) for t in b.raw):
                return len(f) >= 6
    return False


def loosely(page, forms):
    if page is None:
        return False
    for f in forms:
        # long s read as f, and the pairs tesseract confuses most
        plain = lambda s: re.sub('[fs]', 's', s.replace('ii', 'u').replace('rn', 'm').replace('cl', 'd'))
        if len(f) >= 4 and any(plain(w) == plain(f) for w in page.words):
            return True
        k = 2 if len(f) >= 9 else 1 if len(f) >= 5 else 0
        if k and any(abs(len(w) - len(f)) <= k and edit_distance_le(w, f, k) for w in page.words):
            return True
    return False


def context(page, forms, name):
    """does the genus, its initial, the species, or 'n. sp.' stand beside the name?"""
    parts = [re.sub(r'[^a-z]', '', p) for p in fold(re.sub(r'\b(subsp|var|st|r|f|nat|ab|morph)\.', ' ', name)).split()]
    others = [p for p in parts[:-1] if len(p) > 2]
    for t in page.raw if page else ():
        t = re.sub(r'-\s*\n\s*', '', t)
        for f in forms:
            for m in re.finditer(r'(?<![a-z])' + f + r'(?![a-z])', t):
                before, after = t[max(0, m.start() - 90):m.start()], t[m.end():m.end() + 60]
                if any(o in before for o in others) or NEW_SPECIES_RE.search(before[-30:] + after) or \
                   (parts and re.search(r'(?<![a-z])' + parts[0][:1] + r'[a-z]{0,4}\.\s*(\([^)]*\)\s*)?$', before)):
                    return True
    return False


def ledger_for_pdf(names, texts, quality, n_pages, pagination):
    """names: protonym rows of one PDF. texts: page -> [texts]. Yields (row, result dict)."""
    pages = {p: Page(t) for p, t in texts.items()}
    labels = {p: set().union(*(edge_labels(t) for t in ts)) if ts else set() for p, ts in texts.items()}
    votes = {'a': collections.Counter(), 'r': collections.Counter()}
    for p, ls in labels.items():
        for kind, n in ls:
            votes[kind][n - p] += 1
    found = {}
    for r in names:
        forms = spellings(r['word'])
        found[r['protonym_id']] = (forms, {p: h for p, pg in pages.items() if (h := has(pg, forms))})
        c = cited(r['pages'])
        hits = found[r['protonym_id']][1]
        if c and 0 < len(hits) <= 4 and len(forms[0]) >= 5:
            for p in hits:
                votes[c[0]][c[1] - p] += 1
    good = {}
    for kind, v in votes.items():
        best = v.most_common(2)
        # certain: three votes and clearly ahead of the next offset
        good[kind] = [o for o, k in best[:1] if k >= 3 and k >= 1.5 * (best[1][1] if len(best) > 1 else 0)]
    near = numbers_from_neighbours(labels, n_pages)
    m = re.search(r'(\d+)\s*[-–]\s*(\d+)', pagination or '')
    by_count = None
    if m and int(m.group(2)) - int(m.group(1)) + 1 == n_pages:
        by_count = int(m.group(1)) - 1
    for r in names:
        forms, hits = found[r['protonym_id']]
        c = cited(r['pages'])
        res = dict(state='', pdf_page='', expected_pdf_pages='', page_evidence='', context='', page_text='', note='',
                   other_pages=' '.join(map(str, sorted(hits)[:12])))
        if c is None:
            res['state'] = 'no_page'
            yield r, res
            continue
        kind, n = c
        expected, evidence = [], ''
        for o in good[kind]:
            if 1 <= n - o <= n_pages:
                expected, evidence = [n - o], 'offset'
        around = near.get((kind, n), [])
        if len(around) == 1:
            expected, evidence = around, 'numbers around' + (' and offset' if expected == around else '')
        labelled = [p for p, ls in labels.items() if (kind, n) in ls]
        if len(labelled) == 1 and (not expected or labelled == expected):
            expected, evidence = labelled, 'number on page' + (' and ' + evidence if expected else '')
        elif not expected and kind == 'a' and by_count is not None and 1 <= n - by_count <= n_pages:
            expected, evidence = [n - by_count], 'page count'
        res['expected_pdf_pages'], res['page_evidence'] = ' '.join(map(str, expected)), evidence
        short = len(forms[0]) < 5
        if expected:
            p = expected[0]
            here = hits.get(p, '')
            beside = has(pages.get(p), forms) and context(pages.get(p), forms, r['name'])
            if here == 'exact' and (not short or beside) or here == 'joined':
                res.update(state='text', pdf_page=p)
            elif split_over(pages.get(p), pages.get(p + 1), forms):
                res.update(state='text', pdf_page=p, note='name continues on the next page')
            elif here or loosely(pages.get(p), forms):
                res.update(state='loose', pdf_page=p)
            elif p - 1 in hits or p + 1 in hits:
                res.update(state='beside', pdf_page=p + 1 if p + 1 in hits else p - 1)
            elif hits:
                res['state'] = 'elsewhere'
            else:
                res['state'] = 'missing'
        else:
            res['state'] = 'unplaced' if hits else 'missing'
            if len(hits) == 1:
                res['pdf_page'] = next(iter(hits))
        if res['pdf_page']:
            res['context'] = 'yes' if context(pages.get(res['pdf_page']), forms, r['name']) else 'no'
            res['page_text'] = quality.get(res['pdf_page'], '')
        yield r, res


def self_test():
    assert cited('xlvi') == ('r', 46) and cited('cix, fig. 3') == ('r', 109) and cited('296 (footnote), pl. 1') == ('a', 296)
    assert cited('fig. 12, 45') is None or cited('fig. 12, 45')[0] == 'a'
    assert cited('p. 14') == ('a', 14) and cited('') is None and roman('cxii') == 112 and roman('iiii') == 4 and roman('') is None
    assert spellings('moebii') == ['moebii', 'mobii'] and spellings('Birói') == ['biroi']
    pg = lambda *t: Page(t)
    assert has(pg('Leptogenys diminuto-\nlæviceps For.'), spellings('diminutolaeviceps')) == 'exact'
    assert has(pg('L. diminuto-læviceps'), spellings('diminutolaeviceps')) == 'joined'
    assert has(pg('Aenictus Möbii n. sp.'), spellings('moebii')) == 'exact' and not has(pg('minorem'), ['minor'])
    assert split_over(pg('r. delagoense For. v. gra-\n'), pg('246 A. FOREL\nhamstownensis n. v.'), ['grahamstownensis'])
    assert loosely(pg('F. fufca'), ['fusca']) and not loosely(pg('rufa'), ['fusca'])
    assert context(pg('Formica fusca L.'), ['fusca'], 'Formica fusca') and not context(pg('der kleine minor hier'), ['minor'], 'Atta minor')
    T = {1: ['cover'], 2: ['12\nFormica alpha n. sp.\nx\ny\nz\nq\nw'], 3: ['13\nFormica betula n. sp.\nx\ny\nz\nq\nw'], 4: ['14\nnothing\nx\ny\nz\nq\nw']}
    assert numbers_from_neighbours({5: {('a', 104)}, 6: {('a', 105)}, 8: {('a', 107)}}, 9)[('a', 106)] == [7]
    N = [dict(protonym_id=str(i), name=n, word=n.split()[-1], pages=p) for i, (n, p) in enumerate(
        [('Formica alpha', '12'), ('Formica betula', '13'), ('Formica gammarus', '14'), ('Formica betula', '12'), ('Formica alpha', '14')])]
    got = [x['state'] for _, x in ledger_for_pdf(N, T, {}, 4, '12-14')]
    assert got == ['text', 'text', 'missing', 'beside', 'elsewhere'], got
    print('name_ledger self-test: ok')


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for x in ('--library-db', '--protonyms', '--quality', '--out', '--eye'):
        a.add_argument(x)
    a.add_argument('--self-test', action='store_true')
    o = a.parse_args()
    if o.self_test:
        return self_test()
    db = sqlite3.connect('file:' + o.library_db + '?mode=ro', uri=True)
    n_pages = {str(r): n for r, n in db.execute('SELECT ref_id, pages FROM refs')}
    rows = list(csv.DictReader(open(o.protonyms, encoding='utf-8'), delimiter='\t'))
    by_pdf, out = collections.defaultdict(list), {}
    for r in rows:
        n = re.sub(r'\([^)]*\)', ' ', r['name']).split()
        r['word'] = (n[-1] if n else r['name']) if 'Genus' not in r['name_type'] else r['name'].split()[-1].strip('()')
        ref, nest = r['authorship_reference_id'], r['nesting_reference_id']
        pdf = ref if ref in n_pages else nest if nest in n_pages else ''
        r['pdf_ref_id'] = pdf
        if pdf:
            by_pdf[pdf].append(r)
        else:
            out[r['protonym_id']] = dict(state='no_pdf')
    quality = collections.defaultdict(dict)
    for q in csv.DictReader(open(os.path.join(o.quality, 'pages.tsv'), encoding='utf-8'), delimiter='\t'):
        quality[q['ref_id']][int(q['page'])] = q['status']

    def finish(ref, texts):
        for p in quality[ref]:
            path = os.path.join(o.quality, 'text', f'{ref}_p{p}.txt')
            if os.path.exists(path):
                texts.setdefault(p, []).append(open(path, encoding='utf-8', errors='replace').read())
        pagination = next((r['pagination'] for r in by_pdf[ref] if r['authorship_reference_id'] == ref), '')
        for r, res in ledger_for_pdf(by_pdf[ref], texts, quality[ref], n_pages[ref], pagination):
            out[r['protonym_id']] = res

    # the text of every page once, a PDF's pages together (a corrected page is stored at the end of the index)
    order = sorted((int(ref), int(page), rowid) for rowid, ref, page in db.execute('SELECT rowid, ref_id, page FROM pages_fts'))

    def stored_pages():
        for ref, page, rowid in order:
            text = db.execute('SELECT text FROM pages_fts WHERE rowid = ?', (rowid,)).fetchone()[0]
            if not text.startswith(MARK):
                yield ref, page, text

    current, texts, seen = None, {}, set()
    for ref, page, text in stored_pages():
        ref = str(ref)
        if ref != current:
            if current in by_pdf and texts:
                late = current in seen
                if late:
                    raise SystemExit(f'pages of {current} are stored in two places; read them by reference')
                finish(current, texts)
                seen.add(current)
            current, texts = ref, {}
        if ref in by_pdf:
            texts.setdefault(int(page), []).append(text)
    if current in by_pdf and texts and current not in seen:
        finish(current, texts)
        seen.add(current)
    for ref in set(by_pdf) - seen:
        finish(ref, {})
    if o.eye and os.path.exists(o.eye):
        for e in csv.DictReader(open(o.eye, encoding='utf-8'), delimiter='\t'):
            out[e['protonym_id']] = dict(out.get(e['protonym_id'], {}), state='eye' if e['result'] == 'confirmed' else 'eye_' + e['result'],
                                         pdf_page=e.get('pdf_page', ''), note=e.get('note', ''))
    with open(o.out, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, FIELDS, delimiter='\t', lineterminator='\n', extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow(dict(r, ref_id=r['authorship_reference_id'], ref_key=r['reference_key'], cited_pages=r['pages'],
                            **out[r['protonym_id']]))
    assert len(out) == len(rows), (len(out), len(rows))
    n = collections.Counter(x['state'] for x in out.values())
    print(f'{len(rows)} names, every one with a state')
    for k, v in n.most_common():
        print(f'  {k:10s}{v:7d} {100 * v / len(rows):5.1f}%')
    t = [x for x in out.values() if x['state'] == 'text']
    print('  text, without the genus or "n. sp." beside the name:', sum(x['context'] == 'no' for x in t))
    print('  text, on a page whose text is weak:', sum(x['page_text'] == 'weak' for x in t))


if __name__ == '__main__':
    main()
