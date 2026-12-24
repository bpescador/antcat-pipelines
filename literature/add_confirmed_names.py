#!/usr/bin/env python3
"""
add_confirmed_names.py -- let a search find a species name that the page's text spells wrongly.

OCR often misreads a name (Hecror for hector), so a search for the name misses the page of its description. The name
ledger knows that page. For every ledger name located there (state text or eye) whose word is not in the page's text,
one marked row goes into the search index:

  [AntCat names located on this page by the name ledger, not spelled so in its text: Camponotus hector]

Mostly the text is misread; for about 50 names the print itself differs from AntCat's spelling.

The row is in the index only. The page files stay as printed, so nothing that reads them for evidence can take our
line for the author's words; name_ledger.py leaves the marked rows out. Run it again after any change to page texts
or to the ledger: it removes its old rows first.

  python3 add_confirmed_names.py --db /tmp/lib.sqlite --ledger ledger.tsv [--pages pages.tsv] [--write]
pages.tsv (ref_id, page; no header) limits it to those pages. Work on a copy of library.sqlite (README).
"""
import argparse, collections, csv, os, re, sqlite3, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from name_ledger import MARK, fold, spellings  # noqa: E402

csv.field_size_limit(sys.maxsize)


def letters(text):
    """the page's letters without spaces, line ends or hyphens"""
    return re.sub(r'[^a-z]', '', fold(text))


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--db', required=True)
    a.add_argument('--ledger', required=True)
    a.add_argument('--pages')
    a.add_argument('--write', action='store_true', help='without it: count only')
    o = a.parse_args()
    only = {(int(r[0]), int(r[1])) for r in csv.reader(open(o.pages, encoding='utf-8'), delimiter='\t')} if o.pages else None
    wanted = collections.defaultdict(list)
    for r in csv.DictReader(open(o.ledger, encoding='utf-8'), delimiter='\t'):
        if r['state'] in ('text', 'eye') and r['pdf_page'].isdigit():
            key = (int(r['pdf_ref_id']), int(r['pdf_page']))
            if only is None or key in only:
                wanted[key].append((r['name'], r['word']))
    db = sqlite3.connect(o.db)
    old, lines = [], []
    for rowid, ref, page, text in db.execute('SELECT rowid, ref_id, page, text FROM pages_fts'):
        if text.startswith(MARK):
            old.append((rowid,))
            continue
        key = (int(ref), int(page))
        if key in wanted:
            flat = letters(text)
            missing = [n for n, w in wanted[key] if not any(s and s in flat for s in spellings(w))]
            if missing:
                lines.append((f'{MARK}, not spelled so in its text: {"; ".join(missing)}]', *key, len(missing)))
    print(f'{len(lines)} pages, {sum(x[3] for x in lines)} names; {len(old)} old marked rows')
    if o.write:
        db.executemany('DELETE FROM pages_fts WHERE rowid = ?', old)
        db.executemany('INSERT INTO pages_fts (text, ref_id, page) VALUES (?,?,?)', [x[:3] for x in lines])
        db.commit()
        print('written')


if __name__ == '__main__':
    main()
