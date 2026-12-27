#!/usr/bin/env python3
"""
fetch_volumes.py -- one unattended run: papers that lie inside volumes and books scanned for the Biodiversity Heritage Library.

Why (26 Dec 2026): find_missing_pdfs.py matched BHL's list of articles only. BHL also holds whole books, and journal volumes
nobody has cut into articles: 354 of 4,150 missing references. The volume is known from BHL's item list; the page numbers come
from BHL's page table, read once out of its ZIP of all tables (only the rows of our volumes are kept).

  1 mac     the needed references once more on this Mac, with a wide net: Zotero files outside Zotero's own folder, and names
            with the author but no year. Listed with the first page's text for a look by eye, never taken as right.
  2 direct  single addresses (direct.tsv: reference id, name, addresses in order)
  3 whole   whole books (Internet Archive PDF of the same scan)
  4 pages   the pages of an article or chapter as images, one folder per reference: pages/<id>__<volume>/p0001.jpg
  5 choose  after 4: a page number can stand in a volume several times (each paper paged from 1; plates; two volumes that fit).
            For those papers (87 of 287 on 26 Dec 2026) the first page of every place is read, and the one with the paper's
            title is kept; a wrong run is moved to pages_wrong/. Not clear: undecided.tsv and candidates/, for a look by eye.
  6 chosen  (only when named in --only) the places settled by eye: chosen.json {reference id: candidate image name}.
  7 locate  (only when named in --only) papers whose volume has no page labels at BHL, or only running numbers (Zoological
            Magazine, Tokyo: labels 55 and 97 pages off, two wrong papers on 26 Dec 2026): the place comes from the volume's
            own text, by title words, author and printed page numbers; pages into located/<id>/ for a look by eye.
Writes only in FOLDER; can be started again. A source that fails five times in a row is left out and named.

  python3 fetch_volumes.py FOLDER [--max-mb 5000] [--only mac,direct,whole,pages,choose]
jobs.json: list of {id, kind: whole|pages, items: [[BHL item id, Internet Archive name], ...], first, last}
"""
import collections, concurrent.futures, csv, gzip, html, io, json, os, re, shutil, subprocess, sys, tempfile, time, sqlite3, zipfile
import urllib.error, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib
sw = importlib.import_module(next(f[:-3] for f in sorted(os.listdir(sys.path[0]), reverse=True) if re.fullmatch(r'sweep_missing.*\.py', f)))
PAGE_ZIP = 'https://www.biodiversitylibrary.org/data/TSV/hosted/data.zip'   # BHL gives the page table only inside this ZIP (a page.txt beside it: 404, 26 Dec 2026)


class Resumed(io.RawIOBase):
    """A file on a server read like one on disk, by byte ranges: one table can be read out of a large ZIP without the rest. A
    dropped line is taken up again at the byte reached; the end counts only when the size the server gave has been read."""
    def __init__(self, url, say): self.url, self.say, self.at, self.size, self.f, self.drops = url, say, 0, None, None, 0
    def readable(self): return True
    def seekable(self): return True
    def tell(self): return self.at
    def seek(self, n, whence=0):
        if self.size is None: self.open()
        to = n + (0, self.at, self.size)[whence]
        if to != self.at:
            if self.f is not None: self.f.close()
            self.f, self.at = None, to
        return self.at
    def open(self):
        h = dict(sw.UA); h['Accept-Encoding'] = 'identity'
        if self.at: h['Range'] = f'bytes={self.at}-'
        self.f = urllib.request.urlopen(urllib.request.Request(self.url, headers=h), timeout=120)
        if self.at and getattr(self.f, 'status', 206) != 206: raise RuntimeError('the server does not resume')
        if self.size is None:
            self.size = int(self.f.headers.get('Content-Length') or 0)
            if not self.size: raise RuntimeError('the server gives no size: a cut list could not be told from a whole one')
    def readinto(self, b):
        while True:
            try:
                if self.size is not None and self.at >= self.size: return 0
                if self.f is None: self.open()
                d = self.f.read(len(b))
                if d: b[:len(d)] = d; self.at += len(d); return len(d)
                raise OSError('connection ended early')
            except OSError as e:
                self.drops += 1; self.f = None
                if self.drops > 30: raise RuntimeError(f'30 drops, {self.at} of {self.size} bytes read') from e
                self.say(f'  dropped at {self.at / 1e6:.0f} MB, taken up again'); time.sleep(10)


class Fetch(sw.Sweep):
    def jobs(self, kind): return [j for j in json.load(open(os.path.join(self.d, 'jobs.json'))) if j['kind'] == kind]

    def fails(self, ok):
        self.bad = 0 if ok else getattr(self, 'bad', 0) + 1
        if self.bad: time.sleep(5 * self.bad)
        return self.bad >= 5

    # 1 ---- wide net on this Mac, only for needed.json
    def mac(self):
        home = os.environ.get('SWEEP_HOME') or os.path.expanduser('~'); need = set(json.load(open(os.path.join(self.d, 'needed.json'))))
        seen = {}
        for q in (['mdfind', '-onlyin', home, 'kMDItemContentType == "com.adobe.pdf"'], ['mdfind', '-onlyin', home, 'kMDItemContentType == "org.djvu.djvu" || kMDItemFSName == "*.djvu"']):
            try:
                for p in subprocess.run(q, capture_output=True, timeout=300).stdout.decode('utf8', 'replace').splitlines(): seen[p] = 1
            except Exception as e: self.say('  Spotlight not used:', str(e)[:60])
        for top in ('Zotero/storage', 'Desktop', 'Documents', 'Downloads', 'Google Drive', 'Library/CloudStorage'):
            t0 = time.time()
            for root, dirs, fs in os.walk(os.path.join(home, top)):
                if re.search(r'/(antcat|node_modules|\.Trash)(/|$)', root): dirs[:] = []; continue
                for f in fs:
                    if f.lower().endswith(('.pdf', '.djvu')): seen[os.path.join(root, f)] = 1
                if time.time() - t0 > 1200: break
        names = [(sw.fold(os.path.basename(p).rsplit('.', 1)[0]), p) for p in seen if '/antcat/' not in p]
        titles = collections.defaultdict(list)   # Zotero titles -> file names, wherever the files are
        try:
            db = os.path.join(home, 'Zotero', 'zotero.sqlite'); t = tempfile.mkdtemp(); c = os.path.join(t, 'z.sqlite'); shutil.copyfile(db, c)
            if os.path.exists(db + '-wal'): shutil.copyfile(db + '-wal', c + '-wal')
            z = sqlite3.connect(c)
            for title, path, key in z.execute("SELECT v.value, a.path, i.key FROM itemAttachments a JOIN items i ON i.itemID = a.itemID JOIN itemData d ON d.itemID = a.parentItemID JOIN fields f USING(fieldID) JOIN itemDataValues v USING(valueID) WHERE f.fieldName = 'title' AND a.path IS NOT NULL"):
                titles[sw.fold(str(title))].append(re.split(r'[:/]', path)[-1])
            z.close(); shutil.rmtree(t)
        except Exception as e: self.say('  Zotero not read:', repr(e)[:100])
        base = collections.defaultdict(list)
        for p in seen: base[os.path.basename(p)].append(p)
        out = csv.writer(open(os.path.join(self.d, 'mac_wide.tsv'), 'w', newline=''), delimiter='\t'); out.writerow('reference_id score pages MB path reference first_page'.split()); n = 0
        for r in self.refs:
            if r['id'] not in need or not r['_w']: continue
            c = {}
            for t, fs in titles.items():
                if sw.same_title(r, t):
                    for f in fs:
                        for p in base.get(f, ()): c[p] = 2.0
            co = [sw.fold(a.split(',')[0]).replace(' ', '') for a in r['authors'].split(';')]
            for nm, p in names:
                flat = nm.replace(' ', '')
                if len(r['_a']) < 4 or r['_a'] not in flat:
                    if sw.covered(r['_w'], nm) < .8 or len(r['_w']) < 3: continue
                s = sw.covered(r['_w'], nm) + .3 * any(y in nm for y in r['_y']) + .2 * (len(co) > 1 and co[1] in flat)
                if s >= .3: c[p] = max(c.get(p, 0), s)
            for p, s in sorted(c.items(), key=lambda x: -x[1])[:12]:
                try:
                    st = os.stat(p); info = subprocess.run(['pdfinfo', p], capture_output=True, timeout=60).stdout.decode('utf8', 'replace') if st.st_blocks else ''
                    m = re.search(r'Pages:\s+(\d+)', info); out.writerow([r['id'], round(s, 2), m[1] if m else '', st.st_size // 1000000, p, r['full'][:120], sw.first_pages(p, 1)[:150] if st.st_blocks else 'only in the cloud']); n += 1
                except Exception: continue
        self.say(f'  {len(seen)} files by name, {len(titles)} Zotero titles, {n} candidates listed (mac_wide.tsv)')

    # 2 ---- single addresses
    def direct(self):
        ref = {r['id']: r for r in self.refs}; done = self.state.setdefault('direct', {}); c = collections.Counter()
        for l in csv.reader(open(os.path.join(self.d, 'direct.tsv')), delimiter='\t'):
            if done.get(l[0]) == 'got' or l[0] not in ref: continue
            for u in l[2:]:
                res = self.download(ref[l[0]], u, l[1], 'direct address')
                if res == 'got': break
            done[l[0]] = res; c[res.split()[0]] += 1; self.say('  ', l[0], l[1], res)
        self.save(); self.say('  direct done:', dict(c))

    # 3 ---- whole books
    def whole(self):
        ref = {r['id']: r for r in self.refs}; done = self.state.setdefault('whole', {}); c = collections.Counter(); J = self.jobs('whole'); self.bad = 0
        for n, j in enumerate(J, 1):
            for item, ia in j['items']:
                k = j['id'] + ' ' + ia
                if done.get(k) == 'got': c['done before'] += 1; continue
                res = self.download(ref[j['id']], f'https://archive.org/download/{ia}/{ia}.pdf', 'book', ia)
                if res.startswith('FAILED') or res == 'not a PDF': res = self.download(ref[j['id']], f'https://www.biodiversitylibrary.org/itempdf/{item}', 'book', ia) if item else res
                done[k] = res; c[res.split()[0]] += 1; self.save()
                if res == 'cap': self.say('  size limit reached'); return
                if self.fails(not res.startswith('FAILED')): self.say('  whole: STOPPED after five failures in a row:', res); return
                time.sleep(1)
            if n % 10 == 0: self.say(f'  whole: {n} of {len(J)}', dict(c), f'{self.net / 1e6:.0f} MB')
        self.say('  whole done:', dict(c), f'{self.net / 1e6:.0f} MB')

    # 4 ---- pages out of volumes
    def page_rows(self, items):
        keep = os.path.join(self.d, 'pages_of_our_volumes.tsv')
        if os.path.exists(keep): return list(csv.DictReader(open(keep), delimiter='\t'))
        rows = []; t = time.time(); n = 0
        raw = Resumed(PAGE_ZIP, self.say); raw.open()
        z = zipfile.ZipFile(io.BufferedReader(raw, 1 << 20)); m = [i for i in z.infolist() if re.search(r'(^|/)page\.txt$', i.filename, re.I)]
        if len(m) != 1: raise RuntimeError('no page table in the ZIP: ' + ', '.join(z.namelist())[:200])
        m = m[0]; self.say(f"  reading BHL's page table out of its ZIP: {m.compress_size / 1e6:.0f} of {raw.size / 1e6:.0f} MB, not kept")
        with z.open(m) as f:   # zipfile checks the table's checksum at its end: a table cut short is an error
            s = io.TextIOWrapper(f, encoding='utf-8-sig', errors='replace', newline='\n'); head = s.readline().rstrip('\r\n').split('\t')
            ix = {h: head.index(h) for h in ('PageID', 'ItemID', 'SequenceOrder', 'PageNumber')}
            for line in s:
                n += 1; c = line.rstrip('\r\n').split('\t')
                if len(c) > max(ix.values()) and c[ix['ItemID']] in items: rows.append({h: c[i] for h, i in ix.items()})
                if n % 10_000_000 == 0: self.say(f'  {n // 1_000_000} million pages read, {len(rows)} of ours')
        if not rows: raise RuntimeError('no page of our volumes in the list: its form has changed')
        with open(keep + '.new', 'w', newline='') as o:
            w = csv.DictWriter(o, ('PageID', 'ItemID', 'SequenceOrder', 'PageNumber'), delimiter='\t', lineterminator='\n'); w.writeheader(); w.writerows(rows)
        os.replace(keep + '.new', keep); self.say(f'  page list read: {n} pages, {len(rows)} of ours, {(time.time() - t) / 60:.0f} minutes'); return rows

    @staticmethod
    def span(pages, first, last):
        """pages: [(sequence, page id, printed number)] of one volume -> the pages first..last, or None. The run is right when
        first and last are both numbered and lie as far apart as their numbers, give or take plates."""
        num = [(s, int(m[1])) for s, i, p in pages if (m := re.search(r'(\d+)\s*\]?$', p or ''))]
        best = None
        for a in (s for s, p in num if p == first):
            for b in (s for s, p in num if p == last):
                d = (b - a) - (last - first)
                if b >= a and -1 <= d <= 8 and (best is None or d < best[0]): best = (d, a, b)
        return [(s, i) for s, i, p in pages if best[1] <= s <= best[2]] if best else None

    @classmethod
    def spans(cls, pages, first, last):
        """every place in one volume where the pages first..last can stand; two images of one page count once"""
        out = []; at = [s for s, i, p in pages if (m := re.search(r'(\d+)\s*\]?$', p or '')) and int(m[1]) == first]
        for a in at:
            if out and a - out[-1][0][0] <= 2: continue
            run = cls.span([x if x[0] == a or not re.search(r'(?<!\d)%d\s*\]?$' % first, x[2] or '') or first == last else (x[0], x[1], '') for x in pages if x[0] >= a], first, last)
            if run and run[0][0] == a: out.append(run)
        return out

    def volumes(self, J):
        by = collections.defaultdict(list)
        for x in self.page_rows({str(i) for j in J for i, _ in j['items']}): by[x['ItemID']].append((int(x['SequenceOrder']), x['PageID'], x['PageNumber']))
        for v in by.values(): v.sort()
        return by

    def picture(self, ia, seq, pid, f):
        """one page image into f; '' or what went wrong"""
        err = ''
        for u in (f'https://archive.org/download/{ia}/page/n{seq - 1}_w1800.jpg', f'https://www.biodiversitylibrary.org/pageimage/{pid}'):
            try:
                self.net += self.get(u, f + '.part', 90) or 0
                if open(f + '.part', 'rb').read(3) == b'\xff\xd8\xff': os.replace(f + '.part', f); return ''
                err = 'not a picture'
            except Exception as e: err = str(e)[:80]
        if os.path.exists(f + '.part'): os.remove(f + '.part')
        return err

    # 5 ---- the right place where a page number occurs more than once
    def choose(self):
        J = self.jobs('pages'); by = self.volumes(J); ref = {r['id']: r for r in self.refs}; done = self.state.setdefault('choose', {}); c = collections.Counter(); self.bad = 0
        have = subprocess.run(['tesseract', '--list-langs'], capture_output=True, timeout=30).stdout.decode().split(); lang = '+'.join(l for l in ('eng', 'fra', 'deu', 'ita', 'spa') if l in have)
        if 'eng' not in lang: raise RuntimeError('tesseract has no English')
        und = open(os.path.join(self.d, 'undecided.tsv'), 'a')
        for n, j in enumerate(J, 1):
            i = j['id']; places = [(ia, run) for item, ia in j['items'] for run in self.spans(by.get(str(item), []), j['first'], j['last'])]
            if len(places) < 2 or done.get(i): continue
            to = os.path.join(self.d, 'candidates', i); os.makedirs(to, exist_ok=True); score = []; err = ''
            for k, (ia, run) in enumerate(places):
                f = os.path.join(to, f'{k:02d}__{ia}__{run[0][0]}.jpg'); err = '' if os.path.exists(f) else self.picture(ia, *run[0], f)
                if err: break
                t = subprocess.run(['tesseract', f, '-', '-l', lang], capture_output=True, timeout=300).stdout.decode('utf8', 'replace'); t = sw.fold(t); time.sleep(.3)
                score.append(sw.covered([w for w in ref[i]['_w'] if len(w) > 3], t) + .3 * (len(ref[i]['_a']) > 3 and ref[i]['_a'] in t.replace(' ', '')))
            if self.fails(not err): self.say('  choose: STOPPED after five failures in a row:', err); break
            if err: c['FAILED'] += 1; continue
            o = sorted(range(len(score)), key=lambda k: -score[k]); best = o[0]
            if score[best] < .6 or score[best] - score[o[1]] < .2:
                und.write('\t'.join([i, ' '.join(f'{x:.2f}' for x in score), ref[i]['full'][:150]]) + '\n'); und.flush(); done[i] = 'undecided'; c['undecided'] += 1; self.save(); continue
            ia, run = places[best]; now = next((q for item, a in j['items'] if (q := self.span(by.get(str(item), []), j['first'], j['last']))), None); d = os.path.join(self.d, 'pages')
            if now == run and self.state.get('pages', {}).get(i) == 'got': done[i] = 'right before'; c['right before'] += 1; self.save(); continue
            for x in [x for x in os.listdir(d) if x.startswith(i + '__')]:
                w = os.path.join(self.d, 'pages_wrong'); os.makedirs(w, exist_ok=True); os.replace(os.path.join(d, x), os.path.join(w, f'{x}__{int(time.time())}'))
            err = self.run_pages(i, ia, run); self.state.setdefault('pages', {})[i] = 'FAILED ' + err if err else 'got'
            if not err: done[i] = 'other place taken'
            c['FAILED' if err else 'other place taken'] += 1; self.save()
            if self.net > self.cap: self.say('  size limit reached'); break
            if n % 20 == 0: self.say(f'  choose: {n} of {len(J)}', dict(c), f'{self.net / 1e6:.0f} MB')
        self.save(); self.say('  choose done:', dict(c), f'{self.net / 1e6:.0f} MB')

    def chosen(self):
        """chosen.json {reference id: name of its right candidate image}, settled by eye: fetch that run in place of the present one"""
        J = {j['id']: j for j in self.jobs('pages')}; by = self.volumes(list(J.values())); done = self.state.setdefault('chosen', {}); c = collections.Counter()
        for i, name in json.load(open(os.path.join(self.d, 'chosen.json'))).items():
            if done.get(i) == name: c['done before'] += 1; continue
            _, ia, seq = os.path.splitext(name)[0].split('__'); j = J[i]
            run = next((r for item, a in j['items'] if a == ia for r in self.spans(by.get(str(item), []), j['first'], j['last']) if r[0][0] == int(seq)), None)
            if not run: self.say('  chosen: no such place', i, name); c['FAILED'] += 1; continue
            d = os.path.join(self.d, 'pages')
            for x in [x for x in os.listdir(d) if x.startswith(i + '__')] if done.get(i) != 'part ' + name else []:
                w = os.path.join(self.d, 'pages_wrong'); os.makedirs(w, exist_ok=True); os.replace(os.path.join(d, x), os.path.join(w, f'{x}__{int(time.time())}'))
            err = self.run_pages(i, ia, run); done[i] = 'part ' + name if err else name; c['FAILED' if err else 'got'] += 1
            if err: self.say('  chosen:', i, err)
            else: self.state.setdefault('pages', {})[i] = 'got'
            self.save()
        self.say('  chosen done:', dict(c))

    # 7 ---- places found by the volume's own text, where BHL's page labels are missing or are running numbers only
    def volume_text(self, ia):
        """the Internet Archive's text of a volume, one string per image, first image first"""
        d = os.path.join(self.d, 'volume_text'); os.makedirs(d, exist_ok=True); keep = os.path.join(d, ia + '.json')
        if os.path.exists(keep): return json.load(open(keep))
        u = f'https://archive.org/download/{ia}/{ia}'; t = os.path.join(d, ia + '.part')
        try:
            self.net += self.get(u + '_hocr_pageindex.json.gz', t, 120, 1) or 0; ix = json.loads(gzip.open(t).read())
            self.net += self.get(u + '_hocr_searchtext.txt.gz', t, 300, 2) or 0; raw = gzip.open(t).read().decode('utf8', 'replace'); P = [raw[x[0]:x[1]] for x in ix]
        except Exception:
            self.net += self.get(u + '_djvu.xml', t, 900, 2) or 0
            P = [' '.join('\n' + ' '.join(html.unescape(w) for w in re.findall(r'<WORD[^>]*>([^<]*)</WORD>', l)) for l in re.findall(r'<LINE>(.*?)</LINE>', o, re.S))
                 for o in re.findall(r'<OBJECT.*?</OBJECT>', open(t, encoding='utf8', errors='replace').read(), re.S)]
        os.remove(t)
        if len(P) < 10: raise RuntimeError(f'only {len(P)} pages of text')
        with open(keep + '.new', 'w') as f: json.dump(P, f, ensure_ascii=False)
        os.replace(keep + '.new', keep); return P

    @staticmethod
    def printed(P, first, reach=15):
        """[(support, image index)] where the printed page `first` stands: the pages around it carry the numbers that belong there"""
        num = [{int(x) for l in ([x for x in p.split('\n') if x.strip()] or [''])[:3] + ([x for x in p.split('\n') if x.strip()] or [''])[-3:] for x in re.findall(r'(?<!\d)\d{1,4}(?!\d)', l)} for p in P]
        out = []
        for k in range(len(P)):
            n = sum((first + j) in num[k + j] for j in range(-reach, reach + 1) if 0 <= k + j < len(P) and first + j > 0); out.append((n, k))
        return out

    def locate(self):
        """locate.json: ids to look for, or {id: {"ia": name, "from": image, "to": image}} (or a list of these) for ranges settled by hand"""
        J = {j['id']: j for j in self.jobs('pages')}; ref = {r['id']: r for r in self.refs}; done = self.state.setdefault('locate', {}); c = collections.Counter(); want = json.load(open(os.path.join(self.d, 'locate.json')))
        rep = open(os.path.join(self.d, 'located.tsv'), 'a')
        for i, how in want.items():
            mark = 'got ' + json.dumps(how, sort_keys=True) if how else 'got'
            if done.get(i) == mark: c['done before'] += 1; continue
            j = J[i]; n = j['last'] - j['first'] + 1; best = []; err = ''
            if how: best = [(9, h['ia'], h['from'], h['to'], 'range settled by hand') for h in (how if isinstance(how, list) else [how])]
            else:
                w = [x for x in ref[i]['_w'] if len(x) > 3]; a = ref[i]['_a']
                for item, ia in j['items']:
                    try: P = self.volume_text(ia)
                    except Exception as e: err = str(e)[:90]; self.say('  locate: no text of', ia, err); continue
                    sup = {k: m for m, k in self.printed(P, j['first'])}
                    for k, p in enumerate(P):
                        t = sw.fold(p); v = sw.covered(w, t) + .3 * (len(a) > 3 and a in t.replace(' ', '')) + .5 * min(1, sup[k] / 8); best.append((round(v, 2), ia, k, min(len(P) - 1, k + n - 1), f'words and author, page numbers near it: {sup[k]}'))
                best.sort(key=lambda x: (-x[0], x[1], x[2])); best = best[:3]
            if not best: c['no text'] += 1; continue
            for x in best: rep.write('\t'.join([i, *map(str, x), ref[i]['full'][:120]]) + '\n')
            rep.flush(); bad = 0
            for r, (v, ia, x, y, why) in enumerate(best):
                if r and v < best[0][0] - .25: break
                to = os.path.join(self.d, 'located', i, f'{r}__{ia}'); os.makedirs(to, exist_ok=True)
                # wide margins: the text and the images of a volume can be 3 or more apart
                q = [k for k in range(max(0, x - 6), y + 8)] if not how else list(range(x, y + 1))
                if r and not how: q = q[3:10]   # of a second or third place only its beginning
                q = [k for k in q if not os.path.exists(os.path.join(to, f'n{k:04d}.jpg'))]
                with concurrent.futures.ThreadPoolExecutor(3) as e: bad += sum(bool(z) for z in e.map(lambda k: self.picture(ia, k + 1, '0', os.path.join(to, f'n{k:04d}.jpg')), q))
            done[i] = f'{bad} pages failed' if bad else mark; c['FAILED' if bad else 'got'] += 1; self.save(); self.say(f'  locate {i}: {best[0][0]} {best[0][1]} images {best[0][2]}-{best[0][3]}' + (f', {bad} failed' if bad else ''))
            if self.net > self.cap: self.say('  size limit reached'); break
        self.save(); self.say('  locate done:', dict(c), f'{self.net / 1e6:.0f} MB')

    def run_pages(self, i, ia, run):
        to = os.path.join(self.d, 'pages', f'{i}__{ia}'); os.makedirs(to, exist_ok=True)
        for k, (seq, pid) in enumerate(run, 1):
            f = os.path.join(to, f'p{k:04d}.jpg')
            if os.path.exists(f): continue
            err = self.picture(ia, seq, pid, f)
            if err: return err
            time.sleep(.4)
        return ''

    def pages(self):
        J = self.jobs('pages'); by = self.volumes(J)
        done = self.state.setdefault('pages', {}); c = collections.Counter(); self.bad = 0
        lost = csv.writer(open(os.path.join(self.d, 'pages_not_found.tsv'), 'w', newline=''), delimiter='\t')
        for n, j in enumerate(J, 1):
            if done.get(j['id']) == 'got': c['done before'] += 1; continue
            for item, ia in j['items']:
                run = self.span(by.get(str(item), []), j['first'], j['last'])
                if run: break
            if not run: lost.writerow([j['id'], j['first'], j['last'], ' '.join(i[1] for i in j['items'])]); done[j['id']] = 'page numbers not found'; c['page numbers not found'] += 1; continue
            err = self.run_pages(j['id'], ia, run)
            done[j['id']] = 'FAILED ' + err if err else 'got'; c['FAILED' if err else 'got'] += 1
            if self.fails(not err): self.say('  pages: STOPPED after five failures in a row:', err); break
            if self.net > self.cap: self.say('  size limit reached'); break
            if n % 20 == 0: self.save(); self.say(f'  pages: {n} of {len(J)}', dict(c), f'{self.net / 1e6:.0f} MB')
        self.save(); self.say('  pages done:', dict(c), f'{self.net / 1e6:.0f} MB')


def main():
    if len(sys.argv) < 2: sys.exit(__doc__)
    opt = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
    s = Fetch(os.path.expanduser(sys.argv[1]), float(opt('--max-mb', 5000)), '')
    for k in opt('--only', 'mac,direct,whole,pages,choose').split(','):
        s.say('==', k)
        try: getattr(s, k)()
        except Exception as e: s.say('  FAILED', k, repr(e)[:200])
    s.save(); s.say(f'VOLUMES DONE: {s.net / 1e6:.0f} MB downloaded')


if __name__ == '__main__':
    main()
