#!/usr/bin/env python3
"""
japanese_text.py -- page text of Japanese papers from NDLOCR-Lite, with the Latin names from Tesseract.

NDLOCR-Lite (github.com/ndl-lab/ndlocr-lite, National Diet Library of Japan, runs offline on the CPU) reads Japanese
print of the 1920s to 1990s nearly without fault, vertical pages too. It garbles or drops Latin names inside Japanese
lines (Aphaenogaster smythiesii japonica), and it can mix the two columns of a page. So here:
  - horizontal lines are put in order by their place on the page (lines() of ocr_cjk.py); vertical pages keep its order;
  - a run of Latin letters is replaced by what Tesseract read at the same place, only when that has more known words and
    loses no known word of the first reading;
  - known words that only Tesseract read are listed at the end in a line of their own, marked as ours:
    [Also read on this page by a second OCR: ...]. That line helps a search; it is never the author's sentence.
Papers with Japanese only in the title (Pisarski 1969, Andoni 1993) need the language of their text, not this.

  python3 ocr.py --sourcedir IMAGES --output NDL                       (in ndlocr-lite/src; images <ref_id>_p<page>.jpg)
  tesseract IMAGE TSV/<ref_id>_p<page> -l eng -c tessedit_create_tsv=1     (vertical pages: turn the image 90 degrees left)
  python3 literature/japanese_text.py --ndl NDL --tsv TSV --lexicon lexicon.tsv --out OUT
First used 24 Dec 2026: 18 papers, NDLOCR-Lite 339d8e4. --self-test needs no files.
"""
import argparse, csv, glob, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ocr_cjk import lines  # noqa: E402

RUN = re.compile(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ .,;:'&\-()]*[A-Za-zÀ-ÿ.)]")
SMALL = re.compile(r"\(?[A-Z]\.,?|&|\(|\)|[a-z]{1,3}\.?")
NAME = re.compile(r"\(?[A-Z][A-Za-z\-]+[,.)]*")


def long_words(text):
    return [w.lower() for w in re.findall(r'[^\W\d_]{4,}', text) if w.isascii()]


def score(text, lexicon):
    return sum(len(w) if w in lexicon else -len(w) for w in long_words(text))


def width(text):
    return sum(1 if ord(c) < 0x2000 else 2 for c in text)


def usable(word, conf, lexicon):
    letters = re.sub('[^A-Za-z]', '', word)
    return word.isascii() and bool((len(letters) >= 3 and (letters.lower() in lexicon or conf >= 80))
                                   or SMALL.fullmatch(word) or (NAME.fullmatch(word) and conf >= 60))


def page_text(ndl_lines, words, lexicon):
    """ndl_lines: dicts of NDLOCR-Lite; words: (left, top, right, bottom, text, confidence) of Tesseract"""
    vertical = sum(x['isVertical'] == 'true' for x in ndl_lines) > len(ndl_lines) / 2
    out = []
    for x in ndl_lines:
        xs, ys = [p[0] for p in x['boundingBox']], [p[1] for p in x['boundingBox']]
        x0, x1, y0, y1, text = min(xs), max(xs), min(ys), max(ys), x['text']
        here = [w for w in words if y0 - 3 <= (w[1] + w[3]) / 2 <= y1 + 3 and x0 - 15 <= (w[0] + w[2]) / 2 <= x1 + 15]
        total = width(text) or 1

        def better(m):
            old = m[0]
            if not long_words(old) and len(old) < 4:
                return old
            a = x0 + (x1 - x0) * width(text[:m.start()]) / total
            z = x0 + (x1 - x0) * width(text[:m.end()]) / total
            slack = 0.04 * (x1 - x0)
            new = ' '.join(w[4] for w in sorted(here) if a - slack <= (w[0] + w[2]) / 2 <= z + slack and usable(w[4], w[5], lexicon))
            if any(w in lexicon and w not in new.lower() for w in long_words(old)):
                return old
            return new + ' ' if long_words(new) and score(new, lexicon) > max(score(old, lexicon), 3) else old
        out.append((y0, y1, x0, x1, text if vertical else RUN.sub(better, text)))
    out = [o for o in out if o[4].strip()]
    text = '\n'.join(o[4] for o in out) if vertical else lines(out)
    flat, more = re.sub(r'\s', '', text.lower()), []
    for w in words:
        c = re.sub(r'[^A-Za-z\-]', '', w[4])
        if len(c) > 4 and not c.isupper() and c.lower() in lexicon and w[5] >= 40 and c.lower() not in flat and c not in more:
            more.append(c)
    return text + ('\n[Also read on this page by a second OCR: ' + ' '.join(more) + ']' if more else '')


def tsv_words(path):
    with open(path, encoding='utf-8') as f:
        for r in csv.DictReader(f, delimiter='\t', quoting=csv.QUOTE_NONE):
            if r['level'] == '5' and r['text'].strip() and float(r['conf']) >= 30:
                left, top, w, h = (int(r[k]) for k in ('left', 'top', 'width', 'height'))
                yield left, top, left + w, top + h, r['text'], float(r['conf'])


def self_test():
    box = lambda a, b, c, d: [[a, b], [a, d], [c, b], [c, d]]
    line = lambda t, y: dict(boundingBox=box(0, y, 1000, y + 20), isVertical='false', text=t)
    lexicon = {'smythiesi', 'japonica', 'famelica', 'emeryi', 'vollenhovia'}
    words = [(200, 0, 380, 20, 'smythiesi', 90.0), (390, 0, 560, 20, 'japonica', 90.0), (10, 90, 200, 110, 'emeryi', 90.0)]
    got = page_text([line('種名の確定した smythievievijaponica として取り扱い', 0)], words, lexicon)
    assert 'smythiesi japonica' in got and 'vievi' not in got and '取り扱い' in got, got
    assert got.endswith('second OCR: emeryi]'), got
    kept = page_text([line('つまり famelica smythi である', 0)], [(200, 0, 380, 20, 'smythiesi', 90.0)], lexicon)
    assert 'famelica' in kept, kept      # a word read well is never lost
    print('self-test ok')


def main():
    if '--self-test' in sys.argv:
        return self_test()
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for x in ('ndl', 'tsv', 'lexicon', 'out'):
        a.add_argument('--' + x, required=True)
    o = a.parse_args()
    lexicon = {l.split('\t')[0].strip() for l in open(o.lexicon, encoding='utf-8')}
    os.makedirs(o.out, exist_ok=True)
    for path in sorted(glob.glob(os.path.join(o.ndl, '*.json'))):
        name = os.path.basename(path)[:-5]
        tsv = os.path.join(o.tsv, name + '.tsv')
        if not os.path.exists(tsv):
            print('no Tesseract reading, left out:', name)
            continue
        with open(path, encoding='utf-8') as f, open(os.path.join(o.out, name + '.txt'), 'w', encoding='utf-8') as g:
            g.write(page_text(json.load(f)['contents'][0], list(tsv_words(tsv)), lexicon))


if __name__ == '__main__':
    main()
