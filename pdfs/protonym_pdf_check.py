#!/usr/bin/env python3
"""
protonym_pdf_check.py -- is every protonym in its reference's PDF, on the cited page? (overnight run on the Mac)

For each protonym: the name (the epithet; for a genus-group name the name itself) is looked for in the text of the
PDF of its authorship reference (or of the nesting reference, for a chapter or a name attributed within another
paper), on the PDF page that matches the cited printed page. The printed-to-PDF page offset of each reference
comes from the page numbers printed on its pages (literature/page_locator.py, 14 Nov 2026).

Where the name is not found, the pages around the expected page are OCR'd again (tesseract, 300 dpi, in the
reference's language) and searched again; the new text is saved, the library is not changed. Then the other
references of the same first author and year in the library are searched: a name found only there points to a
wrong authorship reference.

Classes (column `class`)
  A  on the cited page                      B  on the page before or after the cited page
  C  no page offset found; on one page only  R  found after the new OCR, on or beside the cited page
  D  in the PDF, but not near the cited page (page error, or a second mention)
  W  not in this reference's PDF but in another reference of the same author and year (wrong reference?)
  E  not found (bad OCR, a handwritten or image-only page, or the wrong PDF)
  F  no PDF in the library, or no page cited

Inputs
  --library     ~/antcat/literature
  --protonyms   the TSV of pdfs/protonym_citation_pages_export.rb (protonym_id, name, name_type,
                authorship_reference_id, pages, reference_key, reference_type, pagination, nesting_reference_id ...)
  --references  optional: the TSV of references_pdf_status_export.rb (reference_id, key ...), for the sibling search
  --out         output TSV; also <out>.summary.txt and <out>_ocr/ (new OCR text, <ref>_p<N>.txt)
  --reocr / --no-reocr, --jobs N, --max-minutes M (stops new OCR after M minutes, still writes everything)
Read only for AntCat and the library. Needs pdftoppm and tesseract (as ocr_pages.py).
"""
import argparse, collections, csv, os, re, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'literature'))
import page_locator as PL  # noqa: E402

csv.field_size_limit(sys.maxsize)
DEFAULT_LANG = 'eng+deu+fra+ita+spa'


def name_word(name, name_type):
    """the word to look for: the last word of a species-group name, the name itself above that"""
    n = re.sub(r'\([^)]*\)', ' ', name or '').split()
    if not n:
        return ''
    return n[-1] if 'Species' in (name_type or '') or len(n) > 1 else n[0]


def first_page(pagination):
    m = re.search(r'(\d+)', pagination or '')
    return int(m.group(1)) if m else None


def ref_lang(library_db, ref_id):
    if library_db is None:
        return DEFAULT_LANG
    row = library_db.execute("select lang, count(*) c from pages where ref_id=? and method like 'ocr%' and lang!='' "
                             "group by lang order by c desc limit 1", (int(ref_id),)).fetchone()
    return row[0] if row and row[0] else DEFAULT_LANG


def ocr_task(args):
    pdf, page, lang, outfile = args
    import tempfile
    import ocr_pages as OP
    try:
        with tempfile.TemporaryDirectory() as tmp:
            text = OP.tesseract(OP.render(pdf, page, tmp, 180), lang, 180)
    except Exception as e:                                   # noqa: BLE001  (one bad page must not stop the night)
        return outfile, None, str(e)[:80]
    with open(outfile, 'w', encoding='utf-8') as fh:
        fh.write(text or '')
    return outfile, text, ''


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('--library', required=True)
    ap.add_argument('--protonyms', required=True)
    ap.add_argument('--references')
    ap.add_argument('--out', required=True)
    ap.add_argument('--reocr', dest='reocr', action='store_true', default=True)
    ap.add_argument('--no-reocr', dest='reocr', action='store_false')
    ap.add_argument('--jobs', type=int, default=4)
    ap.add_argument('--max-minutes', type=float, default=600)
    a = ap.parse_args()
    t0 = time.time()
    lib = os.path.expanduser(a.library)
    import sqlite3
    db_path = os.path.join(lib, 'library.sqlite')
    db = sqlite3.connect(db_path) if os.path.exists(db_path) else None
    ocr_dir = a.out + '_ocr'
    os.makedirs(ocr_dir, exist_ok=True)

    with open(a.protonyms, newline='', encoding='utf-8') as fh:
        rows = list(csv.DictReader(fh, delimiter='\t'))
    keys, groups = {}, collections.defaultdict(set)
    if a.references:
        with open(a.references, newline='', encoding='utf-8') as fh:
            for r in csv.DictReader(fh, delimiter='\t'):
                keys[r['reference_id']] = r['key']
    for r in rows:
        keys.setdefault(r['authorship_reference_id'], r['reference_key'])
    for rid, k in keys.items():
        m = re.match(r'(.+?),\s*(\d{4})', k or '')
        if m:
            groups[(m.group(1).strip(), m.group(2))].add(rid)

    cache = {}

    def ref_text(ref_id):
        if ref_id not in cache:
            texts = PL.page_files(lib, ref_id) if ref_id else None
            cache[ref_id] = (PL.RefText(texts), PL.offsets_for(texts)) if texts else (None, [])
            if len(cache) > 400:                              # keep memory bounded on a 25,000-name run
                cache.pop(next(iter(cache)))
        return cache[ref_id]

    # pass 1: the page locator on every protonym
    results = []
    for r in rows:
        rid = r['authorship_reference_id']
        pdf_rid = rid
        ref, offsets = ref_text(rid)
        if ref is None and r.get('nesting_reference_id'):
            pdf_rid = r['nesting_reference_id']
            ref, offsets = ref_text(pdf_rid)
        word = name_word(r['name'], r['name_type'])
        res = PL.locate({'epithet': word, 'authorship_pages': r['pages']}, ref, offsets) if word else \
            dict(confidence='F', cited_page='', pdf_page='', offset='', match='', epithet_pages='')
        res.update(word=word, pdf_rid=pdf_rid if ref is not None else '', cls=res['confidence'], note='',
                   siblings='', pages_after_ocr='')
        results.append((r, res))

    # pass 2: new OCR of the pages around the expected page, where the name was not found there
    tasks = {}
    for r, res in results:
        if res['cls'] not in ('D', 'E') or not res['pdf_rid'] or not res['cited_page']:
            continue
        pdf = os.path.join(lib, 'pdf', res['pdf_rid'] + '.pdf')
        if not os.path.exists(pdf):
            continue
        ref, offsets = ref_text(res['pdf_rid'])
        usable = PL.usable_offsets(offsets)
        cited = int(res['cited_page'])
        if usable:
            centre = cited - usable[0][0]
        else:
            start = first_page(r['nesting_pagination'] if res['pdf_rid'] != r['authorship_reference_id']
                               else r['pagination'])
            centre = cited - start + 1 if start and start <= cited else None
        n_pages = len(ref.texts)
        pages = range(1, n_pages + 1) if n_pages <= 6 else \
            (range(max(1, centre - 1), min(n_pages, centre + 2) + 1) if centre else ())
        lang = ref_lang(db, res['pdf_rid'])
        res['ocr_pages'] = list(pages)
        for p in pages:
            f = os.path.join(ocr_dir, f"{res['pdf_rid']}_p{p}.txt")
            tasks.setdefault(f, (pdf, p, lang, f))
    new_text = {}
    todo = [t for f, t in tasks.items() if not os.path.exists(f)]
    for f in tasks:
        if os.path.exists(f):
            new_text[f] = open(f, encoding='utf-8', errors='replace').read()
    deadline = t0 + a.max_minutes * 60
    stopped = 0
    if a.reocr and todo:
        print(f'new OCR of {len(todo)} pages, {a.jobs} at a time', flush=True)
        with ProcessPoolExecutor(max_workers=a.jobs) as ex:
            futs = []
            for t in todo:
                if time.time() > deadline:
                    stopped += 1
                    continue
                futs.append(ex.submit(ocr_task, t))
            for i, fu in enumerate(as_completed(futs), 1):
                f, text, err = fu.result()
                if text is not None:
                    new_text[f] = text
                if i % 200 == 0:
                    print(f'  {i}/{len(futs)} pages, {int((time.time() - t0) / 60)} min', flush=True)
    for r, res in results:
        if res['cls'] not in ('D', 'E') or not res.get('ocr_pages'):
            continue
        found = []
        for p in res['ocr_pages']:
            t = new_text.get(os.path.join(ocr_dir, f"{res['pdf_rid']}_p{p}.txt"))
            if t and PL.RefText({p: t}).epithet_pages(res['word']):
                found.append(p)
        res['pages_after_ocr'] = ' '.join(map(str, found))
        if found:
            res['cls'] = 'R'

    # pass 3: other references of the same author and year, for names still missing
    for r, res in results:
        if res['cls'] not in ('D', 'E'):
            continue
        k = keys.get(r['authorship_reference_id'], r['reference_key'])
        m = re.match(r'(.+?),\s*(\d{4})', k or '')
        if not m:
            continue
        hits = []
        for sib in sorted(groups[(m.group(1).strip(), m.group(2))]):
            if sib in (r['authorship_reference_id'], res['pdf_rid']):
                continue
            sref, _ = ref_text(sib)
            if sref is None:
                continue
            exact = [p for p, how in sref.epithet_pages(res['word']).items() if how in ('exact', 'joined')]
            if exact:
                hits.append(f"{sib}:{keys.get(sib, '')}:p{','.join(map(str, sorted(exact)[:5]))}")
        res['siblings'] = '; '.join(hits)
        if hits and res['cls'] == 'E':
            res['cls'] = 'W'

    counts = collections.Counter(res['cls'] for _, res in results)
    with open(a.out, 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh, delimiter='\t', lineterminator='\n')
        w.writerow(['class', 'protonym_id', 'name', 'word', 'ref_id', 'ref_key', 'cited_pages', 'pagination',
                    'pdf_ref_id', 'cited_page', 'pdf_page', 'offset', 'match', 'name_on_pdf_pages',
                    'found_after_new_ocr', 'same_author_year_refs_with_name'])
        order = 'WEDRCBAF'
        for r, res in sorted(results, key=lambda x: (order.index(x[1]['cls']), x[0]['reference_key'] or '')):
            w.writerow([res['cls'], r['protonym_id'], r['name'], res['word'], r['authorship_reference_id'],
                        r['reference_key'], r['pages'], r['pagination'], res['pdf_rid'], res['cited_page'],
                        res['pdf_page'], res['offset'], res['match'], res['epithet_pages'],
                        res['pages_after_ocr'], res['siblings']])
    total = sum(counts.values())
    lines = [f'protonym_pdf_check {time.strftime("%Y-%m-%d %H:%M")}: {total} protonyms, '
             f'{int((time.time() - t0) / 60)} min, new OCR pages done '
             f'{(len(todo) - stopped) if a.reocr else 0} of {len(todo)}']
    for c, label in (('A', 'on the cited page'), ('B', 'on the page beside it'), ('C', 'one page, no offset'),
                     ('R', 'found after new OCR'), ('D', 'in the PDF, not near the cited page'),
                     ('W', 'only in another reference of the same author and year'), ('E', 'not found'),
                     ('F', 'no PDF or no page')):
        lines.append(f'{c} {counts[c]:6d} {100 * counts[c] / max(total, 1):5.1f}%  {label}')
    with open(a.out + '.summary.txt', 'w') as fh:
        fh.write('\n'.join(lines) + '\n')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
