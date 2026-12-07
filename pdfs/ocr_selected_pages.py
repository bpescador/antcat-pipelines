#!/usr/bin/env python3
"""ocr_selected_pages_v3.py -- OCR (English) only the pages that decide a candidate file: the last two
pages and the pages where AntCat's names for the reference, or for its twins, should be.
Pages 1 and 2 are NOT read here (their OCR exists, 7 Dec). Runs in the Mac shell VM.

Usage: python3 ocr_selected_pages_v3.py IDS_FILE OUT_DIR [--jobs 4]
Candidates: snapshots/pdf-status-20261207/set2_all_judged_20261207.tsv and the 7 Dec judged list
(reference_id, file relative to the AntWiki PDF Collection). Writes OUT/<rid>_p<n>.txt, OUT/plan.tsv. Resumable.
"""
import csv, collections, html, os, re, subprocess, sys, tempfile, time, unicodedata
from concurrent.futures import ThreadPoolExecutor as ProcessPoolExecutor  # v2: process pools hang in the Mac shell VM
csv.field_size_limit(10**9)
# v3: runs natively in Mac Terminal too (no VM 45 s limit, all cores). Roots from the environment.
A = os.environ.get('ANTCAT_ROOT', os.path.expanduser('~/mnt/antcat'))
AW = os.environ.get('ANTWIKI_ROOT', os.path.expanduser('~/mnt/AntWiki PDF Collection'))
def local(f):   # a plan written in the VM names VM paths; map them to this machine's AntWiki folder
    return f if os.path.exists(f) else AW + f.split('AntWiki PDF Collection', 1)[-1]
def fold(s): return unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
def plain(s): return html.unescape(re.sub(r'</?i>', '', s or ''))
def ref_range(full):
    m = re.search(r':\s*(\d+)\s*-\s*(\d+)\.?\s*$', full) or re.search(r'Pp\. (\d+)-(\d+) in:', full)
    return (int(m.group(1)), int(m.group(2))) if m else None
def title_words(full):
    m = re.search(r'\b(1[5-9]\d\d|20\d\d)[a-z]?(?: \("\d{4}"\))?\. (.*)', full); rest = m.group(2) if m else full
    t = re.split(r'(?<=[a-z\)\]])\. (?=[A-Z])', rest)[0]
    return set(w for w in re.sub(r'[^a-z0-9]+', ' ', fold(t)).split() if len(w) > 2)

def plan(ids, judged):
    st = {r['reference_id']: r for r in csv.DictReader(open(A + '/snapshots/pdf-status-20261207/pdfstatus_20261207_references_pdf_status.tsv'), delimiter='\t')}
    desc = collections.defaultdict(list)
    for r in csv.DictReader(open(A + '/taxonworks_sync/protonym_pages_20261114.tsv'), delimiter='\t'):
        desc[r['authorship_reference_id']].append(r['authorship_pages'])
    for r in csv.DictReader(open(A + '/snapshots/ngc-history-20261206/ngchist_20261206_protonyms.tsv'), delimiter='\t'):
        if r['reference_id']: desc[r['reference_id']].append(r['pages'])
    by = collections.defaultdict(list)
    for r in st.values():
        r['_full'] = plain(r['full_reference']); r['_t'] = title_words(r['_full'])
        by[(fold(re.split(r'[,;&]| et al', plain(r['key']))[0]).strip(), r['year'])].append(r)
    def twins(rid):
        r = st[rid]
        return [x for x in by[(fold(re.split(r'[,;&]| et al', plain(r['key']))[0]).strip(), r['year'])]
                if x['reference_id'] != rid and r['_t'] and x['_t'] and len(r['_t'] & x['_t']) / min(len(r['_t']), len(x['_t'])) >= 0.7]
    jobs = []
    for rid in ids:
        f = AW + '/' + judged[rid]['file'].lstrip('./')
        if not os.path.exists(f): print('missing', rid, f); continue
        n = int(re.search(r'Pages:\s+(\d+)', subprocess.run(['pdfinfo', f], capture_output=True, text=True).stdout or 'Pages: 0').group(1))
        want = {n - 1, n}
        for ref in [st[rid]] + twins(rid):
            rr = ref_range(ref['_full'])
            for p in desc.get(ref['reference_id'], [])[:12]:
                m = re.match(r'\d+', p or '')
                if not m: continue
                p = int(m.group())
                if rr and rr[0] <= p <= rr[1]:
                    i = p - rr[0] + 1
                    want |= {i - 1, i, i + 1, (i + 1) // 2}
                elif not rr:
                    want |= set(range(p, p + 9))   # a book: printed page p plus front matter
        want = sorted(x for x in want if 3 <= x <= n)[:40]
        for p in want: jobs.append((rid, f, p))
    return jobs

def ocr(job, out):
    rid, f, p = job
    dst = f'{out}/{rid}_p{p}.txt'
    if os.path.exists(dst): return 0
    with tempfile.TemporaryDirectory() as t:
        subprocess.run(['pdftoppm', '-f', str(p), '-l', str(p), '-r', '300', '-gray', '-png', f, t + '/x'], capture_output=True, timeout=120)
        pngs = [x for x in os.listdir(t) if x.endswith('.png')]
        txt = subprocess.run(['tesseract', t + '/' + pngs[0], '-', '-l', 'eng'], capture_output=True, text=True, timeout=300).stdout if pngs else ''
    open(dst + '.tmp', 'w').write(txt); os.replace(dst + '.tmp', dst)
    return 1

if __name__ == '__main__':
    ids = open(sys.argv[1]).read().split(); out = sys.argv[2]; jobs_n = int(sys.argv[sys.argv.index('--jobs') + 1]) if '--jobs' in sys.argv else 4
    os.makedirs(out, exist_ok=True)
    judged = {r['reference_id']: r for r in csv.DictReader(open(A + '/snapshots/pdf-status-20261207/set2_judged_20261207.tsv'), delimiter='\t')}
    if os.path.exists(out + '/plan.tsv'):   # v2: reuse the plan; slices fit the shell's 45 s limit
        jobs = [(a, local(c), int(b)) for a, b, c in (l.rstrip('\n').split('\t') for l in open(out + '/plan.tsv'))]
    else:
        jobs = plan(ids, judged)
        with open(out + '/plan.tsv', 'w') as fh:
            for j in jobs: fh.write(f'{j[0]}\t{j[2]}\t{j[1]}\n')
    jobs = [j for j in jobs if not os.path.exists(f'{out}/{j[0]}_p{j[2]}.txt')]
    stop = time.time() + float(os.environ.get('SLICE_SECONDS', '1e9'))
    print(len(jobs), 'pages planned for', len({j[0] for j in jobs}), 'references', flush=True)
    done = 0
    with ProcessPoolExecutor(jobs_n) as ex:
        while jobs and time.time() < stop:
            batch, jobs = jobs[:jobs_n], jobs[jobs_n:]
            done += sum(ex.map(ocr, batch, [out] * len(batch)))
    print('done', done, 'new pages;', len(jobs), 'left', flush=True)
