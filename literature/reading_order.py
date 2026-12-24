#!/usr/bin/env python3
"""
reading_order.py -- the text layer of a PDF page in the order it is read.

pdftotext -layout keeps tables, but on a page of two columns it reads straight across both, so every sentence is broken
by the other column. pdftotext without -layout follows the order in the PDF: right in modern papers, often scrambled in
scans. Third way: cut the -layout lines at the gutter and put the columns one after the other. All three have the same
letters. Which one reads best is decided by word pairs: neighbouring words that also stand side by side on the OCR pages
of other papers (Tesseract reads column by column). The -layout text stays unless another is clearly better.

Test, 24 Dec 2026, against an independent OCR of 7,772 pages: of 2,056 pages changed 2,030 were better, 15 the same, 11
worse; 48 pages kept the fault. 16,546 pages of the library were changed.

  python3 reading_order.py --make-pairs --db library.sqlite --pairs pairs.npy     (once; 0.5 GB)
  python3 reading_order.py --self-test
build_library.py uses best_order() when it finds pairs.npy in the library folder.
"""
import argparse, re, sqlite3, sys, zlib

WORD = re.compile(r'[^\W\d_]{2,}')
HYPHEN = re.compile(r'(\w)[-\u00ad\u00ac]\s*\n\s*(\w)')
GAP = re.compile(r'(?<=\S) {2,}(?=\S)')


def pair_codes(text):
    """one 32-bit number for each two neighbouring words, without repeats"""
    import numpy as np
    h = np.array([zlib.crc32(w.encode()) for w in WORD.findall(HYPHEN.sub(r'\1\2', text).lower())], dtype=np.uint64)
    if len(h) < 2:
        return np.zeros(0, np.uint32)
    a, b = h[:-1], h[1:]
    return np.unique(((a * np.uint64(2654435761) + b * np.uint64(40503) + (a >> np.uint64(7)))
                      & np.uint64(0xffffffff)).astype(np.uint32))


def gain(old, new, pairs):
    """known word pairs that only the new text has, less those that only the old text has"""
    import numpy as np
    known = lambda c: int(((pairs[c >> 3] >> (c & 7).astype(np.uint8)) & 1).sum())
    a, b = pair_codes(old), pair_codes(new)
    return known(np.setdiff1d(b, a)) - known(np.setdiff1d(a, b))


def fragments(text):
    """share of the words that stand on lines of one or two words: high where the order is scrambled"""
    lines = [l.split() for l in text.split('\n') if l.strip()]
    return sum(len(l) for l in lines if len(l) <= 2) / max(1, sum(map(len, lines)))


def lines_with(text, test):
    lines = [l for l in text.split('\n') if l.strip()]
    return sum(bool(test(l)) for l in lines) / max(1, len(lines))


def table_row(line):
    parts = re.split(r'\s{2,}', line.strip())
    return len(parts) >= 4 and sum(bool(re.search(r'\d', p)) for p in parts) >= len(parts) / 2


def split_columns(text):
    """a -layout text cut at the gutter; None when it does not look like two columns"""
    lines = [l.expandtabs().rstrip() for l in text.split('\n')]
    full = [l for l in lines if l.strip()]
    if len(full) < 12:
        return None
    lead = lambda l: len(l) - len(l.lstrip())
    lo, hi = min(map(lead, full)), sorted(map(len, full))[int(.9 * len(full))]
    width, free = hi - lo, [0] * (hi + 2)
    for l in full:
        if lead(l) > lo + .3 * width:
            for i in range(lo, min(lead(l), hi + 1)):
                free[i] += 1
        for m in GAP.finditer(l):
            for i in range(m.start(), min(m.end(), hi + 1)):
                free[i] += 1
        for i in range(len(l), hi + 1):
            free[i] += 1
    a, b = int(lo + .33 * width), int(lo + .67 * width)
    if b <= a or max(free[a:b + 1]) < .6 * len(full):
        return None
    best = [i for i in range(a, b + 1) if free[i] >= max(free[a:b + 1]) - 1]
    cut, tol = best[len(best) // 2], .09 * width
    out, left, right, both, wide = [], [], [], 0, 0
    for l in lines:
        if not l.strip():
            left.append('')
        elif len(l) <= cut + tol * .5:
            left.append(l.strip())
        elif lead(l) >= cut - tol:
            right.append(l.strip())
        else:
            gaps = sorted(((max(0, m.start() - cut, cut - m.end()), m.start() - m.end(), m.start(), m.end())
                           for m in GAP.finditer(l)))
            if gaps and gaps[0][0] <= tol:
                left.append(l[:gaps[0][2]].strip())
                right.append(l[gaps[0][3]:].strip())
                both += 1
            else:   # a line across both columns ends the part above it
                out += left + right + [l.strip()]
                left, right, wide = [], [], wide + 1
    if both < 8 or wide > .25 * len(full):
        return None
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(out + left + right)).strip() + '\n'


def best_order(layout, pdf_order, year, pairs):
    """(text, how) for one page; layout is the pdftotext -layout text, pdf_order the text without -layout"""
    if lines_with(layout, table_row) >= .4:
        return layout, ''
    gutter = lines_with(layout, lambda l: re.search(r'\S {3,}\S', l))
    g1 = gain(layout, pdf_order, pairs) if pdf_order.strip() else 0
    good = g1 >= 5 and fragments(pdf_order) < .1 and (year >= 1990 or gutter >= .35)
    cut = split_columns(layout) if gutter >= .3 else None
    g2 = gain(layout, cut, pairs) if cut else 0
    if cut and g2 >= 8 and fragments(cut) < .1 and not (good and g2 <= g1 + 15):
        return cut, 'columns split'
    return (pdf_order, 'reading order') if good else (layout, '')


def make_pairs(db_path, out):
    import numpy as np
    db = sqlite3.connect(f'file:{db_path}?mode=ro&immutable=1', uri=True)
    ocr = {(r, p) for r, p in db.execute("SELECT ref_id, page FROM pages WHERE method = 'ocr'")}
    bits = np.zeros(1 << 29, np.uint8)
    for ref, page, text in db.execute('SELECT ref_id, page, text FROM pages_fts'):
        if (int(ref), int(page)) in ocr and not text.startswith('[AntCat names'):
            c = pair_codes(text)
            np.bitwise_or.at(bits, c >> 3, (1 << (c & 7)).astype(np.uint8))
    np.save(out, bits)


def self_test():
    import numpy as np
    l = 'the worker head is longer than broad'.split(), 'type locality near the river in forest'.split()
    left = [' '.join(l[0][i % 7:] + l[0][:i % 7]) for i in range(14)]
    right = [' '.join(l[1][i % 7:] + l[1][:i % 7]) for i in range(14)]
    layout = '\n'.join(f'{a:<44}{b}' for a, b in zip(left, right))
    want = '\n'.join(left + right)
    assert split_columns(layout).split() == want.split()
    bits = np.zeros(1 << 29, np.uint8)
    c = pair_codes(want)
    np.bitwise_or.at(bits, c >> 3, (1 << (c & 7)).astype(np.uint8))
    text, how = best_order(layout, layout, 1950, bits)
    assert how == 'columns split' and text.split() == want.split(), how
    assert best_order(want, want, 2000, bits)[1] == ''
    print('reading_order self-test: ok')


if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--make-pairs', action='store_true')
    a.add_argument('--db')
    a.add_argument('--pairs')
    a.add_argument('--self-test', action='store_true')
    o = a.parse_args()
    if o.self_test:
        self_test()
    elif o.make_pairs and o.db and o.pairs:
        make_pairs(o.db, o.pairs)
    else:
        sys.exit(__doc__)
