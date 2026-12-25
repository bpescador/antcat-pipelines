#!/usr/bin/env python3
"""
choose_reading.py -- pick the best reading of each page and write it as a set for apply_page_texts.py.

READINGS holds <ref_id>_p<page>.<languages>.txt (new OCR). REASONS is a table ref_id, page, reason:
  spread   the library text is the whole sheet, the PDF page shows half of it: always replaced
  script   read in the wrong script or a language the lexicon does not know (Ukrainian): always replaced
  language the page was read with the wrong language: replaced when the new text is as good in known words
  weak     low score: replaced only when clearly better
A reading is scored by its words of four letters or more: letters of known words minus letters of unknown ones, as a
share of all, and by the letters of known words. Known: in lexicon.tsv (words found in at least 4 papers).
Names the ledger confirmed on the page and the old text has are never lost: such a page keeps the old text and is
listed in names_lost.tsv, to be read from the image.

  python3 choose_reading.py --library ~/antcat/literature --readings DIR --reasons reasons.tsv --lexicon lexicon.tsv \
      --ledger ledger.tsv --out SET
Writes SET/versions.tsv, SET/text/, SET/decisions.tsv (every page, old and new score), SET/names_lost.tsv.
"""
import argparse, collections, csv, glob, os, re, sys

csv.field_size_limit(sys.maxsize)
WORD = re.compile(r'[^\W\d_]{4,}')
GAIN = {'spread': None, 'script': None, 'language': -0.03, 'weak': 0.03}


def score(text, lexicon):
    words = [w.lower() for w in WORD.findall(re.sub(r'(\w)[-\u00ac\u00ad]\s*\n\s*(\w)', r'\1\2', text))]
    known = sum(len(w) for w in words if w in lexicon)
    total = sum(map(len, words))
    return (2 * known - total) / total if total else 0.0, known


def pick(reason, old, readings, lexicon):
    """(language or None, new score, old score); readings is a dict language: text"""
    old_score, old_known = score(old, lexicon)
    scored = sorted(((score(t, lexicon), lang) for lang, t in readings.items()), key=lambda x: (x[0][0], x[0][1]), reverse=True)
    if not scored:
        return None, None, old_score
    (new, known), lang = scored[0]
    if GAIN[reason] is None:
        return (lang if readings[lang].strip() else None), new, old_score
    enough = known >= 0.9 * old_known or new >= old_score + 0.15
    return (lang if enough and new >= old_score + GAIN[reason] else None), new, old_score


def self_test():
    lex = {'dernier', 'article', 'antennes', 'extrémité', 'taille', 'noire'}
    good, bad = 'Taille noire, extrémité antennes article dernier', 'Taille noire, Vextremite antennes article dernier'
    assert pick('language', bad, {'fra': good}, lex)[0] == 'fra'
    assert pick('weak', good, {'eng': bad}, lex)[0] is None
    assert pick('language', good, {'fra': 'Taille'}, lex)[0] is None      # most of the page missing
    assert pick('spread', good + ' ' + good, {'fra': good}, lex)[0] == 'fra'
    print('self-test ok')


def main():
    if '--self-test' in sys.argv:
        return self_test()
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for x in ('library', 'readings', 'reasons', 'lexicon', 'ledger', 'out'):
        a.add_argument('--' + x, required=True)
    o = a.parse_args()
    lib = os.path.expanduser(o.library)
    lexicon = {l.split('\t')[0].strip() for l in open(o.lexicon, encoding='utf-8')}
    names = collections.defaultdict(set)
    for r in csv.DictReader(open(o.ledger, encoding='utf-8'), delimiter='\t'):
        if r.get('ref_id') and r.get('pdf_page', '').isdigit():
            names[r['ref_id'], r['pdf_page']].add(r['name'].split()[-1].lower())
    found = collections.defaultdict(dict)
    for f in glob.glob(os.path.join(o.readings, '*.txt')):
        m = re.match(r'(\d+)_p(\d+)\.(.+)\.txt$', os.path.basename(f))
        if m:
            found[m[1], m[2]][m[3]] = f
    os.makedirs(os.path.join(o.out, 'text'), exist_ok=True)
    versions, log, lost = [], [], []
    for ref, page, reason in csv.reader(open(o.reasons, encoding='utf-8'), delimiter='\t'):
        path = os.path.join(lib, 'pages', ref, f'p{int(page):04d}.txt')
        if not os.path.exists(path) or not found.get((ref, page)):
            log.append((ref, page, reason, 'no reading', '', ''))
            continue
        old = open(path, encoding='utf-8').read()
        texts = {k: open(f, encoding='utf-8').read() for k, f in found[ref, page].items()}
        lang, new, before = pick(reason, old, texts, lexicon)
        flat = lambda t: re.sub(r'[^a-z]', '', t.lower())
        if lang and GAIN[reason] is not None:
            gone = [n for n in names[ref, page] if n in flat(old) and n not in flat(texts[lang])]
            other = [k for k in texts if gone and all(n in flat(texts[k]) for n in names[ref, page] if n in flat(old))]
            if gone and other:
                lang = max(other, key=lambda k: score(texts[k], lexicon)[0])
                gone = [] if score(texts[lang], lexicon)[0] >= before + GAIN[reason] else gone
            if gone:
                lost.append((ref, page, ' '.join(gone)))
                lang = None
        log.append((ref, page, reason, lang or 'keep', '' if new is None else round(new, 3), round(before, 3)))
        if lang:
            versions.append((ref, page, 'visible half read again' if reason == 'spread' else 'read again', lang))
            with open(os.path.join(o.out, 'text', f'{ref}_p{page}.txt'), 'w', encoding='utf-8') as f:
                f.write(texts[lang])
    for name, head, rows in (('versions.tsv', ('ref_id', 'page', 'version', 'lang'), versions),
                             ('decisions.tsv', ('ref_id', 'page', 'reason', 'choice', 'new_score', 'old_score'), log),
                             ('names_lost.tsv', ('ref_id', 'page', 'names'), lost)):
        with open(os.path.join(o.out, name), 'w', encoding='utf-8', newline='') as f:
            w = csv.writer(f, delimiter='\t', lineterminator='\n')
            w.writerow(head)
            w.writerows(rows)
    c = collections.Counter((r[2], 'keep' if r[3] == 'keep' else 'no reading' if r[3] == 'no reading' else 'replace') for r in log)
    print(dict(c), 'names that would be lost:', len(lost))


if __name__ == '__main__':
    main()
