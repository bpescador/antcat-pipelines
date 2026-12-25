#!/usr/bin/env python3
"""
caste_signs.py -- find the signs for queen, worker and male on scanned pages, by their shape.

Tesseract knows none of them: "1 (queen), 1 (male), 9 (worker)" of Forel 1904 comes out as "19, 14, 9%", so castes and
specimen counts in the library text of scanned papers are wrong. The signs are easy to tell by shape: here each
connected piece of ink of the right size is classified (gradient directions, a small network in plain numpy; trained 24 Dec 2026 on
1,900 signs and 35,000 other pieces from about 380 pages). A second look at the page with small gaps closed finds
signs whose ink is broken; horns standing free above a queen's circle make it a worker.

  python3 caste_signs.py --library ~/antcat/literature --model literature/caste_signs.npz --pages PAGES.tsv --out OUT [--jobs 10] [--max-minutes 600]
PAGES.tsv: ref_id, page, first line a header, other columns ignored; done in the order of the file. Resumable.
Writes OUT/pages.tsv (ref_id, page, number of signs, or -1 when the page could not be read), OUT/signs.tsv (ref_id, page, sign,
x, y, w, h in pixels at 300 dpi, longest side at most 3600, certainty 0.7 to 1: below 0.95 about half are real) and, for pages with signs, OUT/tsv/<ref_id>_p<page>.tsv: Tesseract's words
with their places, from which the signs are put into the text later. The library is only read.
Known limits: signs glued to a neighbour are missed; soldier signs (Jupiter's) are not known to it.
"""
import argparse, csv, os, subprocess, sys, tempfile, time
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

SIGNS = {1: '\u2640', 2: '\u263f', 3: '\u2642'}
MODEL = None


def pieces(ink):
    n, label, stat, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    heights = [s[3] for s in stat[1:] if 8 < s[3] < 120 and s[2] < 150 and s[4] > 20]
    if len(heights) < 30:
        return []
    m, out = float(np.median(heights)), []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stat[i])
        if not (m <= h <= 3.2 * m and 0.3 * h <= w <= 1.25 * h and area >= 0.07 * w * h):
            continue
        c = (label[y:y + h, x:x + w] == i).astype(np.uint8) * 255
        s = 36 / max(w, h)
        c = cv2.resize(c, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)
        t = np.zeros((40, 40), np.uint8)
        top, left = (40 - c.shape[0]) // 2, (40 - c.shape[1]) // 2
        t[top:top + c.shape[0], left:left + c.shape[1]] = c
        out.append((x, y, w, h, t))
    return out


def features(pieces_found):
    """one row per piece: gradient directions in 5 x 5 cells (8 bins), the piece at 10 x 10, and its proportions"""
    t = np.array([p[4] for p in pieces_found], np.float32) / 255.
    gy, gx = np.zeros_like(t), np.zeros_like(t)
    gx[:, :, 1:-1] = t[:, :, 2:] - t[:, :, :-2]
    gy[:, 1:-1] = t[:, 2:] - t[:, :-2]
    size, turn = np.hypot(gx, gy), ((np.arctan2(gy, gx) % np.pi) / np.pi * 8).astype(int) % 8
    n = len(t)
    cells = np.stack([(size * (turn == k)).reshape(n, 5, 8, 5, 8).sum((2, 4)) for k in range(8)], -1).reshape(n, -1)
    cells /= np.linalg.norm(cells, axis=1, keepdims=True) + 1e-6
    small = t.reshape(n, 10, 4, 10, 4).mean((2, 4)).reshape(n, -1) * .3
    shape = np.array([[p[2] / p[3]] for p in pieces_found], np.float32)
    return np.concatenate([cells, small, shape], 1).astype(np.float32)


def classify(x, model):
    """a network with one hidden layer; the weights are in the model file"""
    x = np.maximum((x - model['mean']) / model['scale'] @ model['w1'] + model['b1'], 0) @ model['w2'] + model['b2']
    x = np.exp(x - x.max(1, keepdims=True))
    x /= x.sum(1, keepdims=True)
    k = x.argmax(1)
    return np.where(x.max(1) >= .7, k, 0), x.max(1)


def horns_above(ink, x, y, w, h):
    a = ink[max(0, y - int(.45 * h)):max(0, y - 1), max(0, x - w // 4):x + w + w // 4]
    if not a.size:
        return False
    _, _, stat, centre = cv2.connectedComponentsWithStats(a)
    return any(.5 * w <= s[2] <= 1.4 * w and s[3] <= .4 * h and s[4] > .04 * w * h and abs(c[0] - a.shape[1] / 2) < .25 * w
               and s[0] > 0 and s[1] > 0 and s[0] + s[2] < a.shape[1] for s, c in zip(stat[1:], centre[1:]))


def signs_on(gray, model):
    """(sign number, x, y, w, h, certainty) of every sign on the page"""
    ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    found = []
    for image in (ink, cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))):
        c = pieces(image)
        if not c:
            continue
        for k, sure, (x, y, w, h, _) in zip(*classify(features(c), model), c):
            if k and not any(abs(x + w / 2 - q[1] - q[3] / 2) < .6 * w and abs(y + h / 2 - q[2] - q[4] / 2) < .6 * h for q in found):
                found.append((2 if k == 1 and horns_above(ink, x, y, w, h) else int(k), x, y, w, h, round(float(sure), 3)))
    return found


def start(path):
    global MODEL
    cv2.setNumThreads(1)
    MODEL = dict(np.load(path))


def one(job):
    lib, out, ref, page = job
    try:
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, 'p')
            subprocess.run(['pdftoppm', '-cropbox', '-gray', '-r', '300', '-singlefile', '-f', page, '-l', page,
                            os.path.join(lib, 'pdf', ref + '.pdf'), base], check=True, timeout=180, capture_output=True)
            gray = cv2.imread(base + '.pgm', 0)
            if max(gray.shape) > 3600:
                f = 3600 / max(gray.shape)
                gray = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
                cv2.imwrite(base + '.pgm', gray)
            found = signs_on(gray, MODEL)
            if found:
                subprocess.run(['tesseract', base + '.pgm', os.path.join(out, 'tsv', f'{ref}_p{page}'), '-l', 'eng', '--dpi', '300',
                                '-c', 'tessedit_create_tsv=1'], timeout=240, capture_output=True,
                               env=dict(os.environ, OMP_THREAD_LIMIT='1'))
            return ref, page, found
    except Exception:
        return ref, page, None


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for x in ('library', 'model', 'pages', 'out'):
        a.add_argument('--' + x, required=True)
    a.add_argument('--jobs', type=int, default=4)
    a.add_argument('--max-minutes', type=float, default=600)
    a.add_argument('--limit', type=int, default=0)
    o = a.parse_args()
    lib, out = os.path.expanduser(o.library), os.path.expanduser(o.out)
    os.makedirs(os.path.join(out, 'tsv'), exist_ok=True)
    log = os.path.join(out, 'pages.tsv')
    done = {tuple(r[:2]) for r in csv.reader(open(log, encoding='utf-8'), delimiter='\t')} if os.path.exists(log) else set()
    todo = [r[:2] for r in list(csv.reader(open(o.pages, encoding='utf-8'), delimiter='\t'))[1:] if tuple(r[:2]) not in done]
    print(f'{len(done)} pages done before, {len(todo)} to do', flush=True)
    todo, t0, n, total, bad = todo[:o.limit or None], time.time(), 0, 0, 0
    with open(log, 'a', encoding='utf-8') as pages, open(os.path.join(out, 'signs.tsv'), 'a', encoding='utf-8') as signs, \
            ProcessPoolExecutor(o.jobs, initializer=start, initargs=(o.model,)) as pool:
        for i in range(0, len(todo), 40 * o.jobs):
            if time.time() - t0 > o.max_minutes * 60:
                print('time is up; run the same command again for the rest')
                break
            for ref, page, found in pool.map(one, [(lib, out, *x) for x in todo[i:i + 40 * o.jobs]], chunksize=4):
                for k, *place in found or []:
                    signs.write('\t'.join([ref, page, SIGNS[k], *map(str, place)]) + '\n')
                pages.write(f'{ref}\t{page}\t{-1 if found is None else len(found)}\n')
                n, total, bad = n + 1, total + len(found or []), bad + (found is None)
            signs.flush()
            pages.flush()
            print(f'{n} of {len(todo)} pages, {total} signs, {bad} not read, {(time.time() - t0) / 60:.0f} min', flush=True)
    print('SIGNS DONE' if n == len(todo) else 'STOPPED EARLY', n, 'pages')


if __name__ == '__main__':
    sys.exit(main())
