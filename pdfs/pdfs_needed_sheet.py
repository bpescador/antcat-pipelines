#!/usr/bin/env python3
"""
pdfs_needed_sheet.py -- the list of reference PDFs AntCat does not hold, as a workbook: what is easy to get
(a file in the AntWiki folder, a link AntCat already has, a chapter whose book is on AntCat) and what has to be
looked for. READ ONLY; runs where the files are (Brian's Mac).

Why (Brian, 7 Dec 2026): "focus first on what is easy to obtain, then a list of what additional PDFs are needed:
an Excel sheet with citation, reference in full, link to AntCat, and then I will start looking for them."

  python3 pdfs_needed_sheet.py STATUS.tsv ANTWIKI_FILES.tsv OUT.xlsx [--broken ID,ID] [--tsv OUT.tsv]

STATUS.tsv         from references_pdf_status_export.rb (one row per reference; pdf = file | link | none)
ANTWIKI_FILES.tsv  size <tab> path, one row per PDF of the AntWiki folder (find -printf '%s\\t%p\\n')
--broken           reference ids whose file AntCat names but its storage lacks ("S3 error" in a fetch log)

A reference is "needed" when AntCat holds no file for it. Each gets one way to obtain it, the easiest first:
  AntWiki folder   a file of the same first author and year whose title shares most of its words (score given);
                   to be confirmed by content before it is uploaded
  link in AntCat   AntCat has a web address instead of a file
  in its parent    a chapter or a description inside another work (nested reference) whose parent has a PDF on
                   AntCat: nothing to find
  to find          none of these: the sheet for Brian
Order within a sheet: names described in the reference, then citations in history lines, most first.
"""
import argparse, csv, html, os, re, sys, unicodedata
from collections import defaultdict

csv.field_size_limit(10**9)
# function words only: "a new ant species from the Ukraine" must not match on "Ukraine" alone (found 7 Dec 2026)
STOP = {'the', 'and', 'of', 'in', 'on', 'a', 'an', 'der', 'die', 'das', 'und', 'von', 'des', 'de', 'la', 'le', 'les', 'du',
        'et', 'sur', 'del', 'el', 'los', 'las', 'y', 'e', 'di', 'da', 'do', 'dos', 'with', 'from', 'for', 'to',
        'hymenoptera', 'formicidae', 'sp', 'nov', 'n'}


def fold(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r"[^a-z0-9]+", ' ', s).strip()


def words(title):
    return [w for w in fold(title).split() if w not in STOP and len(w) > 2 and not w.isdigit()]


def plain(s):
    return html.unescape(re.sub(r'</?i>', '', s or ''))


def title_of(full):
    """'Authors 1936. Title. Journal 1:2-3.' -> 'Title'"""
    m = re.search(r'\b(1[5-9]\d\d|20\d\d)[a-z]?(?: \("\d{4}"\))?\. (.*)', plain(full))
    rest = m.group(2) if m else plain(full)
    return re.split(r'(?<=[a-z\)\]])\. (?=[A-Z])', rest)[0]


def first_surname(authors_or_key):
    return fold(re.split(r'[,;&]| et al', plain(authors_or_key))[0]).replace(' ', '')


def antwiki_index(path):
    """{(surname, year): [(title words, size, path)]} from 'Surname, I., Other, A. 1936. Title....pdf' and 'SurnameI1936.pdf'"""
    idx = defaultdict(list)
    for line in open(path, encoding='utf-8', errors='replace'):
        size, _, p = line.rstrip('\n').partition('\t')
        name = os.path.basename(p)[:-4]
        m = re.match(r"^(?P<a>[^,\d]+?),.*?\b(?P<y>1[5-9]\d\d|20\d\d)[a-z]?\b\.?\s*(?P<t>.*)$", name)
        if m:
            idx[(fold(m['a']).replace(' ', ''), m['y'])].append((set(words(m['t'])), int(size or 0), p))
            continue
        m = re.match(r"^(?P<a>[A-Z][a-z'\-]+?)(?:[A-Z]{1,3})?[ _]?(?:(?:et[ _]?al|&|and)[^\d]*)?(?P<y>1[5-9]\d\d|20\d\d)[a-z]?\b", name)
        if m:
            idx[(fold(m['a']).replace(' ', ''), m['y'])].append((set(), int(size or 0), p))
    return idx


def best_antwiki(idx, key, year, title):
    cands = idx.get((first_surname(key), str(year)), [])
    tw = set(words(title))
    best = None
    for w, size, p in cands:
        both = len(tw & w)
        score = (both / min(len(tw), len(w))) if (tw and w) else 0.0
        if both < 3 and tw != w:      # a short overlap counts only when the two titles are the same words
            score = min(score, 0.5)
        if best is None or (score, size) > (best[0], best[1]):   # equal titles: the larger file is the whole work
            best = (score, size, p)
    return best, len(cands)


def main():
    a = argparse.ArgumentParser()
    a.add_argument('status'); a.add_argument('antwiki'); a.add_argument('out')
    a.add_argument('--broken', default=''); a.add_argument('--tsv')
    o = a.parse_args()
    rows = list(csv.DictReader(open(o.status, encoding='utf-8'), delimiter='\t'))
    by_id = {r['reference_id']: r for r in rows}
    broken = {x for x in re.split(r'[,\s]+', o.broken) if x}
    idx = antwiki_index(o.antwiki)
    out = []
    for r in rows:
        if r['pdf'] == 'file' and r['reference_id'] not in broken:
            continue
        full = plain(r['full_reference']); title = title_of(full)
        best, n = best_antwiki(idx, r['key'], r['year'], title)
        parent = by_id.get(r['nesting_reference_id'] or '')
        way, detail = 'to find', ''
        if best and best[0] >= 0.6:
            way, detail = 'AntWiki folder', f"{best[2]} ({best[1] / 1e6:.1f} MB; title match {best[0]:.2f})"
        elif r['pdf'] == 'link':
            way, detail = 'link in AntCat', r['url']
        elif parent and parent['pdf'] == 'file':
            way, detail = 'in its parent', f"its pages are in reference {parent['reference_id']} ({plain(parent['key'])}): {parent['file_name']}"
        elif best and n:
            detail = f"same author and year in the AntWiki folder, title unsure ({best[0]:.2f}): {best[2]}"
        elif parent:
            detail = f"chapter of reference {parent['reference_id']} ({plain(parent['key'])}), which has no PDF either"
        out.append(dict(citation=plain(r['key']), full_reference=full, antcat_link=f"https://antcat.org/references/{r['reference_id']}",
                        described_names=int(r['described_names'] or 0), history_citations=int(r['history_items'] or 0),
                        year=r['year'], kind=r['type'].replace('Reference', ''),
                        antcat_has=('file missing from storage' if r['reference_id'] in broken else r['pdf']),
                        way=way, detail=detail, reference_id=r['reference_id']))
    out.sort(key=lambda e: (-e['described_names'], -e['history_citations'], e['citation']))
    if o.tsv:
        with open(o.tsv, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=list(out[0].keys()), delimiter='\t'); w.writeheader(); w.writerows(out)

    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment
    from openpyxl.utils import get_column_letter
    font, bold = Font(name='Times New Roman', size=11), Font(name='Times New Roman', size=11, bold=True)
    link = Font(name='Times New Roman', size=11, underline='single')
    wb = Workbook()

    def sheet(title, entries, cols, widths, first=False):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title
        ws.append([c[0] for c in cols])
        for e in entries:
            ws.append([e.get(c[1], '') for c in cols])
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        for row in ws.iter_rows():
            for c in row:
                c.font = bold if c.row == 1 else font
                c.alignment = Alignment(wrap_text=True, vertical='top')
        li = [c[1] for c in cols].index('antcat_link') + 1 if 'antcat_link' in [c[1] for c in cols] else 0
        if li:
            for r_ in range(2, ws.max_row + 1):
                c = ws.cell(row=r_, column=li); c.hyperlink = c.value; c.font = link
        ws.freeze_panes = 'A2'
        ws.auto_filter.ref = ws.dimensions
        return ws

    find = [e for e in out if e['way'] == 'to find']
    easy = [e for e in out if e['way'] != 'to find']
    used = lambda e: e['described_names'] or e['history_citations']
    cols_find = [('Citation', 'citation'), ('Reference in full', 'full_reference'), ('AntCat link', 'antcat_link'),
                 ('Names described in it', 'described_names'), ('Citations in history lines', 'history_citations'),
                 ('Kind', 'kind'), ('Lead, if any', 'detail'), ('Found: file name or web address', 'found'), ('Note', 'note')]
    sheet('To find', [e for e in find if used(e)], cols_find, [26, 80, 38, 10, 10, 9, 50, 40, 30], first=True)
    cols_easy = [('Citation', 'citation'), ('Reference in full', 'full_reference'), ('AntCat link', 'antcat_link'),
                 ('Names described in it', 'described_names'), ('Citations in history lines', 'history_citations'),
                 ('How to get it', 'way'), ('Where', 'detail'), ('AntCat has', 'antcat_has')]
    sheet('Easy to get', easy, cols_easy, [26, 70, 38, 10, 10, 16, 70, 14])
    sheet('To find, not used in catalogue', [e for e in find if not used(e)], cols_find, [26, 80, 38, 10, 10, 9, 50, 40, 30])
    ws = wb.create_sheet('Summary')
    lines = [('References in AntCat', len(rows)), ('With a PDF file on AntCat', sum(1 for r in rows if r['pdf'] == 'file') - len(broken)),
             ('Without a file', len(out)), ('', ''),
             ('Easy to get: file in the AntWiki folder (to confirm by content)', sum(1 for e in easy if e['way'] == 'AntWiki folder')),
             ('Easy to get: AntCat has a web address', sum(1 for e in easy if e['way'] == 'link in AntCat')),
             ('Nothing to find: its pages are in its parent work, which is on AntCat', sum(1 for e in easy if e['way'] == 'in its parent')),
             ('To find, used in the catalogue (a name described or a history citation): sheet "To find"', sum(1 for e in find if used(e))),
             ('To find, not used in the catalogue', sum(1 for e in find if not used(e))),
             ('  of these, original descriptions (at least one name described)', sum(1 for e in find if e['described_names']))]
    for l in lines:
        ws.append(list(l))
    ws.column_dimensions['A'].width = 80; ws.column_dimensions['B'].width = 12
    for row in ws.iter_rows():
        for c in row:
            c.font = font
    wb.save(o.out)
    for l in lines:
        if l[0]: print(f"{l[1]:>7}  {l[0].strip()}")


if __name__ == '__main__':
    main()
