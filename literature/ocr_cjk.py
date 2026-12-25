#!/usr/bin/env python3
"""
ocr_cjk.py -- text of Chinese and Japanese pages with RapidOCR (pip install rapidocr_onnxruntime; runs offline, CPU).

On 7 Chinese pages read by eye it had 2% wrong characters against 17% for Tesseract (24 Dec 2026). It reads Latin
letters worse and runs the words together (Orbigastrulaguchengziensis): give --latin-from a folder with Tesseract texts
of the same pages (<ref_id>_p<page>.txt, chi_sim+eng) and the Latin words come from there (needs edlib). Chinese only:
it reads kana badly, and vertical pages need reading by eye.

  python3 ocr_cjk.py --pdf-dir PDFS --pages pages.tsv --out OUT [--latin-from DIR] [--lexicon words.tsv]
PDFs are <ref_id>.pdf; pages.tsv has ref_id and page, no header. Resumable. Writes <ref_id>_p<page>.txt and .json (the boxes).
"""
import argparse, csv, json, os, re, subprocess, tempfile


def rows_of(boxes):
    """boxes whose middles are within half a line height and that stand beside each other are one line, left to right
    (on a tilted scan two lines can come that close: they lie above each other, so they stay two lines)"""
    rows = []
    for top, bottom, x0, x1, text in sorted(boxes, key=lambda b: b[0] + b[1]):
        middle = (top + bottom) / 2
        beside = rows and all(x1 <= r[0] + 0.02 * (r[1] - r[0]) or x0 >= r[1] - 0.02 * (r[1] - r[0]) for r in rows[-1][1])
        if beside and abs(rows[-1][0] - middle) < 0.5 * (bottom - top):
            rows[-1][1].append((x0, x1, text))
        else:
            rows.append([middle, [(x0, x1, text)]])
    return [' '.join(t for _, _, t in sorted(r[1])) for r in rows]


def lines(boxes):
    """boxes (top, bottom, left, right, text) to text in reading order: on a page of two columns each column is read
    down before the next; a line across both columns (title, wide caption) ends the part above it"""
    if not boxes:
        return ''
    left, right = min(b[2] for b in boxes), max(b[3] for b in boxes)
    width = right - left
    cuts = [left + width * k / 200 for k in range(80, 121)]
    crossing = lambda c: sum(b[2] < c - 0.01 * width and b[3] > c + 0.01 * width for b in boxes)
    cut = min(cuts, key=lambda c: (crossing(c), abs(c - left - width / 2)))
    on_left = [b for b in boxes if b[3] <= cut + 0.01 * width]
    on_right = [b for b in boxes if b[2] >= cut - 0.01 * width]
    wide = [b for b in boxes if b not in on_left and b not in on_right]
    if min(len(on_left), len(on_right)) < 6 or len(wide) > 0.3 * len(boxes):
        return '\n'.join(rows_of(boxes))
    one_edge = lambda starts: max(sum(abs(x - y) < 0.025 * width for x in starts) for y in starts) >= 0.6 * len(starts)
    out, above = [], float('-inf')
    for edge in sorted((b[0] + b[1]) / 2 for b in wide) + [float('inf')]:
        inside = lambda b: above < (b[0] + b[1]) / 2 <= edge
        lefts, rights = [b for b in on_left if inside(b)], [b for b in on_right if inside(b)]
        starts = [b[2] for b in rights]
        # lines of a real column start at one edge; the names at the right of a key's couplets do not, and they stay
        # on the line of their couplet
        column = one_edge(starts if len(starts) >= 5 else [b[2] for b in on_right])
        out += rows_of(lefts) + rows_of(rights) if column else rows_of(lefts + rights)
        out += rows_of([b for b in wide if (b[0] + b[1]) / 2 == edge])
        above = edge
    return '\n'.join(out)


RUN = re.compile(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ .,;:'\-]*[A-Za-zÀ-ÿ]")


def merge_latin(text, tesseract, lexicon=()):
    """Chinese and numbers stay as read here; each run of Latin letters is replaced by the same run of the Tesseract
    text (at most a quarter of its letters different), with its spaces, unless that has fewer known words"""
    import edlib
    known = lambda t: sum(len(w) for w in re.findall(r'[^\W\d_]{4,}', t.lower()) if w in lexicon)
    other = re.sub(r'(\w)[-\u00ad]\s*\n\s*(\w)', r'\1\2', tesseract)
    at = [i for i, c in enumerate(other) if c.isalpha() and ord(c) < 0x250]
    flat = re.sub('[^a-z]', 'x', ''.join(other[i].lower() for i in at))

    def better(m):
        s = m[0]
        q = re.sub('[^a-z]', 'x', ''.join(c.lower() for c in s if c.isalpha()))
        if not 6 <= len(q) <= len(flat):
            return s
        hit = edlib.align(q, flat, mode='HW', task='locations', k=int(.25 * len(q)))
        if hit['editDistance'] < 0:
            return s
        first, last = hit['locations'][0]
        run = re.sub(r'\s+', ' ', other[at[first]:at[last] + 1])
        if re.search(r'[\u3400-\u9fff\d()（）]', run) or len(run) > 1.6 * len(s) + 4:
            return s
        return run if not lexicon or known(run) >= max(known(s), 1) else s
    return RUN.sub(better, text)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--pdf-dir', required=True)
    a.add_argument('--pages', required=True)
    a.add_argument('--out', required=True)
    a.add_argument('--latin-from')
    a.add_argument('--lexicon', help='known words, first column')
    o = a.parse_args()
    from rapidocr_onnxruntime import RapidOCR
    engine = RapidOCR()
    lexicon = {l.split('\t')[0].strip() for l in open(o.lexicon, encoding='utf-8')} if o.lexicon else ()
    os.makedirs(o.out, exist_ok=True)
    for ref, page in csv.reader(open(o.pages, encoding='utf-8'), delimiter='\t'):
        out = os.path.join(o.out, f'{ref}_p{page}.txt')
        if os.path.exists(out):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, 'p')
            subprocess.run(['pdftoppm', '-cropbox', '-gray', '-jpeg', '-singlefile', '-scale-to', '2200', '-f', page, '-l', page,
                            os.path.join(o.pdf_dir, f'{ref}.pdf'), base], check=True)
            boxes = [(min(p[1] for p in q), max(p[1] for p in q), min(p[0] for p in q), max(p[0] for p in q), t)
                     for q, t, _ in engine(base + '.jpg')[0] or []]
        with open(out[:-4] + '.json', 'w', encoding='utf-8') as f:
            json.dump(boxes, f, ensure_ascii=False)   # kept, so the reading order can be changed without a new run
        text = lines(boxes)
        other = os.path.join(o.latin_from, os.path.basename(out)) if o.latin_from else ''
        if other and os.path.exists(other):
            text = merge_latin(text, open(other, encoding='utf-8').read(), lexicon)
        with open(out, 'w', encoding='utf-8') as f:
            f.write(text)


if __name__ == '__main__':
    main()
