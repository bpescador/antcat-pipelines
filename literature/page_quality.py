#!/usr/bin/env python3
"""
page_quality.py -- score the text of the pages that carry original descriptions, repair the weak ones with
tesseract alone, and list the pages that still need to be read from the image.

Why: Brian, 22 Dec 2026: "we need to find a better way to improve all the scans so that when the big work starts,
we are not held back." On Forel 1915c (125259) p. 335 the library text stopped half way down the page (65% of the
characters wrong); the same scan with its specks removed gave 30%, a new scan 1%. In a random sample of 80 older
description pages 74 read well, and removing specks helped 1, so repairs are tried only on weak pages.

Which pages: from protonym_pdf_check.py's TSV, the page each name is on and the page after it. For a name that was
not found: every page of a short PDF, else the pages around the one expected from the pagination.

For each page
  1. a new OCR of the page image, in the language of the reference, with tesseract's word confidence;
  2. "ok" if the mean confidence is OK_CONF or more, the new text is not far longer than the library's, and every
     name expected on the page is in the library text;
  3. otherwise the repairs: other languages (the title's, Fraktur for old German), specks removed, a larger image,
     another page layout. The best result is kept: most well-read words, then the names found.
Every new text goes to OUT/text/<ref_id>_p<page>.txt. The library, AntCat and the PDFs are never changed.

Status (column `status`)
  ok         the library text can be used as it is
  better     the new text is better than the library's and reads well: a candidate to replace it
  weak       still under OK_CONF, or an expected name is still missing: read the image (OUT/queue_images.tsv)
  sparse     under MIN_WORDS words: a plate, a figure page or a blank page; listed, not queued
  error      the page could not be rendered or read

Confidence is tesseract's own opinion. It finds bad pages; it does not prove that a name is spelled as printed.

Usage (resumable: pages already in OUT/pages.tsv are skipped)
  python3 page_quality.py --library ~/antcat/literature --check CHECK.tsv --out OUT \\
      [--languages ocr_languages.tsv] [--jobs 8] [--max-minutes 600] [--only REF,REF] [--limit N]
  python3 page_quality.py --library ~/antcat/literature --pages PAGES.tsv --out OUT ...
      PAGES.tsv: ref_id, page, names (header; names may be empty). Checked in the order of the file, instead of the
      pages from CHECK.tsv (24 Dec 2026, Brian: check every page, not only the description pages).
  python3 page_quality.py --self-test
Needs tesseract with its languages, pdftoppm, and python with numpy and opencv-python-headless.
"""
import argparse, collections, csv, difflib, os, re, sqlite3, subprocess, sys, tempfile, time, unicodedata
from concurrent.futures import ProcessPoolExecutor, FIRST_COMPLETED, wait

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
csv.field_size_limit(sys.maxsize)

OK_CONF = 85        # mean word confidence of a page that reads well (Forel 1915c: 90 to 93 on clean pages, 50 on p. 335)
GOOD_WORD = 80      # a word at or above this counts as well read
MIN_WORDS = 25      # fewer words than this: a plate or a blank page
SPECK = 12          # connected spots of ink smaller than this many pixels (300 dpi) are specks
SHORT_PDF = 12      # a PDF of up to this many pages is checked whole when a name was not found in it
MAX_SIDE = 5000     # pixels; larger page images are reduced
FIELDS = ['ref_id', 'page', 'ref_key', 'year', 'status', 'conf_first', 'conf_best', 'words_best', 'good_words_first',
          'good_words_best', 'specks', 'best', 'names', 'names_in_library', 'names_in_best', 'library_method',
          'library_lang', 'library_chars', 'best_chars', 'agreement', 'note']
TITLE_LANG = {'chi_sim': 'chi_sim+chi_tra+eng', 'jpn': 'jpn+eng', 'kor': 'kor+eng', 'rus': 'rus+eng'}


def fold(s):
    s = (s or '').lower().replace('æ', 'ae').replace('œ', 'oe').replace('ß', 'ss').replace('ſ', 's')
    return re.sub(r'[^a-z]', '', unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode())


def size(text):
    return len(re.sub(r'\s', '', text))


def names_in(text, names):
    t = fold(text)
    return [n for n in names if fold(n) and fold(n) in t]


def agreement(a, b):
    """share of words two texts have in common, in order; 0 to 1"""
    x, y = re.findall(r'\w+', a.lower()), re.findall(r'\w+', b.lower())
    return difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() if x and y else 0.0


def pages_to_check(rows, n_pages):
    """rows: dicts of protonym_pdf_check.py. n_pages: ref_id -> pages in the PDF. -> {(ref, page): [names]}"""
    out = {}

    def add(ref, page, name=None):
        if 1 <= page <= n_pages.get(ref, 0):
            names = out.setdefault((ref, page), [])
            if name and name not in names:
                names.append(name)

    for r in rows:
        ref, word = r.get('pdf_ref_id') or '', r.get('word') or ''
        if not ref or ref not in n_pages:
            continue
        if (r.get('pdf_page') or '').isdigit():
            page = int(r['pdf_page'])
            on_page = str(page) in re.findall(r'\d+', r.get('name_on_pdf_pages') or '') or not r.get('name_on_pdf_pages')
            add(ref, page, word if on_page or r.get('class') == 'A' else None)
            add(ref, page + 1)
            continue
        if n_pages[ref] <= SHORT_PDF:
            for p in range(1, n_pages[ref] + 1):
                add(ref, p)
            continue
        first = re.search(r'\d+', r.get('pagination') or '')
        cited = r.get('cited_page') or ''
        if first and cited.isdigit() and int(cited) >= int(first.group()):
            centre = int(cited) - int(first.group()) + 1
            for p in range(centre - 1, centre + 3):
                add(ref, p)
    return out


def pages_from_list(rows, n_pages):
    """rows: dicts with ref_id, page and names, in the order wanted -> {(ref, page): [names]}, pages the PDF has"""
    out = {}
    for r in rows:
        ref, page = r['ref_id'].strip(), int(r['page'])
        if 1 <= page <= n_pages.get(ref, 0):
            out.setdefault((ref, page), (r.get('names') or '').split())
    return out


def languages_for(method_lang, title_lang, year, have):
    """the OCR languages to try, the likeliest first; only those tesseract has"""
    old = 0 < year < 1941
    first = []
    for lang in (method_lang, TITLE_LANG.get(title_lang, title_lang)):
        if not lang or lang == '?':
            continue
        first.append(lang)
    if not first:
        first = ['eng+deu+fra+ita+spa']
    out = []
    for lang in first:
        out.append(lang)
        if old and lang.split('+')[0] in ('deu', 'frk'):
            out += ['deu_latf', 'frk', 'deu']
    # Latin diagnoses in old papers. Not with French: fra+lat scored higher on Forel 1915c and Santschi 1918b but
    # lost the accents (trés, téte for très, tête; 22 Dec 2026)
    if old and not any(x in y for x in ('rus', 'chi', 'jpn', 'kor', 'fra') for y in out):
        out.append(out[0] + '+lat')
    keep = []
    for lang in out:
        parts = [p for p in dict.fromkeys(lang.split('+')) if p in have]
        if parts and '+'.join(parts) not in keep:
            keep.append('+'.join(parts))
    return keep or ['eng']


def read_tsv(tsv):
    """tesseract's TSV -> mean confidence, words, well-read words"""
    confs = []
    good = 0
    for line in tsv.split('\n')[1:]:
        c = line.split('\t')
        if len(c) != 12 or not c[11].strip():
            continue
        try:
            conf = float(c[10])
        except ValueError:
            continue
        if conf < 0:
            continue
        confs.append(conf)
        if conf >= GOOD_WORD and len(re.findall(r'\w', c[11])) >= 2:
            good += 1
    return (sum(confs) / len(confs) if confs else 0.0), len(confs), good


def ocr(png, lang, psm=None, timeout=150):
    with tempfile.TemporaryDirectory() as tmp:
        base = os.path.join(tmp, 'o')
        cmd = ['tesseract', png, base, '-l', lang, '--dpi', '300'] + (['--psm', str(psm)] if psm else []) + ['txt', 'tsv']
        try:
            subprocess.run(cmd, capture_output=True, timeout=timeout, env=dict(os.environ, OMP_THREAD_LIMIT='1'))
            text = open(base + '.txt', encoding='utf-8', errors='replace').read()
            conf, words, good = read_tsv(open(base + '.tsv', encoding='utf-8', errors='replace').read())
        except (subprocess.TimeoutExpired, OSError):
            return dict(text='', conf=0.0, words=0, good=0)
    return dict(text=text, conf=conf, words=words, good=good)


def better(a, b, names):
    """is result a better than b? More well-read words decide; names found break a near tie."""
    na, nb = len(names_in(a['text'], names)), len(names_in(b['text'], names))
    if na != nb and min(a['good'], b['good']) >= 0.9 * max(a['good'], b['good']):
        return na > nb
    # a page read as noise can hold many "words": weigh the well-read words by the page's mean confidence
    return a['good'] * a['conf'] > b['good'] * b['conf'] * 1.02


def remove_specks(gray, size=SPECK):
    import cv2
    import numpy as np
    level, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    ink = (gray <= level).astype('uint8')
    n, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    area = stats[:, cv2.CC_STAT_AREA]
    small = area < size
    small[0] = False
    if size > SPECK:
        # accents, dots and commas are marks of this size too, close to a letter: keep those (12 px is 1 mm)
        letters = (~small)[labels] & (ink > 0)
        near = cv2.dilate(letters.astype('uint8'), np.ones((25, 13), 'uint8')) > 0
        touching = np.zeros(n, bool)
        touching[np.unique(labels[near & (ink > 0)])] = True
        small &= ~touching | (area < SPECK)
    out = gray.copy()
    out[small[labels]] = 255
    return out, int(small.sum())


def check_page(job):
    import cv2
    ref, page, names, info, lib_root, out_dir, have = job
    row = dict.fromkeys(FIELDS, '')
    row.update(ref_id=ref, page=page, ref_key=info['key'], year=info['year'], names=' '.join(names),
               library_method=info['method'], library_lang=info['lang'])
    try:
        lib_text = open(os.path.join(lib_root, 'pages', ref, f'p{page:04d}.txt'), encoding='utf-8', errors='replace').read()
    except OSError:
        lib_text = ''
    lib_names = names_in(lib_text, names)
    row.update(names_in_library=len(lib_names), library_chars=size(lib_text))
    try:
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, 'p')
            subprocess.run(['pdftoppm', '-cropbox', '-r', '300', '-gray', '-png', '-f', str(page), '-l', str(page), '-singlefile',
                            os.path.join(lib_root, 'pdf', ref + '.pdf'), base], check=True, timeout=180, capture_output=True)
            png = base + '.png'
            gray = cv2.imread(png, 0)
            if max(gray.shape) > MAX_SIDE:
                f = MAX_SIDE / max(gray.shape)
                gray = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
                cv2.imwrite(png, gray)
            langs = languages_for(info['lang'], info['title_lang'], info['year'], have)
            first = dict(ocr(png, langs[0]), how=langs[0])
            best = first
            fine = first['conf'] >= OK_CONF and len(names_in(first['text'], names)) == len(names)
            if not fine:
                clean, specks = remove_specks(gray)
                row['specks'] = specks
                clean_png = base + '_clean.png'
                cv2.imwrite(clean_png, clean)

                def attempt(image, lang, psm, label):
                    nonlocal best
                    r = dict(ocr(image, lang, psm), how=label)
                    if better(r, best, names):
                        best = r

                for lang in langs[1:4]:
                    attempt(png, lang, None, lang)
                lang = best['how']
                attempt(clean_png, lang, None, lang + ', specks removed')
                if best['conf'] < OK_CONF or len(names_in(best['text'], names)) < len(names):
                    heavy, _ = remove_specks(gray, SPECK * 3)
                    heavy_png = base + '_heavy.png'
                    cv2.imwrite(heavy_png, heavy)
                    attempt(heavy_png, lang, None, lang + ', larger loose specks removed')
                    attempt(clean_png, lang, 6, lang + ', specks removed, one block')
                    if max(gray.shape) < 3000:
                        big = cv2.resize(gray, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
                        big_png = base + '_big.png'
                        cv2.imwrite(big_png, big)
                        attempt(big_png, lang, None, lang + ', enlarged')
    except Exception as e:                                        # noqa: BLE001  one bad page must not stop the night
        row.update(status='error', note=re.sub(r'\s+', ' ', str(e))[:120])
        return row
    best_names = names_in(best['text'], names)
    chars = size(best['text'])
    row.update(conf_first=round(first['conf']), conf_best=round(best['conf']), words_best=best['words'],
               good_words_first=first['good'], good_words_best=best['good'], best=best['how'],
               names_in_best=len(best_names), best_chars=chars, agreement=round(agreement(lib_text, best['text']), 2))
    reads_well = best['conf'] >= OK_CONF
    # the library's text is cut off or missing when a page that reads well gives far more text
    library_whole = size(lib_text) >= 0.8 * chars
    shorter = chars < 0.7 * size(lib_text)
    if best['words'] < MIN_WORDS and not names:
        row['status'] = 'sparse'
    elif reads_well and len(best_names) == len(names) and not shorter:
        # a text layer has no confidence of its own: it is trusted when it agrees with a page that reads well
        same = row['agreement'] >= 0.80
        row['status'] = 'ok' if len(lib_names) == len(names) and library_whole and same else 'better'
    else:
        row['status'] = 'weak'
        missing = [n for n in names if n not in best_names and n not in lib_names]
        row['note'] = 'not found: ' + ' '.join(missing) if missing else 'low confidence' if not reads_well else \
            'new text much shorter than the library text' if shorter else 'name only in the library text'
    path = os.path.join(out_dir, 'text', f'{ref}_p{page}.txt')
    with open(path + '.part', 'w', encoding='utf-8') as f:
        f.write(best['text'])
    os.replace(path + '.part', path)
    return row


def recovered(out_dir, rows):
    """names protonym_pdf_check.py did not find, looked for in the new text of the same PDF -> names_recovered.tsv"""
    texts = collections.defaultdict(dict)
    for f in os.listdir(os.path.join(out_dir, 'text')):
        m = re.fullmatch(r'(\d+)_p(\d+)\.txt', f)
        if m:
            texts[m.group(1)][int(m.group(2))] = os.path.join(out_dir, 'text', f)
    lost = [r for r in rows if not (r.get('pdf_page') or '').isdigit() and r.get('word') and texts.get(r.get('pdf_ref_id'))]
    found = 0
    cache = {}
    with open(os.path.join(out_dir, 'names_recovered.tsv'), 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh, delimiter='\t', lineterminator='\n')
        w.writerow(['protonym_id', 'name', 'word', 'pdf_ref_id', 'ref_key', 'cited_page', 'found_on_pdf_pages'])
        for r in lost:
            hits = []
            for p, path in sorted(texts[r['pdf_ref_id']].items()):
                if path not in cache:
                    cache[path] = fold(open(path, encoding='utf-8', errors='replace').read())
                if len(fold(r['word'])) >= 5 and fold(r['word']) in cache[path]:
                    hits.append(p)
            found += bool(hits)
            w.writerow([r.get('protonym_id'), r.get('name'), r['word'], r['pdf_ref_id'], r.get('ref_key'), r.get('cited_page'),
                        ' '.join(map(str, hits))])
    return len(lost), found


def summary(out_dir, rows_checked=()):
    with open(os.path.join(out_dir, 'pages.tsv'), newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    n = collections.Counter(r['status'] for r in rows)
    lines = [f'page_quality {time.strftime("%Y-%m-%d %H:%M")}: {len(rows)} pages of {len({r["ref_id"] for r in rows})} references']
    for s, label in (('ok', 'library text can be used as it is'), ('better', 'new text better than the library, reads well'),
                     ('weak', 'read the image (queue_images.tsv)'), ('sparse', 'plate, figure or blank page'), ('error', 'could not be read')):
        lines.append(f'{s:7s}{n[s]:7d} {100 * n[s] / max(len(rows), 1):5.1f}%  {label}')
    for era, lo, hi in (('before 1900', 0, 1900), ('1900-1949', 1900, 1950), ('1950-1999', 1950, 2000), ('from 2000', 2000, 9999)):
        e = collections.Counter(r['status'] for r in rows if lo <= int(r['year'] or 0) < hi)
        lines.append(f'  {era:12s}' + ''.join(f'{s} {e[s]:6d}  ' for s in ('ok', 'better', 'weak', 'sparse', 'error')))
    how = collections.Counter(re.sub(r'^[^,]*', 'language', r['best'], count=1) for r in rows if r['status'] == 'better')
    lines.append('  "better" came from: ' + '; '.join(f'{k} {v}' for k, v in how.most_common()))
    queue = [r for r in rows if r['status'] in ('weak', 'error')]
    queue.sort(key=lambda r: (-(len(r['names'].split())), int(r['conf_best'] or 0)))
    with open(os.path.join(out_dir, 'queue_images.tsv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, FIELDS, delimiter='\t', lineterminator='\n')
        w.writeheader()
        w.writerows(queue)
    lines.append(f'  to read from the image: {len(queue)} pages, {sum(bool(r["names"]) for r in queue)} of them with a name')
    lost, found = recovered(out_dir, rows_checked)
    lines.append(f'  names not found before: {lost}; now in the new text: {found} (names_recovered.tsv)')
    with open(os.path.join(out_dir, 'summary.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print('\n'.join(lines))


def self_test():
    rows = [
        dict(pdf_ref_id='1', word='grandior', pdf_page='2', name_on_pdf_pages='2 3', pagination='335-364', cited_page='335', **{'class': 'A'}),
        dict(pdf_ref_id='1', word='absent', pdf_page='', name_on_pdf_pages='', pagination='335-364', cited_page='350', **{'class': 'E'}),
        dict(pdf_ref_id='2', word='brevis', pdf_page='', name_on_pdf_pages='', pagination='1-3', cited_page='2', **{'class': 'E'}),
        dict(pdf_ref_id='9', word='nopdf', pdf_page='', name_on_pdf_pages='', pagination='1', cited_page='1', **{'class': 'F'}),
    ]
    got = pages_to_check(rows, {'1': 31, '2': 3})
    assert got[('1', 2)] == ['grandior'] and got[('1', 3)] == []
    assert {p for r, p in got if r == '1'} == {2, 3, 15, 16, 17, 18} and {p for r, p in got if r == '2'} == {1, 2, 3}
    listed = [dict(ref_id='2', page='3', names=''), dict(ref_id='1', page='4', names='rufa fusca'), dict(ref_id='1', page='99', names='')]
    assert list(pages_from_list(listed, {'1': 31, '2': 3}).items()) == [(('2', 3), []), (('1', 4), ['rufa', 'fusca'])]
    have = {'eng', 'deu', 'deu_latf', 'fra', 'lat', 'rus'}
    assert languages_for('deu', '?', 1861, have) == ['deu', 'deu_latf', 'deu+lat']
    assert languages_for('jpn+eng', 'fra', 1855, have) == ['eng', 'fra'] and languages_for('fra', '?', 1915, have) == ['fra']
    assert languages_for('', 'rus', 1902, have) == ['rus+eng'] and languages_for('', '?', 1990, have) == ['eng+deu+fra']
    assert names_in('Formica hæma-\ntoda L.', ['haematoda', 'rufa']) == ['haematoda']
    noise, text = dict(text='x', conf=50, good=40, words=300), dict(text='y', conf=90, good=35, words=40)
    assert better(text, noise, []) and not better(noise, text, [])
    assert read_tsv('h\n' + '\t'.join(['5'] * 10 + ['91', 'Formica']) + '\n' + '\t'.join(['5'] * 10 + ['-1', ' '])) == (91.0, 1, 1)
    print('page_quality self-test: ok')


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--library'); a.add_argument('--check'); a.add_argument('--pages'); a.add_argument('--out')
    a.add_argument('--languages', help='TSV with ref_id and title_lang')
    a.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a.add_argument('--max-minutes', type=float, default=600)
    a.add_argument('--only'); a.add_argument('--limit', type=int, default=0)
    a.add_argument('--self-test', action='store_true')
    o = a.parse_args()
    if o.self_test:
        return self_test()
    if not (o.library and o.out and bool(o.check) != bool(o.pages)):
        a.error('--library, --out and one of --check and --pages are needed')
    t0 = time.time()
    lib, out = os.path.expanduser(o.library), os.path.expanduser(o.out)
    if os.path.realpath(out) == os.path.realpath(lib):
        sys.exit('--out must not be the library itself')
    os.makedirs(os.path.join(out, 'text'), exist_ok=True)
    listed = subprocess.run(['tesseract', '--list-langs'], capture_output=True, text=True)
    have = set((listed.stdout + listed.stderr).split())
    print('tesseract languages used here: ' + ' '.join(sorted(have & {'eng', 'deu', 'deu_latf', 'frk', 'fra', 'ita', 'spa', 'por', 'nld', 'lat', 'rus', 'chi_sim', 'chi_tra', 'jpn', 'kor', 'hun'})), flush=True)
    title = {}
    if o.languages:
        for r in csv.DictReader(open(os.path.expanduser(o.languages), encoding='utf-8'), delimiter='\t'):
            title[r['ref_id']] = r['title_lang']
    db = sqlite3.connect('file:' + os.path.join(lib, 'library.sqlite') + '?mode=ro', uri=True)
    refs = {str(r): (c, int(re.search(r'\d{4}', y or '0000').group()) if re.search(r'\d{4}', y or '') else 0, n)
            for r, c, y, n in db.execute('SELECT ref_id, citation, year, pages FROM refs')}
    rows = list(csv.DictReader(open(os.path.expanduser(o.check or o.pages), encoding='utf-8'), delimiter='\t'))
    n_pages = {r: v[2] for r, v in refs.items()}
    pages = pages_to_check(rows, n_pages) if o.check else pages_from_list(rows, n_pages)
    if o.only:
        only = set(o.only.split(','))
        pages = {k: v for k, v in pages.items() if k[0] in only}
    # the language most pages of a reference were OCR'd in, for its text-layer pages too; else guessed from its text
    meta = {(str(r), p): (m, l or '') for r, p, m, l in db.execute('SELECT ref_id, page, method, lang FROM pages')}
    per_ref = collections.defaultdict(collections.Counter)
    for (r, _), (m, l) in meta.items():
        if l:
            per_ref[r][l] += 1
    guessed = {}
    from ocr_pages import language_of

    def ref_language(ref):
        if per_ref[ref]:
            return per_ref[ref].most_common(1)[0][0]
        if ref not in guessed:
            text = ''
            for p in range(1, min(refs[ref][2], 8) + 1):
                try:
                    text += open(os.path.join(lib, 'pages', ref, f'p{p:04d}.txt'), encoding='utf-8', errors='replace').read()
                except OSError:
                    pass
            letters = [c for c in text if c.isalpha()]
            cyr = sum('Ѐ' <= c <= 'ӿ' for c in letters) / max(len(letters), 1)
            han = sum('一' <= c <= '鿿' for c in letters) / max(len(letters), 1)
            guessed[ref] = 'rus+eng' if cyr > 0.2 else 'chi_sim+chi_tra+eng' if han > 0.2 else (language_of(text)[0] or '')
        return guessed[ref]

    done_path = os.path.join(out, 'pages.tsv')
    done = set()
    if os.path.exists(done_path):
        with open(done_path, newline='', encoding='utf-8') as f:
            done = {(r['ref_id'], int(r['page'])) for r in csv.DictReader(f, delimiter='\t')}
    # pages with a name first, so a run that is stopped early has done the most useful ones
    todo = [k for k in pages if k not in done]
    if o.check:
        todo.sort(key=lambda k: (not pages[k], int(k[0]), k[1]))
    if o.limit:
        todo = todo[:o.limit]
    print(f'{len(pages)} pages to check, {len(done)} done before, {len(todo)} to do now, {o.jobs} at a time', flush=True)
    new_file = not os.path.exists(done_path)
    n, i, deadline = 0, 0, t0 + o.max_minutes * 60
    count = collections.Counter()
    with open(done_path, 'a', newline='', encoding='utf-8') as f, ProcessPoolExecutor(max_workers=o.jobs) as pool:
        w = csv.DictWriter(f, FIELDS, delimiter='\t', lineterminator='\n')
        if new_file:
            w.writeheader()
        running = set()
        while i < len(todo) or running:
            while i < len(todo) and len(running) < o.jobs * 3 and time.time() < deadline:
                ref, page = todo[i]
                i += 1
                m, l = meta.get((ref, page), ('missing', ''))
                info = dict(key=refs[ref][0], year=refs[ref][1], method=m, lang=l or ref_language(ref),
                            title_lang=title.get(ref, ''))
                running.add(pool.submit(check_page, (ref, page, pages[(ref, page)], info, lib, out, have)))
            if not running:
                break
            finished, running = wait(running, return_when=FIRST_COMPLETED)
            for fut in finished:
                row = fut.result()
                w.writerow(row)
                f.flush()
                count[row['status']] += 1
                n += 1
                if n % 250 == 0:
                    left = (len(todo) - n) * (time.time() - t0) / n / 60
                    print(f'  {n}/{len(todo)} pages, {int((time.time() - t0) / 60)} min, about {int(left)} min left; {dict(count)}', flush=True)
    print(f'this run: {n} pages in {int((time.time() - t0) / 60)} min' +
          ('; TIME LIMIT REACHED, run the same command again to continue' if i < len(todo) else '; ALL PAGES DONE'))
    summary(out, rows if o.check else ())


if __name__ == '__main__':
    main()
