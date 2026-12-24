#!/usr/bin/env python3
"""
apply_page_texts.py -- put better page texts into the Mac literature library.

A set is a folder with versions.tsv (ref_id, page, version, lang) and text/<ref_id>_p<page>.txt.
For each page: the old page file is copied to --backup (never overwritten), the new text is written to
pages/<ref_id>/pNNNN.txt, and the page's row in pages and pages_fts of --db is replaced. The method is
recorded as 'corrected' and lang as "<version> [<languages>]"; build_library.py keeps such pages when a
reference is built again. Work on a copy of library.sqlite outside the shared folder (README).

  python3 apply_page_texts.py --library ~/antcat/literature --db /tmp/lib.sqlite --set DIR --backup DIR [--write]
"""
import argparse, csv, os, re, shutil, sqlite3, sys

LINE_BREAK_HYPHEN = re.compile(r'(\w)-[ \t]*\n\s*(\w)')  # as in build_library.py (index only)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for x in ('library', 'db', 'set', 'backup'):
        a.add_argument('--' + x, required=True)
    a.add_argument('--write', action='store_true', help='without it: check only')
    o = a.parse_args()
    lib = os.path.expanduser(o.library)
    db = sqlite3.connect(os.path.expanduser(o.db))
    rows = list(csv.DictReader(open(os.path.join(o.set, 'versions.tsv'), encoding='utf-8'), delimiter='\t'))
    known = set(db.execute('SELECT ref_id, page FROM pages'))
    jobs, bad = [], []
    for r in rows:
        key = (int(r['ref_id']), int(r['page']))
        page_file = os.path.join(lib, 'pages', str(key[0]), f'p{key[1]:04d}.txt')
        text = open(os.path.join(o.set, 'text', f'{key[0]}_p{key[1]}.txt'), encoding='utf-8').read()
        if key not in known or not os.path.exists(page_file) or not text.strip():
            bad.append(key)
            continue
        jobs.append((key, page_file, text, f"{r['version']} [{r['lang']}]"))
    print(f'{len(jobs)} pages ready, {len(bad)} not usable {bad[:10]}')
    if bad:
        sys.exit('stopped: nothing written')
    if not o.write:
        return
    os.makedirs(o.backup, exist_ok=True)
    wanted = {j[0] for j in jobs}
    # ref_id and page are not indexed in pages_fts: read the row numbers once, not once per page
    ids = [i for i, r, p in db.execute('SELECT rowid, ref_id, page FROM pages_fts') if (int(r), int(p)) in wanted]
    db.executemany('DELETE FROM pages_fts WHERE rowid = ?', ((i,) for i in ids))
    for (ref, page), page_file, text, how in jobs:
        keep = os.path.join(o.backup, f'{ref}_p{page}.txt')
        if not os.path.exists(keep):
            shutil.copy2(page_file, keep)
        with open(page_file, 'w', encoding='utf-8') as f:
            f.write(text)
        db.execute("UPDATE pages SET method = 'corrected', lang = ?, chars = ? WHERE ref_id = ? AND page = ?",
                   (how, len(text.strip()), ref, page))
        db.execute('INSERT INTO pages_fts (text, ref_id, page) VALUES (?,?,?)',
                   (LINE_BREAK_HYPHEN.sub(r'\1\2', text), ref, page))
    for ref in {j[0][0] for j in jobs}:
        n = dict(db.execute('SELECT method, COUNT(*) FROM pages WHERE ref_id = ? GROUP BY 1', (ref,)))
        db.execute('UPDATE refs SET text_layer_pages = ?, ocr_pages = ?, missing_pages = ? WHERE ref_id = ?',
                   (n.get('text layer', 0), n.get('ocr', 0) + n.get('corrected', 0), n.get('missing', 0), ref))
    db.commit()
    print(f'written {len(jobs)} pages, {len(ids)} old index rows removed')


if __name__ == '__main__':
    main()
