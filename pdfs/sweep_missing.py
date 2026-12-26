#!/usr/bin/env python3
"""
sweep_missing.py -- one unattended search for every AntCat reference that has no PDF.

Why (Brian, 26 Dec 2026): finding PDFs source by source, a block at a time, brought few papers for his time.
This runs alone, start to end, over all of them:
  1 mac      PDFs already on this Mac: the Zotero library (by its own titles) and every PDF whose file name carries
             the first author and the year (Desktop, Documents, Downloads, Dropbox, Google Drive ...). Reads names,
             and the first pages of a candidate; keeps nothing about files that match no reference.
             A file that is only in the cloud is listed (cloud_only.tsv), not downloaded.
  2 unpaywall  the legal open copy of each reference with a DOI (doi_matches.tsv)
  3 fatcat     the Internet Archive's catalogue of preserved papers, by title
Downloads only what these sources mark as open. No publisher login is used. Writes only in FOLDER; can be started
again: finished work is skipped. A source that fails its first test, or five times in a row, is left out and named.

  python3 sweep_missing.py FOLDER [--max-mb 3000] [--email ADDRESS] [--only mac,unpaywall,fatcat]
FOLDER holds need.json (id, authors, year, stated_year, title, series_volume_issue, pagination, type) and doi_matches.tsv.
Results: found/<id>__<source>_<n>.pdf and found.tsv. Every file is still checked before it goes on AntCat.
"""
import collections, csv, difflib, hashlib, html, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time, unicodedata
import urllib.error, urllib.parse, urllib.request

UA = {'User-Agent': 'AntCat-reference-check/1.0 (https://antcat.org)'}
SKIP = re.compile(r'/(antcat|\.Trash|Library/(Caches|Mail|Containers|Messages|Application Support)|node_modules|AntWiki PDF Collection|miniconda3)(/|$)')


def fold(s):
    s = unicodedata.normalize('NFKD', html.unescape(s or '').replace('*', ''))
    s = ''.join(c for c in s if not unicodedata.combining(c)).lower().replace('ß', 'ss').replace('ø', 'o').replace('æ', 'ae')
    return re.sub(r'[^a-z0-9]+', ' ', re.sub(r'<[^>]+>|\[in [^\]]+\]\.?', ' ', s)).strip()


def prepare(refs):
    for r in refs:
        r['_t'] = fold(r['title']); r['_w'] = [w for w in r['_t'].split() if len(w) > 3]
        r['_a'] = fold(r['authors'].split(';')[0].split(',')[0]).replace(' ', '')
        r['_y'] = {str(y)[:4] for y in (r['year'], r.get('stated_year')) if y}
        r['_p'] = [int(x) for x in re.findall(r'\d+', r['pagination'] or '')][:2]
    return refs


def near(years): return {str(int(y) + d) for y in years if y.isdigit() for d in (-1, 0, 1)}


def covered(words, text):
    have = set(text.split()); flat = text.replace(' ', '')
    return sum(w in have or (len(w) > 5 and w in flat) for w in words) / max(1, len(words))


def same_title(r, title):
    a, b = r['_t'], fold(title)
    if len(r['_w']) < 3 or not b: return False
    return a == b or difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= .9


def first_pages(path, n=3):
    try: return fold(subprocess.run(['pdftotext', '-l', str(n), path, '-'], capture_output=True, timeout=60).stdout.decode('utf8', 'replace'))
    except Exception: return ''


class Sweep:
    def __init__(self, folder, cap, email):
        self.d, self.cap, self.email = folder, cap * 1e6, email
        self.out = os.path.join(folder, 'found'); os.makedirs(self.out, exist_ok=True)
        self.log = open(os.path.join(folder, 'sweep_log.txt'), 'a')
        self.state_file = os.path.join(folder, 'state.json')
        self.state = json.load(open(self.state_file)) if os.path.exists(self.state_file) else {}
        self.refs = prepare(json.load(open(os.path.join(folder, 'need.json'))))
        f = os.path.join(folder, 'found.tsv'); new = not os.path.exists(f)
        self.sums = set() if new else {(x['reference_id'], x['md5']) for x in csv.DictReader(open(f), delimiter='\t')}
        self.tsv = csv.writer(open(f, 'a', newline=''), delimiter='\t', lineterminator='\n')
        if new: self.tsv.writerow('reference_id file source why where md5 bytes'.split())
        self.net = 0

    def say(self, *a):
        for f in (sys.stdout, self.log): print(time.strftime('%X'), *a, file=f, flush=True)

    def save(self):
        json.dump(self.state, open(self.state_file + '.new', 'w')); os.replace(self.state_file + '.new', self.state_file)

    def keep(self, r, tmp, source, why, where):
        with open(tmp, 'rb') as f: data = f.read()
        if data[:1024].find(b'%PDF-') < 0: return False
        m = hashlib.md5(data).hexdigest()
        if (r['id'], m) in self.sums: return True
        n = 1
        while os.path.exists(os.path.join(self.out, f"{r['id']}__{source}_{n}.pdf")): n += 1
        name = f"{r['id']}__{source}_{n}.pdf"; shutil.copyfile(tmp, os.path.join(self.out, name))
        self.sums.add((r['id'], m)); self.tsv.writerow([r['id'], name, source, why, where, m, len(data)]); return True

    def get(self, url, dest=None, timeout=60, tries=2):
        for k in range(tries):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as f:
                    if not dest: return f.read().decode('utf8', 'replace')
                    n = 0
                    with open(dest, 'wb') as o:
                        while True:
                            b = f.read(1 << 18)
                            if not b: return n
                            n += len(b); o.write(b)
                            if n > 400e6: raise RuntimeError('file over 400 MB')
            except urllib.error.HTTPError as e:
                if e.code not in (429, 503) or k == tries - 1: raise
                time.sleep(30)

    def download(self, r, url, source, why):
        if self.net > self.cap: return 'cap'
        tmp = os.path.join(self.d, '.part')
        try:
            self.net += self.get(url, tmp, 90) or 0
            return 'got' if self.keep(r, tmp, source, why, url) else 'not a PDF'
        except Exception as e: return 'FAILED ' + str(e)[:60]
        finally:
            if os.path.exists(tmp): os.remove(tmp)

    # ---- 1 the Mac
    def zotero(self, home):
        db = os.path.join(home, 'Zotero', 'zotero.sqlite')
        if not os.path.exists(db): self.say('  Zotero: no database at', db); return 0
        t = tempfile.mkdtemp(); c = os.path.join(t, 'z.sqlite'); shutil.copyfile(db, c)
        if os.path.exists(db + '-wal'): shutil.copyfile(db + '-wal', c + '-wal')
        z = sqlite3.connect(c); q = lambda s: z.execute(s).fetchall()
        val = collections.defaultdict(dict)
        for i, f, v in q("SELECT d.itemID, f.fieldName, v.value FROM itemData d JOIN fields f USING(fieldID) JOIN itemDataValues v USING(valueID) WHERE f.fieldName IN ('title','date')"): val[i][f] = str(v)
        who = {i: fold(n).replace(' ', '') for i, n in q('SELECT ic.itemID, c.lastName FROM itemCreators ic JOIN creators c USING(creatorID) WHERE ic.orderIndex = 0')}
        gone = {i for i, in q('SELECT itemID FROM deletedItems')}
        files = [(p or a, k, path) for a, p, k, path in q("SELECT a.itemID, a.parentItemID, i.key, a.path FROM itemAttachments a JOIN items i ON i.itemID = a.itemID WHERE a.path IS NOT NULL AND lower(a.path) LIKE '%.pdf'") if a not in gone and p not in gone]
        by = collections.defaultdict(list)
        for item, key, path in files:
            y = re.search(r'\b(1[789]|20)\d\d\b', val[item].get('date', ''))
            if y and val[item].get('title'): by[y[0]].append((item, key, path))
        hits = 0
        for r in self.refs:
            for y in near(r['_y']):
                for item, key, path in by.get(y, ()):
                    if who.get(item) and r['_a'] and who[item] != r['_a']: continue
                    if not same_title(r, val[item]['title']): continue
                    p = os.path.join(home, 'Zotero', 'storage', key, path[8:]) if path.startswith('storage:') else path
                    if os.path.isfile(p) and self.keep(r, p, 'zotero', 'title, author and year in Zotero', p): hits += 1
        z.close(); shutil.rmtree(t); self.say(f'  Zotero: {len(files)} PDFs, {hits} matched'); return hits

    def names(self, home):
        seen = {}
        try:
            for p in subprocess.run(['mdfind', '-onlyin', home, 'kMDItemContentType == "com.adobe.pdf"'], capture_output=True, timeout=300).stdout.decode('utf8', 'replace').splitlines(): seen[p] = 1
        except Exception as e: self.say('  Spotlight not used:', str(e)[:60])
        for top in ('Desktop', 'Documents', 'Downloads', 'Google Drive', 'Library/CloudStorage'):
            t0 = time.time()
            for root, dirs, fs in os.walk(os.path.join(home, top)):
                if SKIP.search(root + '/'): dirs[:] = []; continue
                for f in fs:
                    if f.lower().endswith('.pdf'): seen[os.path.join(root, f)] = 1
                if time.time() - t0 > 1200: self.say('  stopped listing', top, 'after 20 minutes'); break
        by = collections.defaultdict(list)
        for p in seen:
            if SKIP.search(p) or '/Zotero/storage/' in p: continue
            n = fold(os.path.basename(p)[:-4])
            for y in set(re.findall(r'(?:1[789]|20)\d\d', n)): by[y].append((n.replace(' ', ''), n, p))
        hits = cloud = 0; w = csv.writer(open(os.path.join(self.d, 'cloud_only.tsv'), 'w', newline=''), delimiter='\t')
        for r in self.refs:
            if len(r['_a']) < 3 or not r['_w']: continue
            for y in near(r['_y']):
                for flat, n, p in by.get(y, ()):
                    if r['_a'] not in flat: continue
                    c = covered(r['_w'], n); pages = len(r['_p']) == 2 and r['_p'][1] > 20 and all(re.search(rf'\b{x}\b', n) for x in r['_p'])
                    try: st = os.stat(p)
                    except OSError: continue
                    local = st.st_blocks > 0
                    if not local:
                        if c >= .6 or pages: w.writerow([r['id'], round(c, 2), p]); cloud += 1
                        continue
                    if (c >= .7 and len(r['_w']) > 1) or pages: why = 'file name: author, year, ' + ('pages' if pages else 'title')
                    elif len(r['_w']) > 2 and covered(r['_w'], first_pages(p)) >= .85: why = 'file name: author, year; title on the first pages'
                    else: continue
                    if self.keep(r, p, 'mac', why, p): hits += 1
        self.say(f'  {len(seen)} PDFs on this Mac by name, {hits} matched, {cloud} more only in the cloud (cloud_only.tsv)')

    def mac(self):
        home = os.environ.get('SWEEP_HOME') or os.path.expanduser('~')
        for part in (self.zotero, self.names):
            try: part(home)
            except Exception as e: self.say('  FAILED', part.__name__, repr(e)[:150])

    # ---- 2, 3 open copies
    def online(self, name, jobs, ask):
        """jobs: (reference, key); ask(reference, key) -> list of addresses. Five failures in a row end the source."""
        done = self.state.setdefault(name, {}); c = collections.Counter(); bad = 0; t = time.time()
        for n, (r, key) in enumerate(jobs, 1):
            if r['id'] in done: c['done before'] += 1; continue
            try: urls = ask(r, key); bad = 0
            except urllib.error.HTTPError as e:
                if e.code in (404, 422): urls = []; bad = 0
                else: urls = None; err = e
            except Exception as e: urls = None; err = e
            if urls is None:
                bad += 1; c['no answer'] += 1
                if bad >= 5: self.say(f'  {name}: STOPPED after five failures in a row: {str(err)[:100]}'); break
                time.sleep(5 * bad); continue
            res = 'no open copy'
            for u in urls[:4]:
                res = self.download(r, u, name, 'open copy')
                if res in ('got', 'cap'): break
            if res == 'cap': self.say('  size limit reached'); break
            done[r['id']] = res; c[res.split()[0] if res.startswith('FAILED') else res] += 1
            if n % 50 == 0: self.save(); self.say(f'  {name}: {n} of {len(jobs)}', dict(c), f'{self.net / 1e6:.0f} MB')
        self.save(); self.say(f'  {name} done:', dict(c), f'{(time.time() - t) / 60:.0f} minutes')

    def unpaywall(self):
        doi = {x['reference_id']: x['doi'] for x in csv.DictReader(open(os.path.join(self.d, 'doi_matches.tsv')), delimiter='\t')}
        for r in self.refs:
            if r.get('doi'): doi.setdefault(r['id'], r['doi'])

        def ask(r, d):
            time.sleep(.2)
            j = json.loads(self.get('https://api.unpaywall.org/v2/' + urllib.parse.quote(d) + '?email=' + urllib.parse.quote(self.email)))
            loc = [j.get('best_oa_location') or {}] + (j.get('oa_locations') or [])
            return list(dict.fromkeys(x['url_for_pdf'] for x in loc if x and x.get('url_for_pdf')))
        self.online('unpaywall', [(r, doi[r['id']]) for r in self.refs if doi.get(r['id'])], ask)

    def fatcat(self):
        # a query on a field that does not exist finds nothing and looks like an empty catalogue: test it first
        j = json.loads(self.get('https://search.fatcat.wiki/fatcat_release/_search?' + urllib.parse.urlencode({'q': 'title:(ants) AND in_ia:true', 'size': 20})))
        if not any(h['_source'].get('ia_pdf_url') for h in j['hits']['hits']): raise RuntimeError('test query brought no PDF address: the query is wrong, not the catalogue empty')

        def ask(r, _):
            time.sleep(1)
            words = ' '.join(r['_t'].split()[:25])
            j = json.loads(self.get('https://search.fatcat.wiki/fatcat_release/_search?' + urllib.parse.urlencode({'q': f'title:({words}) AND in_ia:true', 'default_operator': 'AND', 'size': 5})))
            out = []
            for h in j['hits']['hits']:
                s = h['_source']
                if not same_title(r, s.get('title')) or str(s.get('release_year')) not in near(r['_y']): continue
                if s.get('contrib_names') and r['_a'] not in fold(' '.join(s['contrib_names'])).replace(' ', ''): continue
                if s.get('ia_pdf_url'): out.append(s['ia_pdf_url'])
            return out
        self.online('fatcat', [(r, None) for r in self.refs if r['type'] != 'BookReference' and len(r['_w']) > 2], ask)


def main():
    if len(sys.argv) < 2: sys.exit(__doc__)
    opt = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
    s = Sweep(os.path.expanduser(sys.argv[1]), float(opt('--max-mb', 3000)), opt('--email', 'bfisher@calacademy.org'))
    s.say(len(s.refs), 'references without a PDF')
    for k in opt('--only', 'mac,unpaywall,fatcat').split(','):
        s.say('==', k)
        try: getattr(s, k)()
        except Exception as e: s.say('  FAILED', k, repr(e)[:200])
    n = {i for i, _ in s.sums}; s.say(f'SWEEP DONE: files for {len(n)} references, {s.net / 1e6:.0f} MB downloaded')


if __name__ == '__main__':
    main()
