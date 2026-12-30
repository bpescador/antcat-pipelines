#!/usr/bin/env python3
"""
compare_history.py -- Bolton's NGC against AntCat's STORED history, one kind of line at a time. READ ONLY.

Why (Brian, 6 Dec 2026): the July 2026 comparisons ran all kinds together against AntCat's rendered history text and
never reached a final version. AntCat's history is now structured (type, other name, reference, pages), so each NGC
line and citation can be matched on ids. Clear updates go to a scripted write, questions to Bradley, and the kinds
reported complete are confirmed by the same comparison.

  python3 bolton/compare_history.py --ngc NEW/bolton_species_blocks.jsonl --antcat PREFIX --out OUTDIR
      PREFIX = path prefix of bolton/history_items_export.rb's four TSV files (..._history_items.tsv and so on)
      [--decided REGISTER] = bolton/antcat_differences.py's register: the lines AntCat changed on purpose, with the
      reason. Always give it (Brian, 29 Dec 2026): without it our own corrections come back as questions.

Every NGC citation on a line of a compared kind gets one result:
  present              AntCat has an item of that kind, for that other name, citing that paper
  present, other page  as above, but the pages share no number
  citation missing     AntCat has the line (kind and other name) but not this citation
  under another name   AntCat cites the paper under that kind, for a different other name
  in free text         a free-text history item of the protonym cites the paper (not yet structured)
  line missing         AntCat has no item of that kind for that other name
  ngc citation unread  the citation could not be read as author, year: page
  decided difference   AntCat had this citation and changed, moved or deleted it on purpose (--decided); column
                       "decided" says when, what AntCat has now and why. No action, unless Bolton has changed his line
For a missing citation the AntCat reference is resolved (Bolton key, then author and year); "ref" says how.

Outputs in OUTDIR:
  history_compare_all.tsv      every citation that is not "present"
  history_compare_summary.txt  counts by kind and result; pairing counts
  antcat_only.tsv              AntCat items of a compared kind whose paper the NGC entry does not cite (counts toward
                               "AntCat has more"; no action)
"""
import argparse, csv, json, os, re, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # protonym.py is at the repo root
from ngc_lines import lines, fold
from citation_match import _same_author, _fold, _edit1
from parse_antcat import gstem
from diff_depositories import surname_first, orig_genus, full_name

csv.field_size_limit(10**9)
SPECIES_GROUP = {'SpeciesName', 'SubspeciesName', 'InfrasubspeciesName'}
# NGC kind -> (AntCat types, how the other name is compared)
KMAP = {
    'status_as_species':    (['StatusAsSpecies'], None),
    'subspecies_of':        (['SubspeciesOf'], 'epithet'),
    'junior_synonym_of':    (['JuniorSynonymOf'], 'epithet'),
    'senior_synonym_of':    (['SeniorSynonymOf'], 'epithet'),
    'synonym_of':           (['SeniorSynonymOf', 'JuniorSynonymOf'], 'epithet'),
    'combination_in':       (['CombinationIn'], 'genus'),
    'forms':                (['FormDescriptions'], None),
    'unavailable_infrasub': (['UnavailableInfrasubspecificName', 'DeclaredUnavailableInfrasubspecificName'], None),
    'misspelling':          (['MisspelledAs'], None),
    'material_referred':    (['MaterialReferredTo', 'MaterialOfUnavailableNameReferredHere'], None),
    'unidentifiable':       (['IncertaeSedisIn', 'UnplacedUnidentifiableTaxon', 'SubgenusIndeterminate'], None),
}


def rd(path):
    return list(csv.DictReader(open(path, encoding='utf-8'), delimiter='\t', quoting=csv.QUOTE_NONE))


def az(s): return re.sub(r'[^a-z]', '', _fold(s or '').lower())
def year4(s):
    m = re.search(r'(1[6789]\d\d|20\d\d)', s or ''); return m.group(1) if m else ''
def nums(s): return set(re.findall(r'\d+|[ivxlc]{2,}', (s or '').lower()))


def ngc_authors(a):
    """'Silva, T.S.R. & Brandão' -> ['silva', 'brandao']; 'França, Fernandes, et al.' -> ['franca', 'fernandes'];
    'Buren, in Smith, M.R.' -> ['buren'] (the container's authors: ngc_container)"""
    a = re.sub(r'\bet al\.?', '', a or '')
    a = re.sub(r',?\s+in\s+.*$', '', a)
    a = a.replace('.', '. ').replace('  ', ' ') if re.search(r'[a-z]\. [A-Z]', a) else a   # "Hita Garcia. Fischer & Peters"
    out = []
    for g in re.split(r'&|,', a):
        g = g.strip()
        if not g or re.fullmatch(r'(?:[A-Z]\.?[\s\-]?)+(?:de|del|da|van|von)?', g):
            continue
        out.append(az(g))
    return [x for x in out if x]


def ngc_container(a):
    """'Buren, in Smith, M.R.' -> ['smith']; '' when the citation is not 'X, in Y'"""
    m = re.search(r',?\s+in\s+(.*)$', a or '')
    return ngc_authors(m.group(1)) if m else []


EPI_ENDINGS = ('us', 'a', 'um', 'is', 'e', 'es', 'i', 'ii', 'ae', 'er', 'ra', 'rum', 'ris', 're', 'or', 'os', 'on', 'ei', 'orum', 'arum')


def stems(e):
    e = az(e)
    return {e} | {e[:-len(x)] for x in EPI_ENDINGS if e.endswith(x) and len(e) - len(x) >= 3}


def same_epithet(a, b):
    """gender and spelling variants of one epithet: misturus/mistura, barbarus/barbara, taprobanae/taprobane"""
    a, b = (az(x).replace('w', 'v').replace('j', 'i').replace('y', 'i') for x in (a, b))
    if stems(a) & stems(b):
        return True
    return len(a) >= 7 and len(b) >= 7 and a[:1] == b[:1] and _edit1(a, b)


def ngc_epithet(target):
    """the epithet of an NGC target: 'subdentata Pergande' -> subdentata; 'nodosa (nomen oblitum)' -> nodosa"""
    for w in re.sub(r'\([^)]*\)', ' ', (target or '').replace('*', '')).split():
        if re.fullmatch(r"[a-z][a-z\-]+", w):
            return w
    return ''


TAXT_KIND = {'status_as_species': r'Status as species', 'subspecies_of': r'(Currently )?[Ss]ubspecies of',
             'junior_synonym_of': r'(Junior synonym|Synonym)\b', 'senior_synonym_of': r'Senior synonym\b',
             'synonym_of': r'(Senior synonym|Junior synonym|Synonym|\[Note)',
             'combination_in': r'\[?[Cc]ombination ', 'forms': r'\{ref \d+\}', 'unavailable_infrasub': r'.{0,40}unavailable',
             'misspelling': r'\[?(Misspelled|.{0,60}incorrect)', 'material_referred': r'.{0,30}[Mm]aterial',
             'unidentifiable': r'.{0,30}(nidentifiable|ncertae|omen dubium|omen oblitum|ndeterminate|xcluded)'}


def ref_authors(s):
    return [az(x.split(',')[0]) for x in (s or '').split(';') if x.strip()]


def genus_parts(name):
    """'C. (Tanaemyrmex)' -> ('c', 'tanaemyrmex'); 'Ectatomma' -> ('ectatomma', '')"""
    name = re.sub(r'</?i>', '', name or '')
    m = re.search(r'\(([^)]+)\)', name)
    g = name.split('(')[0].split()
    return (az(g[0]) if g else '', az(m.group(1)) if m else '')


def main():
    ap = argparse.ArgumentParser()
    for k in ('ngc', 'antcat', 'out'):
        ap.add_argument('--' + k, required=True)
    ap.add_argument('--decided', default='')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    R = {r['id']: r for r in rd(a.antcat + '_references.tsv')}
    for r in R.values():
        r['au'] = ref_authors(r['authors'])
    by_ay = defaultdict(list)                        # (first author, year) -> refs; a nested ref also under its own authors
    for r in R.values():
        if r['au']:
            for y in {r['year'], year4(r['stated_year'])} - {''}:
                by_ay[(r['au'][0], y)].append(r)
    by_bolton = defaultdict(list)
    for r in R.values():
        if r['bolton_key']:
            by_bolton[fold(r['bolton_key'])].append(r)
    P = {p['id']: p for p in rd(a.antcat + '_protonyms.tsv')}
    T = {t['id']: t for t in rd(a.antcat + '_taxa.tsv')}
    items = defaultdict(list)
    for h in rd(a.antcat + '_history_items.tsv'):
        items[h['protonym_id']].append(h)

    reg, used_reg = defaultdict(list), set()         # protonym id -> the lines changed on purpose
    for n, d in enumerate(rd(a.decided) if a.decided else []):
        if d['action'] in ('changed', 'deleted', 'moved') and d['old_reference_id']:
            d['n'] = n; reg[d['protonym_id']].append(d)

    # ---- pair NGC entries with AntCat protonyms: epithet + first author + year, then original genus, then full name
    AK = defaultdict(list)
    for p in P.values():
        if p['name_type'] not in SPECIES_GROUP:
            continue
        r = R.get(p['reference_id'])
        if not r or not r['au']:
            continue
        ep = az(p['name'].split()[-1])
        for y in {r['year'], year4(r['stated_year'])} - {''}:
            AK[(ep, surname_first(r['authors']), y)].append(p)
    N = [json.loads(l) for l in open(a.ngc, encoding='utf-8') if l.strip()]
    NK = defaultdict(list)
    for b in N:
        toks = (b.get('original_combination') or '').split()
        NK[(az(toks[-1] if toks else b['epithet']), surname_first(b['author']), year4(b['year']))].append(b)
    pairs, amb = [], 0
    for k, nl in NK.items():
        al = list({p['id']: p for p in AK.get(k, [])}.values())
        if not al:
            continue
        if len(al) == 1 and len(nl) == 1:
            pairs.append((nl[0], al[0])); continue
        used = set()
        for b in nl:
            c = [p for p in al if orig_genus(p['name']) == orig_genus(b['original_combination']) and p['id'] not in used]
            if len(c) > 1:
                c = [p for p in c if full_name(p['name']) == full_name(b['original_combination'])]
            if len(c) == 1:
                pairs.append((b, c[0])); used.add(c[0]['id'])
            else:
                amb += 1
    paired_p = {p['id'] for _, p in pairs}
    # the AntCat protonyms of the NGC entries of a genus, by epithet: an NGC line names its other name by epithet
    # only ("Senior synonym of mccooki"), and AntCat may spell that name differently (maccooki)
    in_genus = defaultdict(list)
    for b, p in pairs:
        in_genus[b['genus']].append((b['epithet'], p['id']))

    def target_protonyms(b, target):
        t = ngc_epithet(target)
        return {pid for ep, pid in in_genus.get(b['genus'], []) if t and same_epithet(t, ep)}

    def ref_matches(c, r, rid=None):
        """how NGC citation c names AntCat reference r: 'exact' (the resolved reference, or author, year and letter),
        'letter' (author and year, another letter), 'near' (a year apart: online-early), or False"""
        if not r or not r['au']:
            return False
        if rid and r['id'] == rid:
            return 'exact'
        ca, cc = ngc_authors(c.author), ngc_container(c.author)
        if not ca:
            return False
        ys = {r['year'], year4(r['stated_year'])} - {''}
        cy = year4(c.year)
        if not ys or not cy:
            return False
        if cc and not _same_author(ca[0], r['au'][0]):          # "X, in Y": AntCat may cite the container Y
            if not _same_author(cc[0], r['au'][0]):
                return False
        elif not _same_author(ca[0], r['au'][0]):
            return False
        elif len(ca) > 1 and len(r['au']) > 1 and not _same_author(ca[1], r['au'][1]):
            return False
        elif len(ca) == 1 and len(r['au']) > 1 and 'et al' not in c.author and not cc:
            return False                                        # Bolton names both authors of a two-author paper
        elif len(ca) > 1 and len(r['au']) == 1:
            return False
        if cy in ys:
            suf = c.year[4:]
            bsuf = (re.search(r'(?:1[6789]|20)\d\d([a-z]?)\s*$', r['bolton_key'] or '') or [None, None])[1]
            if not suf or suf == r['year_suffix'] or suf == bsuf or (not r['year_suffix'] and bsuf is None):
                return 'exact'
            return 'letter'
        return 'near' if any(abs(int(cy) - int(y)) == 1 for y in ys) else False

    def find(c, rid, hs):
        """the item among hs that cites c's paper: exact first; another letter or a year apart only when a page agrees"""
        best = None
        for h in hs:
            m = ref_matches(c, R.get(h['reference_id']), rid)
            if m == 'exact':
                if not nums(c.pages) or nums(c.pages) & nums(h['pages']):
                    return h, m
                best = best or (h, m)
            elif m and nums(c.pages) & nums(h['pages']):
                best = best or (h, m)
        return best or (None, None)

    def resolve(c):
        """(reference id or '', how)"""
        ca = ngc_authors(c.author)
        if not ca:
            return '', 'not read'
        bk = by_bolton.get(fold(re.sub(r',', '', c.author) + ' ' + c.year), [])
        if len(bk) == 1:
            return bk[0]['id'], 'bolton key'
        cand = [r for r in by_ay.get((ca[0], year4(c.year)), []) if ref_matches(c, r) in ('exact', 'letter')]
        if not cand:                                    # spelling variants of the first author
            cand = [r for (au, y), rs in by_ay.items() if y == year4(c.year) and au[:1] == ca[0][:1] and _same_author(au, ca[0])
                    for r in rs if ref_matches(c, r) in ('exact', 'letter')]
        suf = c.year[4:]
        if len(cand) > 1:
            s = [r for r in cand if r['year_suffix'] == suf]
            if len(s) == 1:
                return s[0]['id'], 'author, year and letter'
            return '', f'{len(cand)} candidates'
        if len(cand) == 1:
            if cand[0]['year_suffix'] == suf:
                return cand[0]['id'], 'author, year and letter'
            return cand[0]['id'], f"author and year (AntCat letter '{cand[0]['year_suffix']}')"
        return '', 'no AntCat reference'

    def other_name(h):
        if h['object_protonym_id']:
            return P.get(h['object_protonym_id'], {}).get('name', '')
        if h['object_taxon_id']:
            return T.get(h['object_taxon_id'], {}).get('name', '')
        return re.sub(r'</?i>', '', h['text_value'] or '')

    def same_target(how, target, h):
        if how is None:
            return True
        o = other_name(h)
        if how == 'epithet':
            t = ngc_epithet(target)
            return bool(t) and bool(o) and same_epithet(t, o.split()[-1])
        ng, ns = genus_parts(target); ag, as_ = genus_parts(o)
        if ns or as_:
            return ns == as_ and (len(ng) <= 1 or not ag or ng == ag or True)
        return ng == ag

    def decided(c, rid, types, pid):
        """the register's change of the AntCat line this NGC citation agrees with (kind, paper, page), or None"""
        for d in reg.get(pid, []):
            if d['type'] in types and ref_matches(c, R.get(d['old_reference_id']), rid) \
                    and (not nums(c.pages) or nums(c.pages) & nums(d['old_pages'])):
                return d
        return None

    def now(d):
        if d['action'] == 'deleted':
            return 'deleted'
        t = f"{d['new_type'] or d['type']}: {d['new_ref_key']}: {d['new_pages']}"
        return f"moved to protonym {d['moved_to_protonym_id']}, {t}" if d['action'] == 'moved' else t

    rows, only = [], []
    summ, acts = Counter(), Counter()
    for b, p in pairs:
        its = items.get(p['id'], [])
        taxts = [h for h in its if h['type'] == 'Taxt']
        cited = set()                                   # AntCat item ids the NGC entry accounts for
        for l in lines(b['block_text']):
            if l.kind not in KMAP:
                continue
            types, how = KMAP[l.kind]
            same_kind = [h for h in its if h['type'] in types]
            same_line = [h for h in same_kind if same_target(how, l.target, h)]
            if not same_line and how == 'epithet':        # second pass: the other name by its NGC entry's protonym
                tp = target_protonyms(b, l.target)
                same_line = [h for h in same_kind if h['object_protonym_id'] in tp]
            free_lines = [h for h in taxts if re.match(TAXT_KIND[l.kind], h['taxt'])]
            free = {m for h in free_lines for m in re.findall(r'\{ref (\d+)\}', h['taxt'])}
            for c in l.cites:
                rid, howres = resolve(c) if c.author else ('', '')
                if not c.author:
                    res, hit = 'ngc citation unread', None
                else:
                    hit, m = find(c, rid, same_line)
                    if hit and (not nums(c.pages) or nums(c.pages) & nums(hit['pages'])):
                        res = 'present'
                    elif hit and rid and hit['reference_id'] != rid:
                        # same authors and year, no page in common, and the NGC's own key names another AntCat
                        # reference: two papers of one year, and AntCat cites the other one here
                        res, hit = 'citation missing', None
                    elif hit:
                        res = 'present, other page'
                    elif any(ref_matches(c, R.get(x), rid) == 'exact' for x in free):
                        res = 'in free text'
                    elif free_lines and not same_line and l.kind != 'forms':
                        res = 'in free text'              # AntCat has the line as free text: not comparable yet
                    elif same_line:
                        res = 'citation missing'          # the line exists; the paper may be cited for other names too
                    else:
                        hit, m = find(c, rid, same_kind)
                        if hit and m == 'exact' and nums(c.pages) & nums(hit['pages']):
                            res = 'under another name'
                        else:
                            res, hit = 'line missing', None
                if hit:
                    cited.add(hit['id'])
                d = decided(c, rid, types, p['id']) if c.author and res != 'present' else None
                if d:
                    res = 'decided difference'; used_reg.add(d['n'])
                summ[(l.kind, res)] += 1
                if res == 'present':
                    continue
                solved = howres in ('bolton key', 'author, year and letter')
                action = {'citation missing': 'add citation' if solved and c.pages else 'add citation, reference to settle',
                          'line missing': 'new line', 'under another name': 'check the other name',
                          'present, other page': 'check the page', 'in free text': 'none (AntCat free text)',
                          'decided difference': 'none (changed on purpose)',
                          'ngc citation unread': 'NGC citation to read'}[res]
                acts[(l.kind, action)] += 1
                lt = {(h['type'], h['object_protonym_id'], h['object_taxon_id']) for h in same_line}
                lt = next(iter(lt)) if len(lt) == 1 else ('', '', '')         # the AntCat line a citation would join
                # the same paper and page under another kind of the status block: a conflict, not an addition
                block = {'StatusAsSpecies', 'SubspeciesOf', 'JuniorSynonymOf'}
                els = [h for h in its if h['type'] in block and h['type'] not in types and c.author
                       and ref_matches(c, R.get(h['reference_id']), rid) == 'exact' and nums(c.pages) & nums(h['pages'])] \
                    if set(types) & block else []
                rows.append(dict(kind=l.kind, result=res, action=action, line_type=lt[0],
                                 elsewhere='; '.join(f"{h['type']} {other_name(h)}: {h['pages']}" for h in els), line_object_protonym_id=lt[1],
                                 line_object_taxon_id=lt[2], protonym_year=R.get(p['reference_id'], {}).get('year', ''),
                                 ref_year=R[rid]['year'] if rid else '', genus=b['genus'], ngc_entry=f"{b['original_combination']} {b['author']}, {b['year']}",
                                 protonym_id=p['id'], antcat_protonym=p['name'], target=l.target, citation=c.raw,
                                 ngc_pages=c.pages, ngc_note=c.note, ref_id=rid, ref=howres,
                                 ref_key=R[rid]['key'] if rid else '',
                                 antcat_has=(f"{other_name(hit)}: {R.get(hit['reference_id'], {}).get('key', '')}: {hit['pages']}" if hit else ''),
                                 decided=f"{d['date']}, {d['run']}: now {now(d)}. {d['reason']}" if d else '',
                                 ngc_line=l.text[:600]))
        for h in its:
            if h['type'] in {t for ts, _ in KMAP.values() for t in ts} and h['id'] not in cited and h['reference_id']:
                only.append(dict(type=h['type'], protonym_id=p['id'], antcat_protonym=p['name'], other=other_name(h),
                                 ref_key=R.get(h['reference_id'], {}).get('key', ''), pages=h['pages'], item_id=h['id']))

    cols = ['kind', 'result', 'action', 'genus', 'ngc_entry', 'protonym_id', 'antcat_protonym', 'target', 'citation', 'ngc_pages',
            'ngc_note', 'ref_id', 'ref', 'ref_key', 'antcat_has', 'line_type', 'line_object_protonym_id',
            'line_object_taxon_id', 'protonym_year', 'ref_year', 'elsewhere', 'decided', 'ngc_line']
    with open(f'{a.out}/history_compare_all.tsv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter='\t'); w.writeheader(); w.writerows(rows)
    with open(f'{a.out}/antcat_only.tsv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(only[0]), delimiter='\t'); w.writeheader(); w.writerows(only)
    sg = sum(1 for p in P.values() if p['name_type'] in SPECIES_GROUP)
    with open(f'{a.out}/history_compare_summary.txt', 'w', encoding='utf-8') as f:
        f.write(f"NGC entries {len(N)}; AntCat species-group protonyms {sg}; paired {len(pairs)} "
                f"({len(N) - len(pairs)} NGC entries not paired, {amb} of them ambiguous; {sg - len(paired_p)} AntCat protonyms not paired)\n\n")
        res = ['present', 'decided difference', 'present, other page', 'citation missing', 'line missing', 'under another name', 'in free text', 'ngc citation unread']
        f.write(f"{'kind':22s}" + ''.join(f"{r[:19]:>20s}" for r in res) + '\n')
        for k in KMAP:
            f.write(f"{k:22s}" + ''.join(f"{summ[(k, r)]:20d}" for r in res) + '\n')
        al = ['add citation', 'add citation, reference to settle', 'new line', 'check the other name', 'check the page']
        f.write('\n' + f"{'kind':22s}" + ''.join(f"{r[:24]:>26s}" for r in al) + '\n')
        for k in KMAP:
            f.write(f"{k:22s}" + ''.join(f"{acts[(k, r)]:26d}" for r in al) + '\n')
        oc = Counter(o['type'] for o in only)
        f.write('\nAntCat items the NGC entry does not cite (AntCat has more): ' + ', '.join(f"{t} {n}" for t, n in oc.most_common()) + '\n')
        if a.decided:
            f.write(f"\nLines changed on purpose (register): {sum(map(len, reg.values()))}; the NGC still has the old line for {len(used_reg)} of them\n")
    print(open(f'{a.out}/history_compare_summary.txt').read())


if __name__ == '__main__':
    main()
