#!/usr/bin/env python3
"""
confirm_antwiki_matches.py -- before an AntWiki-folder PDF is put on an AntCat reference, confirm by the file's
own content that it is that paper. READ ONLY; runs where the files are (Brian's Mac). Resumable.

Why: pdfs_needed_sheet.py pairs a reference with a file by author, year and title in the FILE NAME. A name can be
wrong (6 Dec 2026: "Donisthorpe 1927.pdf" on AntWiki is the 1915 edition), so nothing is uploaded on the name alone.

  python3 confirm_antwiki_matches.py NEEDED.tsv ANTWIKI_ROOT OUT.tsv [--max-seconds 150] [--ocr]

NEEDED.tsv   pdfs_needed_sheet.py --tsv output; rows with way == "AntWiki folder" are checked
OUT.tsv      one row per reference; rows already there are kept (run again to go on)

Checks, on the text of the first three pages and the last page (the text layer; with --ocr, tesseract on page 1
when there is none):
  title    share of the reference's title words found in that text
  author   the first author's surname found
  year     the year found
  pages    the PDF's page count against the reference's pagination ("12:43-46" = 4 pages; a few more for covers)
Verdict:
  confirmed    title >= 0.6 and author found, and the page count does not contradict
  pages only   no readable text, but the page count fits the pagination (within 2): a scan, to OCR or to look at
  doubtful     anything else (text read but title or author not found, or page count far off)
"""
import argparse, csv, html, os, re, subprocess, sys, time, unicodedata

csv.field_size_limit(10**9)
STOP = {'the', 'and', 'of', 'in', 'on', 'a', 'an', 'der', 'die', 'das', 'und', 'von', 'des', 'de', 'la', 'le', 'les', 'du',
        'et', 'sur', 'del', 'el', 'los', 'las', 'y', 'e', 'di', 'da', 'do', 'dos', 'with', 'from', 'for', 'to', 'sp', 'nov', 'n'}


def fold(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def title_of(full):
    m = re.search(r'\b(1[5-9]\d\d|20\d\d)[a-z]?(?: \("\d{4}"\))?\. (.*)', full)
    rest = m.group(2) if m else full
    return re.split(r'(?<=[a-z\)\]])\. (?=[A-Z])', rest)[0]


def run(cmd, timeout=60):
    try:
        return subprocess.run(cmd, capture_output=True, timeout=timeout).stdout.decode('utf-8', 'replace')
    except Exception:
        return ''


def main():
    a = argparse.ArgumentParser()
    a.add_argument('needed'); a.add_argument('root'); a.add_argument('out')
    a.add_argument('--max-seconds', type=int, default=0); a.add_argument('--ocr', action='store_true')
    o = a.parse_args()
    started = time.time()
    rows = [r for r in csv.DictReader(open(o.needed, encoding='utf-8'), delimiter='\t') if r['way'] == 'AntWiki folder']
    done = {}
    if os.path.exists(o.out):
        done = {r['reference_id']: r for r in csv.DictReader(open(o.out, encoding='utf-8'), delimiter='\t')}
    fields = ['reference_id', 'citation', 'verdict', 'title_share', 'author', 'year', 'pdf_pages', 'ref_pages', 'text_chars',
              'used', 'mb', 'file', 'full_reference']
    out = list(done.values())
    for r in rows:
        if r['reference_id'] in done:
            continue
        if o.max_seconds and time.time() - started > o.max_seconds:
            break
        rel = re.sub(r' \([\d.]+ MB; title match [\d.]+\)$', '', r['detail'])
        path = os.path.join(o.root, rel)
        full = html.unescape(r['full_reference'])
        n = 0
        m = re.search(r'^Pages:\s+(\d+)', run(['pdfinfo', path]), re.M)
        if m: n = int(m.group(1))
        text = run(['pdftotext', '-l', '3', path, '-']) + (run(['pdftotext', '-f', str(n), '-l', str(n), path, '-']) if n > 3 else '')
        if o.ocr and len(text.strip()) < 200 and n:
            base = f'/tmp/confirm_{os.getpid()}'
            run(['pdftoppm', '-f', '1', '-l', '1', '-r', '200', '-png', '-singlefile', path, base], 90)
            text = run(['tesseract', base + '.png', '-', '-l', 'eng'], 120)
            try: os.remove(base + '.png')
            except OSError: pass
        ft = ' ' + fold(text) + ' '
        tw = [w for w in fold(title_of(full)).split() if w not in STOP and len(w) > 2 and not w.isdigit()]
        share = (sum(1 for w in tw if f' {w} ' in ft) / len(tw)) if tw else 0.0
        surname = fold(re.split(r'[,;&]| et al', r['citation'])[0])
        author = all(f' {p} ' in ft for p in surname.split()) if surname else False
        year = str(r['year']) in text
        mp = re.search(r':\s*(\d+)\s*-\s*(\d+)\.?\s*$', full) or re.search(r'Pp\. (\d+)-(\d+) in:', full)
        ref_pages = (int(mp.group(2)) - int(mp.group(1)) + 1) if mp and int(mp.group(2)) >= int(mp.group(1)) else 0
        fits = bool(ref_pages and n and -1 <= n - ref_pages <= 2)
        far = bool(ref_pages and n and (n < ref_pages - 1 or n > ref_pages * 2 + 4))
        readable = len(text.strip()) >= 200
        if readable and share >= 0.6 and author and not far:
            verdict = 'confirmed'
        elif not readable and fits:
            verdict = 'pages only'
        else:
            verdict = 'doubtful'
        out.append(dict(reference_id=r['reference_id'], citation=r['citation'], verdict=verdict, title_share=f'{share:.2f}',
                        author='yes' if author else 'no', year='yes' if year else 'no', pdf_pages=n, ref_pages=ref_pages or '',
                        text_chars=len(text.strip()), used='yes' if int(r['described_names']) + int(r['history_citations']) else 'no',
                        mb=f'{os.path.getsize(path) / 1e6:.1f}' if os.path.exists(path) else '', file=rel, full_reference=full))
    with open(o.out + '.tmp', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields, delimiter='\t'); w.writeheader(); w.writerows(out)
    os.replace(o.out + '.tmp', o.out)
    from collections import Counter
    print(f'{len(out)} of {len(rows)} checked;', dict(Counter(e['verdict'] for e in out)))


if __name__ == '__main__':
    main()
