#!/usr/bin/env python3
"""check_names_v3.py -- the three signals of PDF_LIBRARY_PLAN.md on a set of files already OCR'd.

Usage: check_names_v2.py --pdfs DIR --ocr DIR --data DIR --judged TSV --out TSV [--ids FILE]
  pdfs/<ref_id>.pdf, ocr/<ref_id>_p<n>.txt (pages with a text layer are read with pdftotext).
  data/: pdfstatus_20261207_references_pdf_status.tsv, protonym_pages_20261114.tsv,
         ngchist_20261206_protonyms.tsv, ngchist_20261206_history_items.tsv
  judged: TSV with reference_id and file (the source file name, for signal 1).

Signals (any one agreeing, nothing contradicting -> confirmed):
  1 source citation: a page range in the source file name equals AntCat's range.
  2 printed page numbers: the reference's first number on PDF page 1 or 2, or its last on the last two pages.
  3 names: AntCat's names for the reference (described there; history lines citing it) in the PDF,
    and the described names on or near the cited page.
Contradictions: fewer than half the names found; a twin's range printed on first and last page;
  a twin's names found where this reference's are not.
"""
import argparse, collections, csv, html, os, re, subprocess, unicodedata
csv.field_size_limit(10**9)

def fold(s): return unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
def plain(s): return html.unescape(re.sub(r'</?i>', '', s or ''))
def stem(e): e = fold(e); return e[:max(5, len(e) - 2)]
def ref_range(full):
    full = re.sub(r'\s*\[[^\]]*\]\.?\s*$', '', full)   # v6: "[pagination of separate: ...]"
    m = re.search(r':\s*(\d+)\s*-\s*(\d+)\.?\s*$', full) or re.search(r'Pp\. (\d+)-(\d+) in:', full)
    if m: return (int(m.group(1)), int(m.group(2)))
    m = re.search(r'\d\s*(?:\([^)]*\))?\s*:\s*(\d+)\.?\s*$', full) or re.search(r'P\. (\d+) in:', full)   # v6: one page
    return (int(m.group(1)), int(m.group(1))) if m else None
def title_words(full):
    m = re.search(r'\b(1[5-9]\d\d|20\d\d)[a-z]?(?: \("\d{4}"\))?\. (.*)', full); rest = m.group(2) if m else full
    t = re.split(r'(?<=[a-z\)\]])\. (?=[A-Z])', rest)[0]
    return set(w for w in re.sub(r'[^a-z0-9]+', ' ', fold(t)).split() if len(w) > 2)
def num_on(n, text): return re.search(r'(?<![\d.,])' + str(n) + r'(?![\d])', text) is not None

def pages_of(rid, pdfs, ocr):
    pdf = f'{pdfs}/{rid}.pdf'
    info = subprocess.run(['pdfinfo', pdf], capture_output=True, text=True).stdout
    n = int(re.search(r'Pages:\s+(\d+)', info).group(1))
    out = []
    for p in range(1, n + 1):
        f = f'{ocr}/{rid}_p{p}.txt'
        if os.path.exists(f): out.append(open(f, errors='replace').read())
        else: out.append(subprocess.run(['pdftotext', '-f', str(p), '-l', str(p), '-layout', pdf, '-'],
                                        capture_output=True, text=True).stdout)
    return out

def sparse_pages(rid, n, dirs):
    out = []
    for p in range(1, n + 1):
        t = ''
        for d in dirs:
            for f in (f'{d}/{rid}_p{p}.txt', f'{d}/{rid}-{p}.txt'):
                if os.path.exists(f): t = open(f, errors='replace').read(); break
            if t: break
        out.append(t)
    return out

def main():
    a = argparse.ArgumentParser()
    for k in ('--pdfs', '--ocr', '--data', '--judged', '--out'): a.add_argument(k, required=True)
    a.add_argument('--ids'); a.add_argument('--sparse', help='comma-separated OCR dirs; page count from --judged pdf_pages')
    o = a.parse_args(); D = o.data
    st = {r['reference_id']: r for r in csv.DictReader(open(f'{D}/pdfstatus_20261207_references_pdf_status.tsv'), delimiter='\t')}
    desc = collections.defaultdict(list)
    for r in csv.DictReader(open(f'{D}/protonym_pages_20261114.tsv'), delimiter='\t'):
        desc[r['authorship_reference_id']].append((r['epithet'], r['authorship_pages']))
    pname = {r['id']: r['name'] for r in csv.DictReader(open(f'{D}/ngchist_20261206_protonyms.tsv'), delimiter='\t')}
    for r in csv.DictReader(open(f'{D}/ngchist_20261206_protonyms.tsv'), delimiter='\t'):
        if r['reference_id'] and r['name']:   # protonyms whose authorship cites the reference (genus names too)
            ep = r['name'].split()[-1]
            if not any(e == ep for e, _ in desc[r['reference_id']]): desc[r['reference_id']].append((ep, r['pages']))
    hist = collections.defaultdict(dict)
    for r in csv.DictReader(open(f'{D}/ngchist_20261206_history_items.tsv'), delimiter='\t'):
        if r['reference_id'] and r['protonym_id'] in pname:
            hist[r['reference_id']].setdefault(pname[r['protonym_id']].split()[-1], (r['pages'], r['id']))
    # twins: same first author and year, title 70% alike
    by = collections.defaultdict(list)
    for r in st.values():
        r['_full'] = plain(r['full_reference']); r['_t'] = title_words(r['_full'])
        by[(fold(re.split(r'[,;&]| et al', plain(r['key']))[0]).strip(), r['year'])].append(r)
    def twins(rid):
        r = st[rid]; out = []
        for x in by[(fold(re.split(r'[,;&]| et al', plain(r['key']))[0]).strip(), r['year'])]:
            if x['reference_id'] != rid and r['_t'] and x['_t'] and len(r['_t'] & x['_t']) / min(len(r['_t']), len(x['_t'])) >= 0.7:
                out.append(x)
        return out
    J = {r['reference_id']: r for r in csv.DictReader(open(o.judged), delimiter='\t')}
    src = {k: r.get('file', '') for k, r in J.items()}
    ids = open(o.ids).read().split() if o.ids else sorted(f[:-4] for f in os.listdir(o.pdfs) if f.endswith('.pdf'))
    cache = {}
    def get_pages(fid):
        if fid not in cache:
            cache[fid] = sparse_pages(fid, int(J[fid]['pdf_pages']), o.sparse.split(',')) if o.sparse else pages_of(fid, o.pdfs, o.ocr)
        return cache[fid]
    todo = [(rid, rid) for rid in ids] + ([(rid, t['reference_id']) for rid in ids for t in twins(rid)] if o.sparse else [])
    rows = []; c = collections.Counter()
    for fid, rid in todo:
        full = st[rid]['_full']; rr = ref_range(full)
        pages = get_pages(fid); P = [fold(t) for t in pages]
        PN = [re.sub(r'(?<=[a-z])-\s*(?=[a-z])', '', t) for t in P]; alltext = ' '.join(PN)   # v5: names also when hyphenated (flavo-myops)
        n = len(P)
        # signal 1
        s1 = ''
        fn = os.path.basename(src.get(fid, ''))
        m = re.findall(r'(\d+)\s*[-–]\s*(\d+)', fn)
        if rr and m:
            s1 = 'agrees' if any((int(x), int(y)) == rr for x, y in m) else 'other range in name'
        # signal 2
        first = bool(rr) and n > 0 and (num_on(rr[0], P[0][:600] + P[0][-400:]) or (n > 1 and num_on(rr[0] + 1, P[1][:600] + P[1][-400:])))
        if rr and not first and n > 0 and n * 2 <= (rr[1] - rr[0] + 1) + 3:   # two pages per sheet: page 1 carries rr0+1
            first = num_on(rr[0] + 1, P[0][:600] + P[0][-400:])
        last = bool(rr) and any(num_on(rr[1] - k, P[-1 - k][:600] + P[-1 - k][-400:]) for k in (0, 1) if n > k)
        if not rr and n > 2:   # v6: a book "N pp." ends on a page printing N (a last-page signal only)
            bm = re.search(r'(?:[ivxlc]+ \+ )?(\d{2,4}) pp\.', full)
            if bm and int(bm.group(1)) >= 20 and not re.search(r'\d+ \+ \(?[a-z ]*\)? ?\d+ pp', full):
                N = int(bm.group(1)); last = any(num_on(N, P[-1 - k][:300] + P[-1 - k][-300:]) for k in range(min(4, n)) if P[-1 - k].strip())
        s2 = ('first ' if first else '') + ('last' if last else '')
        if rr and rr[1] < 20: s2 = ''   # 1, 6, 12 ... are printed everywhere: no evidence
        # signal 3
        names = [(e, p) for e, p in desc.get(rid, []) if len(e) >= 4]
        outside = []
        card = 'Card No' in full
        if rr and not card:
            keep = []
            for e, p in names:
                mm = re.match(r'\d+', p or '')
                if mm and not (rr[0] - 1 <= int(mm.group()) <= rr[1] + 1): outside.append(f'described:{e}:{p}')
                else: keep.append((e, p))
            names = keep
        cited = []
        for e, (p, hid) in hist.get(rid, {}).items():
            if len(e) < 4 or e in {x for x, _ in names}: continue
            mm = re.match(r'\d+', p or '')
            if rr and not card and mm and not (rr[0] - 1 <= int(mm.group()) <= rr[1] + 1): outside.append(f'{hid}:{e}:{p}'); continue
            cited.append((e, p))
        off = None                                  # v7: printed page = PDF index (0-based) + off
        if rr:
            votes = collections.Counter()
            for j, t in enumerate(P):
                if not t.strip(): continue
                for m_ in re.finditer(r'(?<![\d.,])(\d{1,4})(?![\d])', t[:250] + ' ' + t[-250:]):
                    v = int(m_.group(1))
                    if rr[0] <= v <= rr[1] and rr[1] > 20: votes[v - j] += 1
            if votes:
                best, k = votes.most_common(1)[0]
                if k >= 2 and best != rr[0]: off = best
        def window(p):
            mm = re.match(r'\d+', p or '')
            if not mm: return None
            q = int(mm.group())
            if rr:
                if not (rr[0] <= q <= rr[1]): return None
                i = q - rr[0] if off is None else q - off
                if off is None and n * 2 <= (rr[1] - rr[0] + 1) + 3 and n < (rr[1] - rr[0] + 1) - 2: i //= 2
                return [j for j in range(i - 2, i + 4) if 0 <= j < n]
            return [j for j in range(q - 1, q + 9) if 0 <= j < n]   # a book: printed page plus front matter
        def present(e, p):
            if not o.sparse: return stem(e) in alltext
            if n <= 4:                        # v6: a short file: anywhere in it
                return stem(e) in alltext if any(t.strip() for t in P) else None
            if not rr:                        # v6: a book: the name on a page that prints the cited number
                mm = re.match(r'\d+', p or '')
                if not mm: return None
                q = int(mm.group()); hits = [j for j in range(max(0, q - 3), min(n, q + 40)) if P[j].strip() and num_on(q, P[j][:300] + P[j][-300:])]
                if not hits: return None
                return True if any(stem(e) in ' '.join(PN[k] for k in (j - 1, j, j + 1) if 0 <= k < n) for j in hits) else None   # a miss in a book proves nothing
            w = window(p)
            if not w: return None
            core = [j for j in w[1:4]]        # the cited page and its neighbours must all have been read
            if len(core) < 3 or not all(P[j].strip() for j in core): return None
            return stem(e) in ' '.join(PN[j] for j in w if P[j].strip())
        tn_ = [present(e, p) for e, p in names]; tc_ = [present(e, p) for e, p in cited]
        names = [x for x, t in zip(names, tn_) if t is not None]; cited = [x for x, t in zip(cited, tc_) if t is not None]
        found_n = sum(1 for t in tn_ if t); found_c = sum(1 for t in tc_ if t)
        tested = onpage = 0
        if rr:
            two = n * 2 <= (rr[1] - rr[0] + 1) + 3 and n < (rr[1] - rr[0] + 1) - 2   # two pages per sheet
            for e, p in names:
                mm = re.match(r'\d+', p or '')
                if not mm or not (rr[0] <= int(mm.group()) <= rr[1]): continue
                tested += 1; i = int(mm.group()) - rr[0] if off is None else int(mm.group()) - off
                if two and off is None: i //= 2
                if any(0 <= j < n and stem(e) in PN[j] for j in range(i - 2, i + 4)): onpage += 1
        tot = len(names) + len(cited); found = found_n + found_c
        # contradictions from twins
        contra = []
        for t in twins(rid):
            tr = ref_range(t['_full'])
            if tr and tr != rr and num_on(tr[0], P[0][:600] + P[0][-400:]) and num_on(tr[1], P[-1][:600] + P[-1][-400:]):
                contra.append(f"twin {t['reference_id']} range {tr[0]}-{tr[1]} printed")
            tn = [e for e, _ in desc.get(t['reference_id'], []) if len(e) >= 5 and e not in {x for x, _ in names}]
            if not o.sparse and tn and names and found_n / len(names) < 0.5 and sum(1 for e in tn if stem(e) in alltext) / len(tn) >= 0.5:
                contra.append(f"names of twin {t['reference_id']} found")
        if rr:
            span = rr[1] - rr[0] + 1
            fits = abs(n - span) <= 2 or (span - 1 <= n * 2 <= span + 3)
            if not fits and n < span: contra.append(f'page count {n} short of {span}')
            elif not fits: contra.append(f'page count {n} above {span}')
        if tot and found / tot < 0.5: contra.append(f'names not found ({found}/{tot})')
        elif tested >= 2 and onpage / tested < 0.5: contra.append(f'names not on cited pages ({onpage}/{tested})')
        agree = []
        if rr and n:
            vm = re.search(r'(\d+)\s*(?:\([^)]*\))?\s*:\s*' + str(rr[0]) + r'\s*-', full)
            head = P[0][:700]
            if vm and len(vm.group(1)) + len(str(rr[0])) >= 3 and num_on(int(vm.group(1)), head) and num_on(rr[0], head):
                s1 = s1 or 'printed on page 1'
                if s1 != 'agrees': s1 = 'printed on page 1'
            yr = re.search(r'\b(1[5-9]\d\d|20\d\d)\b', full)
            if vm and rr[0] == 1 and len(vm.group(1)) >= 3 and yr and num_on(int(vm.group(1)), head) and yr.group(1) in head and s1 != 'agrees':
                s1 = 'printed on page 1'   # first pages are rarely numbered: a 3-digit number and the year suffice
            fm = re.search(r'(\d+)\s*\((\d+)\)\s*:\s*(\d+)\s*-\s*(\d+)', full)   # vol(issue):a-b printed as such
            if fm and re.search(r'(?<!\d)' + r'\D{0,4}'.join(fm.groups()) + r'(?!\d)', head) and s1 != 'agrees': s1 = 'printed on page 1'
        if s1 in ('agrees', 'printed on page 1'): agree.append('source citation' + (' printed on page 1' if s1 != 'agrees' else ''))
        if s2: agree.append('printed ' + s2.strip())
        if not rr and o.sparse and found < 2: tot = 0
        if tot and found / tot >= 0.5 and (not tested or onpage / tested >= 0.5): agree.append(f'names {found}/{tot}' + (f', on page {onpage}/{tested}' if tested else ''))
        if contra: v = 'contradicted'
        elif agree: v = 'confirmed'
        else: v = 'no signal'
        c[(v if fid == rid else 'as twin: ' + v)] += 1
        rows.append(dict(file_of=fid, reference_id=rid, has_pdf=st[rid]['pdf'], key=plain(st[rid]['key']), verdict=v, agrees='; '.join(agree), contradicts='; '.join(contra),
                         pdf_pages=n, ref_range=f'{rr[0]}-{rr[1]}' if rr else '', printed=s2, source_citation=s1,
                         names_described=f'{found_n}/{len(names)}', names_cited=f'{found_c}/{len(cited)}', on_cited_page=f'{onpage}/{tested}',
                         twins=' '.join(t['reference_id'] for t in twins(rid)), citations_outside_range=' '.join(outside), ocr_chars=len(alltext), file=fn, full_reference=full))
    w = csv.DictWriter(open(o.out, 'w', newline=''), fieldnames=list(rows[0].keys()), delimiter='\t'); w.writeheader(); w.writerows(rows)
    print(dict(c))

if __name__ == '__main__':
    main()
