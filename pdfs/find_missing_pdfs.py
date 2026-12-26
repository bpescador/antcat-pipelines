#!/usr/bin/env python3
"""find_missing_pdfs_v1.py -- find open PDFs for the AntCat references that have none.

Runs in Brian's Terminal (the only place that reaches these sites). Reads public lists and downloads open PDFs.
Writes only into the folder it is given. Nothing goes to AntCat. Resumable: run it again and it goes on.

  python3 find_missing_pdfs_v1.py ~/antcat/literature/needed_20261226 [--max-mb 1500] [--selftest]

1 direct   the type catalogues and ICZN Opinions already located by hand (direct.tsv: id, name, url)
2 BHL      BHL's own export of every article (part.txt) and volume (item.txt, title.txt); articles are matched here,
           on this Mac, by title, year, volume and first page
3 Zenodo   Plazi's Biodiversity Literature Repository, ant papers, year by year
4 fetch    the matched PDFs, archive.org's copy first (BioStor), else BHL's
Every match is confirmed again from the PDF itself before anything is uploaded; this script only collects.
"""
import collections, csv, difflib, html, json, os, re, ssl, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
csv.field_size_limit(10**9)
CTX = ssl.create_default_context()
if os.path.exists('/etc/ssl/cert.pem'): CTX.load_verify_locations('/etc/ssl/cert.pem')   # macOS: some Pythons bring no certificates
UA = {'User-Agent': 'AntCat-reference-check/1.0 (https://antcat.org)'}
B = 'https://www.biodiversitylibrary.org/data/TSV/hosted/'


def fold(s):
    s = unicodedata.normalize('NFKD', html.unescape(s or ''))
    s = ''.join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r'[^a-z0-9]+', ' ', re.sub(r'<[^>]+>|\[[^\]]*\]\.?', ' ', s)).strip()


def nums(s): return [int(x) for x in re.findall(r'\d+', s or '')]
def like(a, b): return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def years(r): return {int(y) for y in (r['year'], r.get('stated_year')) if y and str(y).isdigit()}


def judge(r, title, year, vol, pages):
    """strong / weak / None for one candidate against one reference"""
    p, q = nums(r['pagination']), nums(pages); v, w = nums(r['series_volume_issue']), nums(vol)
    fp = bool(p and q and p[0] == q[0]); lp = len(p) > 1 and len(q) > 1 and p[1] == q[1]
    vv = bool(v and w and set(v) & set(w)); yy = bool(year) and any(abs(year - y) <= 1 for y in years(r))
    s = like(r['_t'], fold(title))
    if s >= .85 and yy and fp and (vv or lp): return 'strong', s
    if s >= .55 and yy and fp and lp and vv: return 'strong', s
    if s >= .92 and yy and (fp or vv) and len(r['_t']) > 25: return 'weak', s
    return None, s


def get(url, dest=None, tries=3, timeout=120):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout, context=CTX) as f:
                if dest is None: return f.read()
                n = 0
                with open(dest + '.part', 'wb') as o:
                    while True:
                        b = f.read(1 << 20)
                        if not b: break
                        o.write(b); n += len(b)
                        if n > 50e6 and n // 50_000_000 != (n - len(b)) // 50_000_000: print(f'   {n // 1_000_000} MB', flush=True)
                os.replace(dest + '.part', dest); return n
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404, 410): raise
            time.sleep(10 * (k + 1))
        except Exception:
            if k == tries - 1: raise
            time.sleep(5 * (k + 1))
    raise RuntimeError('no answer: ' + url[:90])


def table(path):
    with open(path, encoding='utf-8-sig', errors='replace', newline='') as f:
        r = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE); head = next(r)
        for row in r: yield dict(zip(head, row))


def match_parts(refs, parts):
    byfirst = collections.defaultdict(list)
    for r in refs:
        p = nums(r['pagination'])
        if p and r['type'] != 'BookReference': byfirst[p[0]].append(r)
    byt = collections.defaultdict(list)
    for r in refs: byt[r['_t'][:18]].append(r)
    best = {}
    for x in parts:
        q = nums(x.get('PageRange')); m = re.search(r'(1[5-9]|20)\d\d', x.get('Date') or ''); y = int(m[0]) if m else 0
        cand = {id(r): r for r in (byfirst.get(q[0], []) if q else [])}
        cand.update({id(r): r for r in byt.get(fold(x.get('Title'))[:18], [])})
        for r in cand.values():
            if y and not any(abs(y - z) <= 1 for z in years(r)): continue
            k, s = judge(r, x.get('Title'), y, x.get('Volume'), x.get('PageRange'))
            if k and (r['id'] not in best or (k == 'strong', s) > (best[r['id']][0] == 'strong', best[r['id']][1])):
                best[r['id']] = (k, s, x)
    return best


def zenodo(refs, out):
    done = {}
    fn = out + '/zenodo_records.json'
    if os.path.exists(fn): done = json.load(open(fn))
    yrs = collections.Counter(y for r in refs for y in years(r))
    for y in sorted(yrs):
        if str(y) in done: continue
        rec, page = [], 1
        while page <= 12:
            # resource_type.subtype:article finds nothing (26 Dec 2026: 0 of 48 papers of 1990); the field is metadata.resource_type.id
            q = f'metadata.resource_type.id:publication-article AND (Formicidae OR ant OR ants OR fourmis OR Ameisen OR hormigas OR formiche) AND metadata.publication_date:[{y}-01-01 TO {y}-12-31]'
            d = json.loads(get('https://zenodo.org/api/communities/biosyslit/records?' + urllib.parse.urlencode({'q': q, 'size': 25, 'page': page})))
            for h in d['hits']['hits']:
                m = h['metadata']; j = m.get('journal') or {}
                rec.append([h['id'], m.get('title'), y, j.get('volume'), j.get('pages'), [[f['key'], f['size'], f['links']['self']] for f in h.get('files', [])]])
            time.sleep(2.2)
            if page * 25 >= d['hits']['total']: break
            page += 1
        done[str(y)] = rec; json.dump(done, open(fn, 'w'))
        if len(done) % 20 == 0: print(f'   Zenodo: {len(done)} of {len(yrs)} years, {sum(map(len, done.values()))} papers listed', flush=True)
    if not sum(map(len, done.values())): raise RuntimeError('Zenodo listed no paper at all: the query is wrong, not the library empty')
    best = {}
    for y, rec in done.items():
        for i, t, yy, v, p, files in rec:
            f = [q for q in files if q[0].lower().endswith('.pdf')]
            if not f: continue
            for r in refs:
                if not any(abs(yy - z) <= 1 for z in years(r)): continue
                k, s = judge(r, t, yy, v, p)
                if k and (r['id'] not in best or s > best[r['id']][1]): best[r['id']] = (k, s, i, f[0][2], f[0][1], t)
    return best


def selftest():
    r = dict(id='126073', type='ArticleReference', year='1976', stated_year='', title='Opinion 1053. Formica maxima Moore, 1842 (Insecta: Hymenoptera): suppressed', series_volume_issue='32', pagination='244-245')
    r['_t'] = fold(r['title'])
    s = dict(r, id='1', title='Studies on California ants. 8. A new species of Cardiocondyla', year='1974', series_volume_issue='82', pagination='76-81'); s['_t'] = fold(s['title'])
    t = dict(s, id='2', title='Studies on California ants. 7. The genus Stenamma', year='1973', series_volume_issue='5', pagination='25-38'); t['_t'] = fold(t['title'])
    P = [dict(PartID='26962', Title='Opinion 1053', Volume='32', Date='1976-01-30', PageRange='244--245'),
         dict(PartID='178948', Title='Studies on California Ants. 8. A New Species of Cardiocondyla (Hymenoptera: Formicidae)', Volume='82', Date='1974', PageRange='76--81')]
    m = match_parts([r, s, t], P)
    assert m['1'][0] == 'strong' and m['1'][2]['PartID'] == '178948' and '2' not in m, m
    assert '126073' not in m, 'a short title alone must not match'
    print('SELFTEST PASS')


def main():
    if '--selftest' in sys.argv: return selftest()
    D = os.path.expanduser(sys.argv[1]); cap = float(sys.argv[sys.argv.index('--max-mb') + 1]) if '--max-mb' in sys.argv else 1500
    refs = json.load(open(D + '/need.json'))
    for r in refs: r['_t'] = fold(r['title'])
    out, bhl = D + '/online', D + '/bhl_lists'; os.makedirs(out, exist_ok=True); os.makedirs(bhl, exist_ok=True)
    log = open(D + '/find_log.txt', 'a'); total = [sum(os.path.getsize(f'{out}/{f}') for f in os.listdir(out)) / 1e6]

    def say(*a):
        print(*a, flush=True); print(*a, file=log, flush=True)

    def pdf(name, urls):
        f = f'{out}/{name}'
        if os.path.exists(f): return 'have'
        if total[0] > cap: return 'over the size limit'
        err = ''
        for u in urls:
            try:
                n = get(u, f + '.tmp', timeout=300)
                if open(f + '.tmp', 'rb').read(5) == b'%PDF-': os.replace(f + '.tmp', f); total[0] += n / 1e6; time.sleep(1); return 'got'
                os.remove(f + '.tmp'); err = 'not a PDF'
            except Exception as e: err = str(e)[:80]
            time.sleep(1)
        return 'FAILED ' + err

    say('== 1 direct', time.strftime('%X'))
    for l in list(csv.reader(open(D + '/direct.tsv'), delimiter='\t')): say('  ', l[1], pdf(f'{l[0]}__{l[1]}.pdf', l[2:]))

    say('== 2 BHL lists', time.strftime('%X'))
    for f in ('part.txt', 'partidentifier.txt', 'item.txt', 'title.txt'):
        if not os.path.exists(f'{bhl}/{f}'):
            try: say('  ', f, get(B + f, f'{bhl}/{f}', timeout=300) // 1_000_000, 'MB')
            except Exception as e: say('  ', f, 'FAILED', str(e)[:90])
    best = {}
    if os.path.exists(bhl + '/part.txt'):
        best = match_parts(refs, table(bhl + '/part.txt'))
        bio = {}
        if os.path.exists(bhl + '/partidentifier.txt'):
            ids = {b[2]['PartID'] for b in best.values()}
            for x in table(bhl + '/partidentifier.txt'):
                if x.get('PartID') in ids and 'biostor' in (x.get('IdentifierName') or '').lower(): bio[x['PartID']] = x.get('IdentifierValue')
        with open(D + '/bhl_matches.tsv', 'w', newline='') as f:
            w = csv.writer(f, delimiter='\t'); w.writerow('reference_id kind likeness part_id biostor title container volume date pages full_reference'.split())
            full = {r['id']: r['full'] for r in refs}
            for i, (k, s, x) in best.items(): w.writerow([i, k, round(s, 2), x['PartID'], bio.get(x['PartID'], ''), x.get('Title'), x.get('ContainerTitle'), x.get('Volume'), x.get('Date'), x.get('PageRange'), full[i]])
        say('   matched', collections.Counter(b[0] for b in best.values()))
        c = collections.Counter()
        for n, (i, (k, s, x)) in enumerate(best.items()):
            u = ([f"https://archive.org/download/biostor-{bio[x['PartID']]}/biostor-{bio[x['PartID']]}.pdf"] if x['PartID'] in bio else []) + [f"https://www.biodiversitylibrary.org/partpdf/{x['PartID']}"]
            a = pdf(f"{i}__bhl{x['PartID']}.pdf", u); c[a.split()[0]] += 1
            if a.startswith('FAILED'): say('  ', i, a)
            if n % 25 == 24: say(f'   {n + 1} of {len(best)}', dict(c), f'{total[0]:.0f} MB', time.strftime('%X'))
        say('   BHL done', dict(c))

    say('== 3 Zenodo', time.strftime('%X'))
    try:
        z = zenodo([r for r in refs if r['type'] == 'ArticleReference'], D)
        json.dump(z, open(D + '/zenodo_matches.json', 'w')); say('   matched', len(z)); c = collections.Counter()
        for i, (k, s, zid, u, size, t) in z.items():
            if i in best and best[i][0] == 'strong': continue
            a = pdf(f'{i}__zenodo{zid}.pdf', [u]); c[a.split()[0]] += 1
        say('   Zenodo done', dict(c))
    except Exception as e: say('   Zenodo FAILED', str(e)[:120])
    say('ALL DONE', len(os.listdir(out)), 'files', f'{total[0]:.0f} MB', time.strftime('%X'))


if __name__ == '__main__': main()
