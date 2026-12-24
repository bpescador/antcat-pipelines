#!/usr/bin/env python3
"""
ocr_cjk.py -- text of Chinese and Japanese pages with RapidOCR (pip install rapidocr_onnxruntime; runs offline, CPU).

On 7 Chinese pages read by eye it had 2% wrong characters against 17% for Tesseract (24 Dec 2026). It runs the words of
Latin names together (Orbigastrulaguchengziensis): give --spaces-from a folder with Tesseract texts of the same pages
(<ref_id>_p<page>.txt, chi_sim+eng) and the spaces are put back. Vertical Japanese pages still need reading by eye.

  python3 ocr_cjk.py --pdf-dir PDFS --pages pages.tsv --out OUT [--spaces-from DIR]
PDFs are <ref_id>.pdf; pages.tsv has ref_id and page, no header. Resumable. Writes <ref_id>_p<page>.txt.
"""
import argparse, csv, os, re, subprocess, tempfile


def lines(result):
    """boxes to text: boxes whose middles are within half a line height stand on one line, left to right"""
    boxes = sorted(((min(p[1] for p in q), max(p[1] for p in q), min(p[0] for p in q), t) for q, t, _ in result or []),
                   key=lambda b: b[0] + b[1])
    rows = []
    for top, bottom, x, text in boxes:
        middle = (top + bottom) / 2
        if rows and abs(rows[-1][0] - middle) < 0.5 * (bottom - top):
            rows[-1][1].append((x, text))
        else:
            rows.append([middle, [(x, text)]])
    return '\n'.join(' '.join(t for _, t in sorted(r[1])) for r in rows)


def put_spaces_back(text, reference):
    words = re.findall(r'[A-Za-z]{2,}\.?', reference)
    joined = {}
    for k in (2, 3):
        for i in range(len(words) - k + 1):
            joined.setdefault(''.join(words[i:i + k]).lower(), ' '.join(words[i:i + k]))
    return re.sub(r'[A-Za-z]{8,}', lambda m: joined.get(m[0].lower(), m[0]), text)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--pdf-dir', required=True)
    a.add_argument('--pages', required=True)
    a.add_argument('--out', required=True)
    a.add_argument('--spaces-from')
    o = a.parse_args()
    from rapidocr_onnxruntime import RapidOCR
    engine = RapidOCR()
    os.makedirs(o.out, exist_ok=True)
    for ref, page in csv.reader(open(o.pages, encoding='utf-8'), delimiter='\t'):
        out = os.path.join(o.out, f'{ref}_p{page}.txt')
        if os.path.exists(out):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, 'p')
            subprocess.run(['pdftoppm', '-gray', '-jpeg', '-singlefile', '-scale-to', '2200', '-f', page, '-l', page,
                            os.path.join(o.pdf_dir, f'{ref}.pdf'), base], check=True)
            text = lines(engine(base + '.jpg')[0])
        other = os.path.join(o.spaces_from, os.path.basename(out)) if o.spaces_from else ''
        if other and os.path.exists(other):
            text = put_spaces_back(text, open(other, encoding='utf-8').read())
        with open(out, 'w', encoding='utf-8') as f:
            f.write(text)


if __name__ == '__main__':
    main()
