#!/usr/bin/env python3
"""
linker_write_set.py -- turn the clean rows of build_inserts.py (primary_adds.csv) into the input of
gender/apply_grouped_changes.rb (kind protonym), for the bulk write of AntWeb type specimen codes (task A7).
READ ONLY: writes files beside the linker output; nothing is written to AntCat.

  python3 linker_write_set.py PRIMARY_ADDS.csv ANTWEB.tsv.gz OUTDIR TAG
                              [--ledger=LEDGER.tsv] [--hold-ids=ID,ID] [--export-date='17 Dec 2026']
                              [--rows-ids=FILE --summary='edit summary']

--rows-ids: take exactly these protonyms, flagged or not (the rule sets of rule_sets.py, whose own checks replace
the "clean" test); the country, ledger and hold checks below still apply. --summary replaces the edit summary.

A row is written only if it is clean (no review flag) AND passes the checks here. Everything else is held with its
reason, for a rule or a person:
  1 country: every AntWeb pin the row adds must come from a country that AntCat's type-locality text names (primary
    and secondary field together; aliases below: U.S.A. = United States, Solomon Is = Solomon Islands ...). The two
    linker samples (9 and 10 Dec 2026) found 6 pins in 60 protonyms that were not types of the name; a different
    country is the commonest sign. No country on AntWeb, or none in AntCat's text: held.
  2 ledger: a pin the decision ledger records as "not type material" is never added; its row is held.
  3 --hold-ids: protonyms held by hand (waiting for a TaxonWorks fix to reach AntWeb).
  4 nothing to write (new text equals the stored text), or a field the linker left unchanged: skipped.

Outputs in OUTDIR:
  TAG.tsv            group, kind, record_id, label, field, old, new   (one group per protonym: link_<id>)
  TAG.env            PROTONYM_SUMMARY=...   (docker --env-file format)
  TAG_held.csv       protonym_id, protonym, codes, reason
  TAG_order.txt      the canary group and the ten groups after it, as the command line needs them
The runner asserts every `old` against the database, so the linker must have run on an export taken after the last
change to the type fields (the relabel of 17 Dec 2026).
"""
import csv, gzip, os, re, sys, unicodedata
from collections import Counter
csv.field_size_limit(10**9)
OPTS = dict(a[2:].split('=', 1) for a in sys.argv[1:] if a.startswith('--') and '=' in a)
ARGS = [a for a in sys.argv[1:] if not a.startswith('--')]

def fold(s):
    return unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()

# AntWeb country (folded) -> spellings that count as the same place in AntCat's type-locality text (folded).
# Only names for the same territory, or the larger historical unit that contains it. A neighbouring country is never
# an alias: that is what the check is for.
ALIASES = {
    'united states': ['u.s.a', 'usa', 'united states', 'nordamerika', 'north america', 'amerique du nord', 'hawaii'],
    'hawaii': ['hawaii', 'u.s.a', 'usa', 'sandwich is'],
    'solomon islands': ['solomon is'],
    'galapagos islands': ['galapagos'],
    'turkiye': ['turkey', 'turkiye', 'asia minor', 'kleinasien'], 'trkiye': ['turkey', 'turkiye', 'asia minor', 'kleinasien'],
    'democratic republic of the congo': ['democratic republic of congo', 'democratic republic of the congo', 'congo belge',
                                         'belgian congo', 'zaire'],
    'trinidad and tobago': ['trinidad', 'tobago'],
    'saint vincent and the grenadines': ['st vincent', 'st. vincent', 'saint vincent'],
    'saint lucia': ['st lucia', 'st. lucia'], 'saint kitts and nevis': ['st kitts', 'st. kitts', 'nevis'],
    "cote d'ivoire": ['ivory coast', "cote d'ivoire"], "cte d'ivoire": ['ivory coast', "cote d'ivoire"],
    'united states virgin islands': ['virgin is'], 'british virgin islands': ['virgin is'],
    'czechia': ['czech republic', 'czechoslovakia', 'bohemia', 'moravia'],
    'kerguelen islands': ['kerguelen'], 'sao tome and principe': ['sao tome', 'principe'],
    'papua new guinea': ['papua new guinea', 'new guinea', 'german new guinea', 'neuguinea', 'bismarck archipelago', 'new britain'],
    'indonesia': ['indonesia', 'new guinea', 'borneo', 'java', 'sumatra', 'sulawesi', 'celebes', 'moluccas'],
    'malaysia': ['malaysia', 'borneo', 'malacca', 'sarawak', 'sabah'], 'brunei': ['brunei', 'borneo'],
    'myanmar': ['myanmar', 'burma', 'birmanie'], 'sri lanka': ['sri lanka', 'ceylon'], 'taiwan': ['taiwan', 'formosa'],
    'eswatini': ['eswatini', 'swaziland'], 'north macedonia': ['macedonia'], 'timor-leste': ['timor'],
    'russia': ['russia', 'u.s.s.r', 'ussr'], 'south korea': ['korea'], 'north korea': ['korea'],
    'tanzania': ['tanzania', 'tanganyika', 'zanzibar', 'deutsch-ostafrika', 'german east africa'],
    'republic of the congo': ['congo'], 'congo': ['congo'],
    'bosnia and herzegovina': ['bosnia', 'herzegovina'], 'antigua and barbuda': ['antigua', 'barbuda'],
    'micronesia': ['micronesia', 'caroline is'], 'cabo verde': ['cape verde'], 'cape verde': ['cape verde'],
    'french polynesia': ['french polynesia', 'tahiti', 'society is', 'marquesas'], 'vanuatu': ['vanuatu', 'new hebrides'],
    'reunion': ['reunion'], 'the bahamas': ['bahamas'], 'bahamas': ['bahamas'], 'the gambia': ['gambia'], 'gambia': ['gambia'],
}
# Names that sit inside another country's name: matched only when they stand alone.
SPECIAL = {'new guinea': r'(?<!papua )new guinea', 'guinea': r'(?<!new )(?<!equatorial )(?<![a-z])guinea(?!-bissau)(?![a-z])',
           'congo': r'(?<!republic of )(?<!republic of the )(?<![a-z])congo(?! belge)(?![a-z])',
           'u.s.a': r'u\.s\.a', 'virgin is': r'virgin is', 'solomon is': r'solomon is', 'caroline is': r'caroline is',
           'society is': r'society is'}
LOC = re.compile(r'localit(?:y|ies): (.*?)(?=(?:Primary|Secondary) type |Type[- ]\w+:|Paratype-\w+:|$)', re.S)

def locality_text(*fields):
    return fold(' '.join(m.group(1) for f in fields for m in LOC.finditer(f or '')))

def country_ok(country, loctext):
    """(True, '') or (False, reason)."""
    c = fold(country).strip()
    if not c: return False, 'AntWeb gives no country'
    if not loctext.strip(): return False, 'AntCat gives no type locality'
    for a in ALIASES.get(c, [c]):
        if re.search(SPECIAL.get(a, r'(?<![a-z])' + re.escape(a) + r'(?![a-z])'), loctext): return True, ''
    return False, f'country: AntWeb {country}; not in AntCat\'s type locality'

def codes_of(row):
    return [c.strip().upper() for c in re.split(r'[,;\s]+', row['specimen_codes']) if c.strip()]

def selftest():
    t = locality_text('Primary type material: holotype worker. Primary type locality: U.S.A.: Texas, Austin. Primary type depository: MCZC.')
    assert country_ok('United States', t)[0] and not country_ok('Mexico', t)[0]
    t = locality_text('Type-locality: Solomon Is: Malaita. Type-depository: MCZC.', 'Paratype-locality: Papua New Guinea: Lae. Paratype-depository: ANIC.')
    assert country_ok('Solomon Islands', t)[0] and country_ok('Papua New Guinea', t)[0] and not country_ok('Indonesia', t)[0]
    assert not country_ok('', t)[0] and not country_ok('Botswana', locality_text('Primary type locality: South Africa: Cape.'))[0]
    assert country_ok('Türkiye', locality_text('Primary type locality: Turkey: Ankara (no collector).'))[0]
    assert not country_ok('Brazil', '')[0]
    png = locality_text('Primary type locality: Papua New Guinea: Madang.')
    assert country_ok('Papua New Guinea', png)[0] and not country_ok('Indonesia', png)[0] and not country_ok('Guinea', png)[0]
    assert country_ok('Indonesia', locality_text('Primary type locality: New Guinea: Hollandia.'))[0]
    drc = locality_text('Primary type locality: Democratic Republic of Congo (“Congo belge”): Katanga.')
    assert country_ok('Democratic Republic of the Congo', drc)[0] and not country_ok('Republic of the Congo', drc)[0]
    assert not country_ok('Niger', locality_text('Primary type locality: Nigeria: Ibadan.'))[0]
    print('linker_write_set selftest: OK')

if __name__ == '__main__':
    if ARGS == ['selftest']: selftest(); sys.exit(0)
    adds, awf, out, tag = ARGS[:4]
    assert re.fullmatch(r'[A-Za-z0-9_]+', tag), 'TAG: letters, digits and _ only'
    hold_ids = {x for x in OPTS.get('hold-ids', '').split(',') if x}
    not_type = set()
    if 'ledger' in OPTS:
        for r in csv.DictReader(open(OPTS['ledger'], encoding='utf-8'), delimiter='\t'):
            if r['specimen_code'] and (r['decision'].startswith('not type material') or 'none: not type material' in r['decision']):
                not_type.add(r['specimen_code'].upper())
    rows = list(csv.DictReader(open(adds, encoding='utf-8')))
    clean = [r for r in rows if r['clean'] == 'yes']
    if 'rows-ids' in OPTS:
        take = {l.strip() for l in open(OPTS['rows-ids']) if l.strip()}
        clean = [r for r in rows if r['protonym_id'] in take]
        assert len(clean) == len(take), f'{len(take) - len(clean)} ids of --rows-ids are not in the linker output'
    want = {c for r in clean for c in codes_of(r)}
    aw = {}
    with gzip.open(awf, 'rt', encoding='utf-8', errors='replace', newline='') as f:
        rd = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE); H = {h: i for i, h in enumerate(next(rd))}
        for row in rd:
            c = row[H['code']].upper()
            if c in want: aw[c] = row[H['country']] if len(row) > H['country'] else ''
    FIELDS = (('primary_type_information_taxt', 'primary_now', 'primary_new'),
              ('secondary_type_information_taxt', 'secondary_now', 'secondary_new'))
    write, held, stats = [], [], Counter()
    for r in clean:
        pid, codes = r['protonym_id'], codes_of(r)
        reasons = []
        if pid in hold_ids: reasons.append('held by hand (--hold-ids)')
        bad = [c for c in codes if c in not_type]
        if bad: reasons.append('ledger: not type material: ' + ', '.join(bad))
        loc = locality_text(r['primary_now'], r['secondary_now'])
        for c in codes:
            if c not in aw: reasons.append(f'{c} is not in the AntWeb dump'); continue
            ok, why = country_ok(aw[c], loc)
            if not ok: reasons.append(f'{c}: {why}')
        changes = [(field, r[now], r[new]) for field, now, new in FIELDS if r[new] and r[new] != r[now]]
        if not changes: stats['nothing to write'] += 1; continue
        if any('\t' in v or '\n' in v or '\r' in v for _, o, n in changes for v in (o, n)): reasons.append('a tab or line break in the text')
        if reasons:
            held.append(dict(protonym_id=pid, protonym=r['protonym'], codes=' '.join(codes), reason='; '.join(reasons)))
            stats['held: ' + re.sub(r'^[A-Z0-9-]+: ', '', reasons[0]).split(':')[0]] += 1; continue
        for field, old, new in changes:
            write.append(dict(group=f'link_{pid}', kind='protonym', record_id=pid, label=r['protonym'], field=field, old=old, new=new))
        stats['to write'] += 1
    os.makedirs(out, exist_ok=True)
    with open(f'{out}/{tag}.tsv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['group', 'kind', 'record_id', 'label', 'field', 'old', 'new'], delimiter='\t',
                           quoting=csv.QUOTE_NONE, quotechar=None, escapechar=None, lineterminator='\n')
        w.writeheader(); w.writerows(write)
    with open(f'{out}/{tag}_held.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['protonym_id', 'protonym', 'codes', 'reason']); w.writeheader(); w.writerows(held)
    date = OPTS.get('export-date', '')
    summary = OPTS.get('summary') or ('[automated] AntWeb type specimen codes added to the type fields'
                                      + (f' (AntWeb specimen data of {date})' if date else ''))
    assert '\n' not in summary
    open(f'{out}/{tag}.env', 'w').write('PROTONYM_SUMMARY=' + summary + '\n')
    groups = list(dict.fromkeys(x['group'] for x in write))
    open(f'{out}/{tag}_order.txt', 'w').write('canary ' + (groups[0] if groups else '') + '\nten ' + ','.join(groups[1:11]) + '\n')
    print(f'clean rows {len(clean)}; groups to write {len(groups)}; fields {len(write)}; held {len(held)}')
    for k, v in stats.most_common(): print(f'  {v:6d}  {k}')
