#!/usr/bin/env python3
"""classify_unassigned_v2.py (v1 plus: page totals add every part, "xxxiv + 416 + 388 pp."; a book file over
1.5 times the work plus 20 pages holds more than the work; "pp. a-b." is a range; HOLD ids held by hand)
v1: -- from a check_names_v6 table (files tested against their reference and twins)
to: set-3 candidates (one file per reference, reference without a document) and the residue with a reason.
Usage: classify_unassigned_v1.py CHECK.tsv JUDGED.tsv STATUS.tsv EXCLUDE_IDS_FILE OUTDIR
"""
import csv, collections, html, json, re, sys
csv.field_size_limit(10**9)
chk, judged, status, excl, out = sys.argv[1:6]
R = list(csv.DictReader(open(chk), delimiter='\t'))
J = {r['reference_id']: r for r in csv.DictReader(open(judged), delimiter='\t')}
st = {r['reference_id']: r for r in csv.DictReader(open(status), delimiter='\t')}
taken = set(open(excl).read().split())          # references that got a file in sets 1 and 2
ROMAN = {'i': 1, 'v': 5, 'x': 10, 'l': 50, 'c': 100, 'd': 500, 'm': 1000}
def roman(s):
    t = 0
    for a, b in zip(s, s[1:] + ' '):
        v = ROMAN[a]; t += -v if b != ' ' and ROMAN.get(b, 0) > v else v
    return t
def total_pages(full):
    m = re.search(r'((?:\b[ivxlc]+\b|\d+)(?:\s*\+\s*(?:\([^)]*\)\s*)?(?:\b[ivxlc]+\b|\d+))*)\s*pp\.', full)
    if m:
        parts = [re.sub(r'\([^)]*\)', '', x).strip() for x in m.group(1).split('+')]
        return sum(int(x) if x.isdigit() else roman(x) for x in parts if x and (x.isdigit() or re.fullmatch(r'[ivxlc]+', x)))
    m = re.search(r', (\d{3,4})\.\s*$', full)
    return int(m.group(1)) if m else 0
def pp_range(full):
    """pages of a part given as "pp. 481-640.", "Pp. xvii-xxvii in:", ": lxxviii-lxxix." or ": i-iii, 1-20 (+1)." """
    m = re.search(r'pp\. (\d+)-(\d+)\.?\s*$', full) or re.search(r'Pp\. ([ivxlc]+)-([ivxlc]+) in:', full)
    if m:
        a, b = [int(x) if x.isdigit() else roman(x) for x in m.groups()]; return b - a + 1
    m = re.search(r':\s*((?:[ivxlc]+|\d+)(?:-(?:[ivxlc]+|\d+))?(?:,\s*(?:[ivxlc]+|\d+)(?:-(?:[ivxlc]+|\d+))?)*)\s*(\(\+(\d+)\))?\.?\s*$', full)
    if m and re.search(r'[ivxlc]', m.group(1)):
        t = 0
        for piece in m.group(1).split(','):
            ab = [int(x) if x.isdigit() else roman(x) for x in piece.strip().split('-')]
            t += ab[-1] - ab[0] + 1
        return t + (int(m.group(3)) if m.group(3) else 0)
    return 0
HOLD = {}   # 124329 checked 7 Dec: both files run 617-688 with one extra front page
def nsig(a): return sum(x in a for x in ('source citation', 'printed', 'names')) + ('AntWiki citation' in a)
files = sorted({r['file_of'] for r in R})
by_file = collections.defaultdict(list)
for r in R: by_file[r['file_of']].append(r)
# one row per (source file path, target reference)
offers = {}
for f in files:
    for r in by_file[f]:
        if r['verdict'] != 'confirmed': continue
        key = (J[f]['file'], r['reference_id'])
        if key not in offers or nsig(r['agrees']) > nsig(offers[key]['agrees']): offers[key] = dict(r, file_path=J[f]['file'])
# a path confirmed for several references: keep the best-supported if it is strictly better, else ambiguous
by_path = collections.defaultdict(list)
for (p, t), r in offers.items(): by_path[p].append(r)
cands, resid = [], {}
for p, rs in by_path.items():
    rs.sort(key=lambda r: -nsig(r['agrees']))
    if len(rs) > 1 and nsig(rs[0]['agrees']) == nsig(rs[1]['agrees']) and 'source citation' not in rs[0]['agrees'] and 'AntWiki' not in rs[0]['agrees']:
        resid[p] = 'confirmed for two references equally: ' + ' '.join(r['reference_id'] for r in rs); continue
    cands.append(rs[0])
# filters on the target
final, held = [], collections.Counter()
for r in cands:
    t = r['reference_id']; full = html.unescape(st[t]['full_reference']); n = int(r['pdf_pages'])
    why = ''
    span = pp_range(full)
    if t in HOLD: why = HOLD[t]
    elif st[t]['pdf'] != 'none': why = f"reference already has a {st[t]['pdf']}"
    elif t in taken: why = 'reference got a file in set 1 or 2'
    elif not r['ref_range'] and span and abs(n - span) > 2 and not (span - 1 <= 2 * n <= span + 3): why = f'page count {n} does not fit pp. range of {span}'
    elif not r['ref_range'] and not span and total_pages(full) and n < 0.85 * total_pages(full) and 2 * n < 0.85 * total_pages(full): why = 'partial file of a book'
    elif not r['ref_range'] and not span and total_pages(full) and n > 1.5 * total_pages(full) + 20: why = 'file holds more than the book'
    elif not r['ref_range'] and not span and not total_pages(full): why = 'book with no pagination to compare'
    if why: resid.setdefault(r['file_path'], why); held[why] += 1
    else: final.append(r)
# one file per target: keep the best-supported
by_t = collections.defaultdict(list)
for r in final: by_t[r['reference_id']].append(r)
set3 = []
for t, rs in by_t.items():
    rs.sort(key=lambda r: (-nsig(r['agrees']), -int(r['pdf_pages'])))
    set3.append(rs[0])
    for r in rs[1:]: resid.setdefault(r['file_path'], f'second file for {t}')
placed = {r['file_path'] for r in set3}
for f in files:
    p = J[f]['file']
    if p in placed or p in resid: continue
    own = [r for r in by_file[f] if r['reference_id'] == f][0]
    c = own['contradicts']
    if own['verdict'] == 'no signal': resid[p] = 'no signal'
    elif 'above' in c: resid[p] = 'file longer than the reference'
    elif 'short of' in c: resid[p] = 'file shorter than the reference'
    elif 'twin' in c: resid[p] = 'a twin range is printed; twin not confirmed'
    else: resid[p] = 'names not found'
w = csv.writer(open(out + '/set3_candidates.tsv', 'w', newline=''), delimiter='\t')
w.writerow(['reference_id', 'key', 'from_judged_id', 'pdf_pages', 'ref_range', 'agrees', 'file_path', 'full_reference'])
for r in sorted(set3, key=lambda r: r['reference_id']):
    w.writerow([r['reference_id'], r['key'], r['file_of'], r['pdf_pages'], r['ref_range'], r['agrees'], r['file_path'], r['full_reference']])
first_id = {}
for f in files: first_id.setdefault(J[f]['file'], f)
w = csv.writer(open(out + '/residue.tsv', 'w', newline=''), delimiter='\t')
w.writerow(['judged_id', 'key', 'reason', 'file_path'])
for p, why in sorted(resid.items(), key=lambda x: x[1]):
    f = first_id[p]; w.writerow([f, html.unescape(st[f]['key']), why, p])
print('distinct files', len({J[f]['file'] for f in files}), '| set 3', len(set3), '(moved to a twin:', sum(1 for r in set3 if r['file_of'] != r['reference_id']), ') | residue', len(resid))
print(collections.Counter(resid.values()).most_common())
