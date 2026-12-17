#!/usr/bin/env python3
"""
rule_sets.py -- specimen-identity evidence for the rule sets of 17 Dec 2026 (Brian's conditions of 09:37 PT).
READ ONLY. Decides, protonym by protonym, whether the one AntWeb type pin the linker would add is identified well
enough to be written by rule, and records why.

  python3 rule_sets.py PRIMARY_ADDS.csv ANTWEB.tsv[.gz] TYPE_LINK_QUEUE.csv TYPEINFO.jsonl OUTDIR

The three sets (one pin to add, no other review flag):
  R1_holotype   AntCat: holotype.       AntWeb: one pin labelled syntype, in AntCat's depository.
  R1_uncertain  AntCat: holotype (?).   Same pattern. Only the code is added; "holotype (?)" and AntWeb's label stay.
  R2_syntype    AntCat: 2+ syntypes counted. AntWeb: one pin labelled holotype.
Source for the comparison: AntCat's primary type line (Bolton's transcription of the original description).
PASS needs ALL of: the pin's country is in AntCat's type locality; its caste is the caste AntCat gives; it is the only
primary-kind AntWeb type pin of the name; AntCat has no specimen code yet; AND a positive match on locality or on
collector. HOLD: a contradiction in locality, collector or year (both sides give it and they differ), or no positive
match. R2 also holds on any lectotype evidence: "lectotype" in AntCat's type text or notes, or an AntWeb pin of the
name labelled lectotype or paralectotype. (Bolton's catalogue is checked separately: see the plan.)

Outputs: OUTDIR/rule_evidence.tsv (one row per protonym, every check and the verdict) and
OUTDIR/<set>_pass_ids.txt, OUTDIR/<set>_hold_ids.txt.
"""
import csv, gzip, json, os, re, sys, unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from linker_write_set import country_ok, locality_text, fold, ALIASES
csv.field_size_limit(10**9)

STOP = set('''near north south east west northern southern eastern western central upper lower river mount mountain
mountains island islands province prov district state dept department region valley forest lake coast road with from
same data further between miles type locality collector name number stated material original description without
about above along among their there which where also probably possibly given vicinity environs station city town
village farm estate camp bank banks side slope foot hill hills range plateau plain plains desert coastal inland
sans pres environ entre nord cote monte rio sierra cerro isla ile iles insel berg wald fluss see bei und the and'''.split())
STOP |= {'jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'sept', 'oct', 'nov', 'dec'}
COUNTRY_WORDS = {w for k, v in ALIASES.items() for s in [k] + v for w in re.findall(r'[a-z]{4,}', s)}

def toks(s):
    return [w for w in re.findall(r'[a-z]{4,}', fold(s)) if w not in STOP]

def same(a, b):
    return a == b or (len(a) >= 5 and len(b) >= 5 and a[:5] == b[:5]) or SequenceMatcher(None, a, b).ratio() >= 0.84

def antcat_line(primary):
    """material, country, locality detail tokens, collector surnames, years, depository text, has specimen code."""
    mat = (re.search(r'Primary type material: ([^.]*)', primary) or [None, ''])[1]
    m = re.search(r'Primary type localit(?:y|ies): (.*?)(?=Primary type (?:depositor|specimen)|$)', primary, re.S)
    loc = m.group(1) if m else ''
    collectors = [c for c in re.findall(r'\(<i>(.*?)</i>[^)]*\)', loc)]
    surnames = []
    for c in collectors:
        for part in re.split(r'&|,|;| and | et ', c):
            w = re.findall(r"[A-Za-zÀ-ÿ'’-]{3,}", part)
            if w: surnames.append(fold(w[-1]))
    plain = re.sub(r'\(<i>.*?</i>[^)]*\)', ' ', loc)
    plain = re.sub(r'\{[^}]*\}', ' ', plain); plain = re.sub(r'<[^>]+>', ' ', plain)
    no_detail = 'no further data' in plain
    country, _, detail = plain.partition(':')
    detail_toks = [] if no_detail else [t for t in toks(detail) if t not in COUNTRY_WORDS and t not in toks(country)]
    years = set(re.findall(r'(?<!\d)(1[789]\d\d|20[0-2]\d)(?!\d)', plain))
    dep = (re.search(r'Primary type depositor(?:y|ies): ([^.]*)', primary) or [None, ''])[1]
    return dict(material=mat, country=country.strip(), detail=detail_toks, surnames=[s for s in surnames if s not in ('collector', 'name')],
                years=years, depository=dep, has_code='Primary type specimen' in primary, loc=loc.strip())

def compare(a, pin):
    """states for locality, collector, year: match | differs | AntCat silent | AntWeb silent."""
    wl = toks(' '.join((pin['adm1'], pin['adm2'], pin['localityname'])))
    if not a['detail']: loc = 'AntCat silent'
    elif not wl: loc = 'AntWeb silent'
    else:
        hit = sorted({x for x in a['detail'] for y in wl if same(x, y)})
        loc = 'match: ' + ' '.join(hit[:4]) if hit else 'differs'
    wc = re.findall(r'[a-z]{3,}', fold(pin['collectedby']))
    if not a['surnames']: col = 'AntCat silent'
    elif not wc: col = 'AntWeb silent'
    else:
        hit = sorted({x for x in a['surnames'] for y in wc if same(x, y)})
        col = 'match: ' + ' '.join(hit[:3]) if hit else 'differs'
    wy = pin['datecollectedstart'][:4]
    if not a['years']: yr = 'AntCat silent'
    elif not re.fullmatch(r'\d{4}', wy) or wy == '0000': yr = 'AntWeb silent'
    else: yr = 'match: ' + wy if wy in a['years'] else 'differs'
    return loc, col, yr

def caste_state(material, life):
    m = re.search(r'(?:holotype|syntype)s?(?: \(\?\))? ([a-z ]+?)(?:$| \(|,)', material)
    ac = (m.group(1) if m else '').strip(); wl = fold(life)
    if not ac or not wl: return 'not comparable'
    word = ac.split()[-1]
    stem = {'workers': 'work', 'worker': 'work', 'queens': 'quee', 'queen': 'quee', 'males': 'male', 'male': 'male'}.get(word, word[:4])
    if stem == 'male' and re.search(r'(?<!fe)male', wl): return 'agrees'
    if stem != 'male' and stem in wl: return 'agrees'
    if stem == 'quee' and ('gyne' in wl or 'female' in wl): return 'agrees'
    return 'differs'

def kinds(flags):
    return {re.sub(r'[:(].*', '', x).strip() for x in flags.split('; ') if x.strip()}

def selftest():
    a = antcat_line('Primary type material: holotype queen. Primary type locality: Israel (“Palestine”): Jerusalem, “with {tax 449297} '
                    'and in its nest” (<i>E. Schmitz</i>). Primary type depository: MHNG.')
    pin = dict(adm1='Jerusalem', adm2='', localityname='Jerusalem', collectedby='Schmitz', datecollectedstart='')
    loc, col, yr = compare(a, pin)
    assert loc.startswith('match') and col.startswith('match') and yr == 'AntCat silent', (loc, col, yr)
    assert caste_state(a['material'], '1 dealate queen') == 'agrees' and caste_state(a['material'], '1 worker') == 'differs'
    assert caste_state('holotype male', '1 female') == 'differs' and caste_state('holotype male', '1 male') == 'agrees'
    b = antcat_line('Primary type material: holotype worker. Primary type locality: Bolivia: (no further data) (from Staudinger & Bang-Haas). '
                    'Primary type depository: MSNG.')
    assert compare(b, dict(adm1='Cochabamba', adm2='', localityname='', collectedby='', datecollectedstart=''))[0] == 'AntCat silent'
    c = antcat_line('Primary type material: holotype worker. Primary type locality: Cuba: Pinar del Rio, Vinales, 6.i.1930 (<i>A. Bierig</i>). '
                    'Primary type depository: NHMB.')
    assert compare(c, dict(adm1='Pinar del Río', adm2='', localityname='Viñales', collectedby='Bierig', datecollectedstart='1931-01-06'))[2] == 'differs'
    assert compare(c, dict(adm1='Habana', adm2='', localityname='Marianao', collectedby='Bierig', datecollectedstart=''))[0] == 'differs'
    print('rule_sets selftest: OK')

if __name__ == '__main__':
    if sys.argv[1:] == ['selftest']: selftest(); sys.exit(0)
    adds, awf, queue, typeinfo, out = sys.argv[1:6]
    rows = [r for r in csv.DictReader(open(adds, encoding='utf-8')) if r['clean'] != 'yes']
    notes = {}
    for l in open(typeinfo, encoding='utf-8'):
        d = json.loads(l); notes[str(d['protonym_id'])] = ' '.join(str(d.get(k) or '') for k in ('primary_type_taxt', 'secondary_type_taxt', 'type_notes_taxt'))
    others = defaultdict(list)   # protonym id -> every AntWeb type pin routed to it (code, kind, tier)
    for q in csv.DictReader(open(queue, encoding='utf-8')):
        for pid in re.split(r'[;, ]+', q['antcat_protonym_ids']):
            if pid: others[pid].append((q['code'].upper(), q['kind'].lower(), q['tier']))
    cand = []
    for r in rows:
        k = kinds(r['review_flags']); codes = [c.strip().upper() for c in re.split(r'[,;\s]+', r['specimen_codes']) if c.strip()]
        mat = antcat_line(r['primary_now'])['material']
        if len(codes) != 1: continue
        if k == {'AntWeb syntype vs AntCat material holotype'}:
            cand.append(('R1_uncertain' if '(?)' in mat else 'R1_holotype', r, codes[0]))
        elif k == {'AntWeb holotype vs AntCat material syntype'} and sum(int(x) for x in re.findall(r'\b(\d+) syntype', mat)) >= 2:
            cand.append(('R2_syntype', r, codes[0]))
    want = {c for _, _, c in cand}; aw = {}
    opener = gzip.open if awf.endswith('.gz') else open
    with opener(awf, 'rt', encoding='utf-8', errors='replace', newline='') as f:
        rd = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE); H = {h: i for i, h in enumerate(next(rd))}
        G = lambda row, k: row[H[k]] if len(row) > H[k] else ''
        for row in rd:
            c = G(row, 'code').upper()
            if c in want: aw[c] = {k: G(row, k) for k in ('type_status', 'ownedby', 'country', 'adm1', 'adm2', 'localityname', 'collectedby',
                                                           'datecollectedstart', 'life_stage', 'caste', 'collectioncode', 'image_count')}
    os.makedirs(out, exist_ok=True)
    COLS = ['set', 'verdict', 'reason', 'protonym_id', 'protonym', 'code', 'antcat_material', 'antcat_depository', 'antcat_locality',
            'antweb_type_status', 'antweb_museum', 'antweb_locality', 'antweb_collector', 'antweb_date', 'antweb_caste', 'country', 'caste',
            'locality', 'collector', 'year', 'other_antweb_type_pins', 'lectotype_evidence', 'label_imaged']
    ev, stats = [], Counter()
    for name, r, code in cand:
        a = antcat_line(r['primary_now']); pin = aw[code]; pid = r['protonym_id']
        cok, cwhy = country_ok(pin['country'], locality_text(r['primary_now']))
        cst = caste_state(a['material'], pin['life_stage'] or pin['caste'])
        loc, col, yr = compare(a, pin)
        oth = [o for o in others.get(pid, []) if o[0] != code]
        prim_others = [o for o in oth if o[1] in ('holotype', 'lectotype', 'neotype', 'syntype', 'type', 'cotype')]
        lect = []
        if re.search(r'lectotype', notes.get(pid, ''), re.I): lect.append('AntCat type text or notes mention a lectotype')
        lect += [f'AntWeb {o[0]} is labelled {o[1]}' for o in oth if 'lectotype' in o[1]]
        why = []
        if not cok: why.append(cwhy)
        if cst != 'agrees': why.append(f'caste {cst}')
        if a['has_code']: why.append('AntCat already has a primary specimen code')
        if prim_others: why.append('another primary-kind AntWeb type pin of this name: ' + ', '.join(o[0] for o in prim_others[:4]))
        for label, st in (('locality', loc), ('collector', col), ('year', yr)):
            if st == 'differs': why.append(f'{label} differs')
        if not (loc.startswith('match') or col.startswith('match')): why.append('no positive match on locality or collector')
        if name == 'R2_syntype' and lect: why.append('lectotype evidence: ' + '; '.join(lect))
        if name != 'R2_syntype' and any('lectotype' in o[1] for o in oth): why.append('an AntWeb pin of this name is labelled lectotype or paralectotype')
        verdict = 'HOLD' if why else 'PASS'; stats[(name, verdict)] += 1
        for w in why: stats[(name, 'hold: ' + re.sub(r':.*', '', w))] += 1
        ev.append(dict(set=name, verdict=verdict, reason='; '.join(why), protonym_id=pid, protonym=r['protonym'], code=code,
                       antcat_material=a['material'], antcat_depository=a['depository'], antcat_locality=re.sub(r'<[^>]+>', '', a['loc']),
                       antweb_type_status=pin['type_status'], antweb_museum=pin['ownedby'],
                       antweb_locality=', '.join(x for x in (pin['country'], pin['adm1'], pin['adm2'], pin['localityname']) if x),
                       antweb_collector=pin['collectedby'], antweb_date=pin['datecollectedstart'], antweb_caste=pin['life_stage'] or pin['caste'],
                       country='agrees' if cok else cwhy, caste=cst, locality=loc, collector=col, year=yr,
                       other_antweb_type_pins='; '.join(f'{o[0]} {o[1]} ({o[2]})' for o in oth), lectotype_evidence='; '.join(lect),
                       label_imaged='yes' if pin['image_count'] not in ('', '0') else 'no'))
    with open(f'{out}/rule_evidence.tsv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=COLS, delimiter='\t'); w.writeheader(); w.writerows(ev)
    for name in ('R1_holotype', 'R1_uncertain', 'R2_syntype'):
        for v in ('PASS', 'HOLD'):
            open(f'{out}/{name}_{v.lower()}_ids.txt', 'w').write(''.join(e['protonym_id'] + '\n' for e in ev if e['set'] == name and e['verdict'] == v))
        n = sum(1 for e in ev if e['set'] == name)
        print(f'{name}: candidates {n}; PASS {stats[(name, "PASS")]}; HOLD {stats[(name, "HOLD")]}')
        for (s, k), v in sorted(stats.items(), key=lambda x: -x[1]):
            if s == name and k.startswith('hold: '): print(f'    {v:5d}  {k[6:]}')
