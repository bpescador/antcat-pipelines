#!/usr/bin/env python3
"""
selftest.py -- checks that reconcile_types.py and build_inserts.py still make the decisions
settled with Brian in June 2026, on a small made-up fixture (no real data, nothing written
outside a temporary folder).

  python3 antweb_types/selftest.py        # prints SELFTEST PASS or the failed checks

Each case below is one decision from the June chat (7b114e80, 8 Jun 2026):
  - spaced AntCat code "AMNH Bu-014" is the same specimen as AntWeb amnh-bu014 (already linked)
  - holotype/paratype swapped between the two sides is a rank disagreement (Pheidole mivory)
  - subgenus, connecting words (r., var.) and gender endings are not AntWeb fixes (israele/israelis)
  - a one-letter epithet difference is a "spelling" fix to check against the publication (sylvaini)
  - AntWeb naming a later combination is a "current_combination" fix (Syscia tolteca)
  - a code held under a different protonym is a misplacement (alapa holotype under dolabra)
  - a bare "holotype" routes by the determination; AntWeb paratypes give a secondary block
  - no AntWeb locality is ever written; material conflicts are flagged, not withheld
Added 2026-11-03 (build_inserts.py --flags / --institutions, Bradley's conventions of 2026-10-30):
  - replacement names and nomina nuda are held back, with a reason, not offered for entry
  - AntWeb depositories that are not AntCat codes are flagged; an [Also] alias names the AntCat code
  - primary and secondary text come in separate columns, one per AntCat field
Added 2026-11-08:
  - an NGC-style "Type-depository:" counts as a depository (no second depository line)
  - a code AntCat already has, written another way ("USNM# 609605"), is not added again
Added 2026-12-07 (also: a major worker where AntCat's material names only minors is flagged)
Added 2026-12-07 (the seven drafting faults of Bradley's first linker sample, week 3):
  1. "specimens" / "depositories" when a line holds more than one
  2. a lectotype record: AntWeb's lectotype is "CODE (lectotype)" in the primary field; its syntypes
     go in the secondary field; a syntype in the lectotype's own depository is flagged
  3. a specimen in another depository adds that depository, as the AntCat code (crosswalk);
     for a holotype another depository is a conflict
  4. a caste AntCat's material does not have is not added (linker_excluded_codes.csv)
  5. a full block is never clean
  6. a newer registration replaces the code AntCat has ("BMNH In.24369" -> BMNHP24369), flagged
  7. a replacement name's specimen goes on the protonym it replaces
Added 2026-12-09 (Bradley's linker sample 2):
  - depositories are listed in alphabetical order when one is added
  - "X (perhaps also Y)" with an AntWeb type specimen in Y reads "X, Y" (sorted); an unconfirmed remark stays
"""
import csv, json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

PROTONYMS = [
    dict(protonym_id=1, name='Myanmyrma gracilis', author='Engel, M.S.; Grimaldi, D.A.', year=2005,
         primary_type_taxt='Primary type material: holotype worker. Primary type depository: AMNH. Primary type specimen: AMNH Bu-014.'),
    dict(protonym_id=2, name='Pheidole mivory', author='Salata, S.; Fisher, B.L.', year=2020,
         primary_type_taxt='Primary type material: holotype major worker. Primary type depository: CASC. Primary type specimen: CASENT0825256.',
         secondary_type_taxt='Secondary type depository: CASC. Secondary type specimens: CASENT0825255, CASENT0923288.'),
    dict(protonym_id=3, name='Tapinoma erraticum r. israelis', author='Forel, A.', year=1904,
         primary_type_taxt='Primary type depository: MHNG. Primary type specimen: ANTWEB1008471.'),
    dict(protonym_id=4, name='Strumigenys silvaini', author='Fisher, B.L.', year=2000,
         primary_type_taxt='Primary type depository: CASC. Primary type specimen: CASENT0005639.'),
    dict(protonym_id=5, name='Strumigenys alapa', author='Fisher, B.L.', year=2000, primary_type_taxt=''),
    dict(protonym_id=6, name='Strumigenys dolabra', author='Fisher, B.L.', year=2000,
         primary_type_taxt='Primary type depository: CASC. Primary type specimen: CASENT0005482, CASENT0005483.'),
    dict(protonym_id=7, name='Cerapachys (Parasyscia) toltecus', author='Forel, A.', year=1900,
         primary_type_taxt='Primary type depository: MHNG. Primary type specimen: CASENT0900007.'),
    dict(protonym_id=8, name='Haidomyrmex scimitarus', author='Barden, P.; Grimaldi, D.A.', year=2012,
         primary_type_taxt=''),
    dict(protonym_id=9, name='Pheidole pennsylvanica', author='Wheeler, W.M.', year=1928,
         primary_type_taxt='Primary type material: holotype major worker. Primary type locality: U.S.A. Primary type depository: MCZC.'),
    dict(protonym_id=10, name='Pyramica moloch', author='Bolton, B.', year=2000,
         primary_type_taxt='Primary type material: lectotype worker. Primary type depository: BMNH. Primary type specimen: CASENT0900001.'),
    dict(protonym_id=11, name='Kartidris nyos', author='Xu, Z.; Zhang, J.', year=2002,
         primary_type_taxt='Primary type material: holotype worker. Primary type locality: China.'),
    dict(protonym_id=12, name='Camponotus novum', author='Smith, A.', year=1950, primary_type_taxt=''),
    dict(protonym_id=13, name='Pheidole nuda', author='Smith, A.', year=1951, primary_type_taxt=''),
    dict(protonym_id=14, name='Pheidole costaricensis', author='Longino, J.T.', year=2009,
         primary_type_taxt='Primary type material: holotype major worker. Primary type depository: INBio.'),
    dict(protonym_id=15, name='Lasius stutt', author='Smith, A.', year=1952,
         primary_type_taxt='Primary type material: holotype worker. Primary type depository: SMNK.'),
    dict(protonym_id=16, name='Acanthomyrmex careo', author='Moffett, M.W.', year=1986,
         primary_type_taxt='Type-material: holotype minor worker. Type-locality: Malaysia. Type-depository: BMNH.'),
    dict(protonym_id=17, name='Pseudomyrmex saxulum', author='LaPolla, J.S.', year=2015,
         primary_type_taxt='Primary type depository: USNM. Primary type specimen: USNM# 609605.'),
    # 2026-12-07, the seven faults
    dict(protonym_id=20, name='Monomorium plurale', author='Arnold, G.', year=1944,
         primary_type_taxt='Primary type material: syntype workers (number not stated). Primary type locality: South Africa. Primary type depository: MHNG. Primary type specimen: CASENT0900100.'),
    dict(protonym_id=21, name='Pheidole cornuta', author='Forel, A.', year=1899,
         primary_type_taxt='Primary type material: lectotype major worker (by designation of {ref 1}: 738). Primary type locality: lectotype Panama. Primary type depository: MHNG.',
         secondary_type_taxt='Secondary type material: 1 paralectotype minor worker. Secondary type locality: same as for lectotype. Secondary type depository: MHNG.'),
    dict(protonym_id=22, name='Leptogenys insulana', author='Forel, A.', year=1907,
         primary_type_taxt='Primary type material: lectotype worker (by designation of {ref 2}: 129). Primary type locality: lectotype Comoros. Primary type depository: MNHU.'),
    dict(protonym_id=23, name='Leptogenys dubitata', author='Forel, A.', year=1908,
         primary_type_taxt='Primary type material: lectotype worker (by designation of {ref 2}: 130). Primary type locality: lectotype Comoros. Primary type depository: MNHU.'),
    dict(protonym_id=24, name='Camponotus marginalis', author='Emery, C.', year=1895,
         primary_type_taxt='Primary type material: syntype major and minor workers, syntype queens (numbers not stated). Primary type locality: South Africa. Primary type depository: MSNG. Primary type specimens: CASENT0900120, CASENT0900121.'),
    dict(protonym_id=25, name='Mystrium unicum', author='Bihn, J.H.', year=2007,
         primary_type_taxt='Primary type material: holotype worker. Primary type locality: Indonesia. Primary type depository: MZBJ.'),
    dict(protonym_id=26, name='Aenictus masculus', author='Forel, A.', year=1913,
         primary_type_taxt='Primary type material: syntype males (number not stated). Primary type locality: Indonesia. Primary type depository: MHNG.'),
    dict(protonym_id=27, name='Taphopone lapidea', author='Dlussky, G.M.', year=2012, fossil=True,
         primary_type_taxt='Primary type specimen: BMNH In.24369.'),
    dict(protonym_id=30, name='Crematogaster insularis', author='Andre, E.', year=1887,
         primary_type_taxt='Primary type material: lectotype worker (by designation of {ref 3}: 15). Primary type locality: lectotype Madagascar. Primary type depository: MNHU. Primary type specimen: CASENT0900130 (lectotype).',
         secondary_type_taxt='Secondary type material: 1 paralectotype queen, 1 paralectotype male. Secondary type locality: same as for lectotype. Secondary type depository: MNHU.'),
    dict(protonym_id=28, name='Formica rufa var. substituta', author='Emery, C.', year=1925, primary_type_taxt=''),
    dict(protonym_id=29, name='Formica rufa var. prior', author='Ruzsky, M.', year=1905,
         primary_type_taxt='Primary type material: syntype workers (number not stated). Primary type locality: Russia. Primary type depository: MHNG.'),
    # 2026-12-09, Bradley's linker sample 2: depositories in alphabetical order; "(perhaps also X)" resolved by a specimen in X
    dict(protonym_id=31, name='Crematogaster biroi var. quadriruga', author='Forel, A.', year=1911,
         primary_type_taxt='Primary type material: lectotype worker (by designation of {ref 4}: 594). Primary type locality: lectotype Thailand. Primary type depository: MHNG.',
         secondary_type_taxt='Secondary type material: paralectotype workers (number not stated). Secondary type locality: same as for lectotype. Secondary type depository: MHNG (perhaps also BMNH).'),
    dict(protonym_id=32, name='Crematogaster scutellaris var. alii', author='Forel, A.', year=1907,
         primary_type_taxt='Primary type material: syntype workers (number not stated). Primary type locality: Tunisia. Primary type depository: MHNG (perhaps also NHMB).'),
    dict(protonym_id=34, name='Leptogenys dentilobis', author='Forel, A.', year=1900,
         primary_type_taxt='Primary type material: syntype workers (number not stated). Primary type locality: India. Primary type depositories: MHNG, NHMB (perhaps also BMNH or OXUM). Primary type specimen: CASENT0900340.'),
    dict(protonym_id=33, name='Polyrhachis flavoflagellata', author='Karavaiev, V.', year=1927,
         primary_type_taxt='Primary type material: syntype workers (number not stated). Primary type locality: Indonesia. Primary type depositories: QMBA, SIZK. Primary type specimen: CASENT0900330.'),
]
FLAGS = [dict(protonym_id=12, name_type='SpeciesName', nomen_nudum=False, replacement_name=True,
              replacement_name_taxt=False, taxon_statuses=['valid']),
         dict(protonym_id=13, name_type='SpeciesName', nomen_nudum=True, replacement_name=False,
              replacement_name_taxt=False, taxon_statuses=['unavailable']),
         dict(protonym_id=28, name_type='SubspeciesName', nomen_nudum=False, replacement_name=True,
              replacement_name_taxt=True, taxon_statuses=['valid'], replaces_protonym_ids=[29])]
CROSSWALK = [('BMNH', 'NHMUK', 'same'), ('MNHU', 'ZMHB', 'same')]
INSTITUTIONS = [dict(abbreviation=a, name=n) for a, n in [
    ('AMNH', 'American Museum of Natural History'), ('MCZC', 'Museum of Comparative Zoology'),
    ('BMNH', 'Natural History Museum, London'), ('IZAS', 'Institute of Zoology, Beijing'),
    ('INBio', '[Also INBC] Instituto Nacional de Biodiversidad, Costa Rica'),
    ('SMNK', 'Staatliches Museum fuer Naturkunde, Karlsruhe'), ('MHNG', 'Geneve'), ('MSNG', 'Genova'),
    ('MNHU', 'Berlin'), ('SAMC', 'Cape Town'), ('MZBJ', 'Bogor'), ('CASC', 'San Francisco'), ('USNM', 'Washington'),
    ('NHMW', 'Wien'), ('NHMB', 'Basel'), ('QMBA', 'Brisbane'), ('SIZK', 'Kiev')]]
AW_COLS = ['code', 'type_status', 'genus', 'species', 'subspecies', 'ownedby', 'country',
           'localityname', 'caste', 'life_stage']
AW_ROWS = [
    ['amnh-bu014', 'holotype of Myanmyrma gracilis Engel & Grimaldi, 2005', 'Myanmyrma', 'gracilis', '', 'AMNH', 'Myanmar', 'Kachin', 'worker', ''],
    ['casent0825255', 'holotype of Pheidole mivory Salata & Fisher, 2020', 'Pheidole', 'mivory', '', 'CASC', 'Madagascar', 'X', 'worker', ''],
    ['casent0825256', 'paratypes of Pheidole mivory Salata & Fisher, 2020', 'Pheidole', 'mivory', '', 'CASC', 'Madagascar', 'X', 'worker', ''],
    ['antweb1008471', 'syntype of Tapinoma erraticum israele Forel, 1904', 'Tapinoma', 'israelis', '', 'MHNG', 'Israel', 'X', 'worker', ''],
    ['casent0005639', 'holotype of Strumigenys sylvaini Fisher, 2000', 'Strumigenys', 'sylvaini', '', 'CASC', 'Madagascar', 'X', 'worker', ''],
    ['casent0005482', 'holotype of Strumigenys dolabra Fisher, 2000', 'Strumigenys', 'dolabra', '', 'CASC', 'Madagascar', 'X', 'worker', ''],
    ['casent0005483', 'holotype of Strumigenys alapa Fisher, 2000', 'Strumigenys', 'alapa', '', 'CASC', 'Madagascar', 'X', 'worker', ''],
    ['casent0900007', 'syntype of Syscia tolteca Forel, 1900', 'Syscia', 'tolteca', '', 'MHNG', 'Mexico', 'X', 'worker', ''],
    ['amnh-bufb80', 'holotype', 'Haidomyrmex', 'scimitarus', '', 'AMNH', 'Myanmar', 'Kachin amber', 'queen', ''],
    ['amnh-bufb81', 'paratype of Haidomyrmex scimitarus Barden & Grimaldi, 2012', 'Haidomyrmex', 'scimitarus', '', 'AMNH', 'Myanmar', 'Kachin amber', 'queen', ''],
    ['casent0911221', 'syntype of Pheidole pennsylvanica Wheeler, 1928', 'Pheidole', 'pennsylvanica', '', 'MCZC', 'USA', 'Massachusetts', 'major worker', ''],
    ['casent0900193', 'lectotype of Pyramica moloch Bolton, 2000', 'Pyramica', 'moloch', '', 'BMNH', 'Malaysia', 'X', 'worker', ''],
    ['casent0900011', 'holotype of Kartidris nyos Xu & Zhang, 2002', 'Kartidris', 'nyos', '', 'IZAS', 'China', 'Yunnan, somewhere', 'worker', ''],
    ['casent0999999', 'holotype of Nonexistus fakeus Smith, 1999', 'Nonexistus', 'fakeus', '', 'CASC', 'Peru', 'X', 'worker', ''],
    ['casent0900012', 'holotype of Camponotus novum Smith, 1950', 'Camponotus', 'novum', '', 'AMNH', 'USA', 'X', 'worker', ''],
    ['casent0900013', 'syntype of Pheidole nuda Smith, 1951', 'Pheidole', 'nuda', '', 'AMNH', 'USA', 'X', 'worker', ''],
    ['inb0003000002', 'paratype of Pheidole costaricensis Longino, 2009', 'Pheidole', 'costaricensis', '', 'INBC', 'Costa Rica', 'X', 'major worker', ''],
    ['inb0003000001', 'holotype of Pheidole costaricensis Longino, 2009', 'Pheidole', 'costaricensis', '', 'INBC', 'Costa Rica', 'X', 'major worker', ''],
    ['casent0900015', 'holotype of Lasius stutt Smith, 1952', 'Lasius', 'stutt', '', 'SMNS Stuttgart', 'Germany', 'X', 'worker', ''],
    ['casent0900016', 'holotype of Acanthomyrmex careo Moffett, 1986', 'Acanthomyrmex', 'careo', '', 'NHMUK', 'Malaysia', 'X', 'minor worker', ''],
    ['usnm609605', 'holotype of Pseudomyrmex saxulum LaPolla, 2015', 'Pseudomyrmex', 'saxulum', '', 'USNM', 'USA', 'X', 'worker', ''],
    ['casent0900101', 'syntype of Monomorium plurale Arnold, 1944', 'Monomorium', 'plurale', '', 'MHNG', 'South Africa', 'X', 'worker', '1 worker'],
    ['casent0900110', 'Lecotype of Pheidole cornuta', 'Pheidole', 'cornuta', '', 'MHNG', 'Panama', 'X', 'worker', 'major worker'],
    ['casent0900111', 'syntype of Pheidole cornuta Forel, 1899', 'Pheidole', 'cornuta', '', 'NHMUK', 'Panama', 'X', 'worker', '1 major worker'],
    ['casent0900112', 'syntype of Pheidole cornuta Forel, 1899', 'Pheidole', 'cornuta', '', 'MSNG', 'Panama', 'X', 'worker', '1 minor worker'],
    ['casent0900113', 'syntype of Leptogenys insulana Forel, 1907', 'Leptogenys', 'insulana', '', 'NHMW', 'Comoros', 'X', 'worker', '1 worker'],
    ['focol0900114', 'syntype of Leptogenys dubitata Forel, 1908', 'Leptogenys', 'dubitata', '', 'ZMHB', 'Comoros', 'X', 'worker', '1 worker'],
    ['sam-ent-011905', 'type', 'Camponotus', 'marginalis', '', 'SAMC', 'South Africa', 'X', '', ''],
    ['casent0900125', 'holotype of Mystrium unicum Bihn, 2007', 'Mystrium', 'unicum', '', 'SMNK', 'Indonesia', 'X', 'worker', '1 worker'],
    ['casent0900126', 'syntype of Aenictus masculus Forel, 1913', 'Aenictus', 'masculus', '', 'MHNG', 'Indonesia', 'X', 'male', '1 male'],
    ['focol0900127', 'syntype of Aenictus masculus Forel, 1913', 'Aenictus', 'masculus', '', 'ZMHB', 'Indonesia', 'X', 'worker', '1 worker'],
    ['bmnhp24369', 'holotype', 'Taphopone', 'lapidea', '', 'BMNH', 'UK', 'X', 'queen', '1aQ'],
    ['casent0900131', 'syntype of Crematogaster insularis Andre, 1887', 'Crematogaster', 'insularis', '', 'NHMW', 'Madagascar', 'X', 'worker', '1 worker'],
    ['antweb0900128', 'syntype of Formica rufa substituta Emery, 1925', 'Formica', 'substituta', '', 'MHNG', 'Russia', 'X', 'worker', '1 worker'],
    ['casent0900310', 'lectotype of Crematogaster biroi quadriruga Forel, 1911', 'Crematogaster', 'biroi', 'quadriruga', 'MHNG', 'Thailand', 'X', 'worker', '1 worker'],
    ['casent0900311', 'syntype of Crematogaster biroi quadriruga Forel, 1911', 'Crematogaster', 'biroi', 'quadriruga', 'NHMUK', 'Thailand', 'X', 'worker', '1 worker'],
    ['casent0900320', 'syntype of Crematogaster scutellaris alii Forel, 1907', 'Crematogaster', 'scutellaris', 'alii', 'MHNG', 'Tunisia', 'X', 'worker', '1 worker'],
    ['casent0900341', 'syntype of Leptogenys dentilobis Forel, 1900', 'Leptogenys', 'dentilobis', '', 'NHMUK', 'India', 'X', 'worker', '1 worker'],
    ['casent0900331', 'syntype of Polyrhachis flavoflagellata Karavaiev, 1927', 'Polyrhachis', 'flavoflagellata', '', 'NHMB', 'Indonesia', 'X', 'worker', '1 worker'],
]

fails = []
def check(ok, what):
    if not ok: fails.append(what)

def main():
    with tempfile.TemporaryDirectory() as d:
        pj, aw = os.path.join(d, 'prot.jsonl'), os.path.join(d, 'aw.tsv')
        with open(pj, 'w') as f:
            for p in PROTONYMS: f.write(json.dumps(p) + '\n')
        with open(aw, 'w', newline='') as f:
            w = csv.writer(f, delimiter='\t'); w.writerow(AW_COLS); w.writerows(AW_ROWS[:3])
            # 2026-12-07: the AntWeb dump is tab-separated with NO quoting; a field that begins with a quote mark
            # ('"Matialis Expedition" day 10') made csv's default reader swallow the rows after it (5,880 on 7 Dec)
            f.write('\t'.join(['casent0777777', '"Canice (loc not found', 'Nothingus', 'x', '', 'CASC', 'Peru', 'X', 'worker', '']) + '\n')
            w.writerows(AW_ROWS[3:])
        run = lambda *a: subprocess.run([sys.executable, *a], capture_output=True, text=True)
        r1 = run(os.path.join(HERE, 'reconcile_types.py'), pj, aw, d)
        check(r1.returncode == 0, f'reconcile_types.py failed: {r1.stderr[-400:]}')
        r2 = run(os.path.join(HERE, 'build_inserts.py'), pj, aw, os.path.join(d, 'type_link_queue.csv'), d)
        check(r2.returncode == 0, f'build_inserts.py failed: {r2.stderr[-400:]}')
        if fails: return
        rd = lambda n, dd=d: list(csv.DictReader(open(os.path.join(dd, n))))
        tier = {r['code']: r['tier'] for r in rd('type_link_queue.csv')}
        mm = {(r['code'], r['type']) for r in rd('review_mismatches.csv')}
        fx = {r['code']: r['fix_type'] for r in rd('antweb_typestatus_fixes.csv')}
        adds = {r['protonym_id']: r for r in rd('primary_adds.csv')}
        june_held_file = os.path.exists(os.path.join(d, 'primary_adds_held.csv'))
        # second run with the 2026-11-03 options
        fj, ij, d2 = os.path.join(d, 'flags.jsonl'), os.path.join(d, 'inst.jsonl'), os.path.join(d, 'opt')
        os.makedirs(d2)
        with open(fj, 'w') as f:
            for x in FLAGS: f.write(json.dumps(x) + '\n')
        with open(ij, 'w') as f:
            for x in INSTITUTIONS: f.write(json.dumps(x) + '\n')
        cw = os.path.join(d, 'crosswalk.csv')
        with open(cw, 'w', newline='') as f:
            w = csv.writer(f); w.writerow(['code_a', 'code_b', 'relation', 'source', 'note']); w.writerows([list(x) + ['', ''] for x in CROSSWALK])
        r3 = run(os.path.join(HERE, 'build_inserts.py'), pj, aw, os.path.join(d, 'type_link_queue.csv'), d2,
                 f'--flags={fj}', f'--institutions={ij}', f'--crosswalk={cw}')
        check(r3.returncode == 0, f'build_inserts.py with options failed: {r3.stderr[-400:]}')
        if fails: return
        adds2 = {r['protonym_id']: r for r in rd('primary_adds.csv', d2)}
        held2 = {r['protonym_id']: r for r in rd('primary_adds_held.csv', d2)}
        excl2 = {r['code']: r for r in rd('linker_excluded_codes.csv', d2)}

    check(tier.get('amnh-bu014') == 'already_linked', 'spaced code AMNH Bu-014 not matched to amnh-bu014')
    check(('casent0825255', 'rank') in mm and ('casent0825256', 'rank') in mm, 'mivory holotype/paratype swap not flagged as rank')
    check('antweb1008471' not in fx, 'israele/israelis (connecting word + gender ending) flagged as an AntWeb fix')
    check(fx.get('casent0005639') == 'spelling', 'sylvaini/silvaini not flagged as spelling')
    check(fx.get('casent0900007') == 'current_combination', 'Syscia tolteca not flagged as current_combination')
    check(('casent0005483', 'misplacement') in mm, 'alapa holotype under dolabra not flagged as misplacement')
    check(tier.get('casent0999999') == 'nomatch', 'unknown protonym not nomatch')
    check(tier.get('casent0005639') is not None and tier.get('usnm609605') is not None,
          'rows after a field that begins with a quote mark were swallowed (read the dump with quoting=csv.QUOTE_NONE)')
    old = {'8', '9', '10', '11', '12', '13', '14', '15', '16'}
    check(old <= set(adds) and '17' not in adds, f'primary_adds protonyms {sorted(adds)}: 8 to 16 expected, 17 (code already in AntCat) must not be added again')
    check(not june_held_file, 'June mode wrote a held file')
    a = adds.get('8', {})
    check(a.get('case') == 'full_block' and a.get('needs_locality', '').startswith('yes'), 'bare holotype not a full_block needing locality')
    check(a.get('primary_new', '').endswith('Primary type specimen: AMNH-BUFB80.'), 'full block lacks the bare uppercase code AMNH-BUFB80')
    check(a.get('secondary_new', '').endswith('Secondary type specimen: AMNH-BUFB81.'), 'full block lacks the secondary block from the AntWeb paratype')
    check('locality' not in (a.get('primary_new', '') + a.get('secondary_new', '')).lower() and 'kachin' not in (a.get('primary_new', '') + a.get('secondary_new', '')).lower(),
          'an AntWeb-derived locality was written')
    check(a.get('clean') == '' and 'full block' in a.get('review_flags', ''), 'fault 5: a full block must never be clean')
    check(adds.get('9', {}).get('material_flag') == 'AntWeb syntype vs AntCat material holotype', f"syntype-vs-holotype material conflict not flagged: {adds.get('9', {}).get('material_flag')}")
    check(adds.get('9', {}).get('primary_new', '').endswith('Primary type depository: MCZC. Primary type specimen: CASENT0911221.'), 'pennsylvanica: the link must still be drafted')
    check(adds.get('9', {}).get('clean') == '', 'a material conflict is not clean')
    check(adds.get('10', {}).get('primary_new', '').endswith('Primary type specimens: CASENT0900001, CASENT0900193 (lectotype).'), f"moloch append text wrong: {adds.get('10', {}).get('primary_new')}")
    check('more than one specimen for a lectotype' in adds.get('10', {}).get('review_flags', ''), 'two codes for one lectotype not flagged')
    check(adds.get('11', {}).get('primary_new') == 'Primary type material: holotype worker. Primary type locality: China. Primary type depository: IZAS. Primary type specimen: CASENT0900011.', f"nyos add_depository text wrong: {adds.get('11', {}).get('primary_new')}")
    check(adds.get('16', {}).get('case') == 'specimen_addline', 'NGC-style "Type-depository:" not seen: a second depository line would be added')
    check('relabel first' in adds.get('16', {}).get('review_flags', '') and adds.get('16', {}).get('primary_new') == '', 'NGC-style labels must be relabelled before anything is drafted')
    # options
    check('12' not in adds2 and '13' not in adds2 and '17' not in adds2, 'held or present rows offered for entry')
    check(held2.get('12', {}).get('hold_reason') == 'replacement name', 'replacement name (replaced protonym unknown) not held')
    check(held2.get('13', {}).get('hold_reason') == 'nomen nudum; unavailable name', f"nomen nudum hold reason: {held2.get('13', {}).get('hold_reason')}")
    check(adds2.get('14', {}).get('depository_check') == 'AntWeb INBC = AntCat INBio ([Also] note)', 'INBC alias not resolved to INBio')
    check(adds2.get('14', {}).get('clean') == 'yes', f"INBC = INBio must not be a depository conflict: {adds2.get('14', {}).get('review_flags')}")
    check(adds2.get('15', {}).get('depository_check') == 'not an AntCat code: SMNS Stuttgart' and adds2.get('15', {}).get('clean') == '', 'non-code ownedby not flagged')
    check(all(adds2[k]['depository_check'] == '' for k in ('8', '9', '10', '11')), 'a valid AntCat code was flagged')
    a2 = adds2.get('8', {})
    check(a2.get('primary_new', '').endswith('Primary type specimen: AMNH-BUFB80.') and 'Secondary' not in a2.get('primary_new', ''),
          'primary_new holds more than the primary block')
    check(a2.get('secondary_new') == 'Secondary type material: paratype queens (number not stated). Secondary type depository: AMNH. Secondary type specimen: AMNH-BUFB81.',
          f"secondary_new wrong: {a2.get('secondary_new')}")
    # the seven faults (2026-12-07)
    g = lambda k, c: adds2.get(k, {}).get(c, '')
    check(g('20', 'primary_new').endswith('Primary type depository: MHNG. Primary type specimens: CASENT0900100, CASENT0900101.') and g('20', 'clean') == 'yes',
          f"fault 1 (specimens): {g('20', 'primary_new')} | {g('20', 'review_flags')}")
    check(g('21', 'primary_new').endswith('Primary type depository: MHNG. Primary type specimen: CASENT0900110 (lectotype).'), f"fault 2 (lectotype in primary): {g('21', 'primary_new')}")
    check(g('21', 'secondary_new').endswith('Secondary type depositories: BMNH, MHNG, MSNG. Secondary type specimens: CASENT0900111, CASENT0900112.'),
          f"faults 2 and 3 (syntypes of a lectotype record go secondary, with their depositories as AntCat codes): {g('21', 'secondary_new')}")
    check("AntCat's secondary material counts 1" in g('21', 'review_flags'), f"more paralectotypes than AntCat counts not flagged: {g('21', 'review_flags')}")
    check('CASENT0900111 is a major worker' in g('21', 'review_flags') and 'CASENT0900112 is a' not in g('21', 'review_flags'),
          f"a major worker where AntCat names only minor paralectotypes: {g('21', 'review_flags')}")
    check(g('22', 'primary_new') == '' and g('22', 'secondary_new') == 'Secondary type depository: NHMW. Secondary type specimen: CASENT0900113.'
          and 'secondary field is empty' in g('22', 'review_flags') and g('22', 'clean') == '',
          f"fault 2 (empty secondary field): {g('22', 'secondary_new')} | {g('22', 'review_flags')}")
    check("may be the lectotype" in g('23', 'review_flags'), f"a syntype in the lectotype's depository (ZMHB = MNHU) not flagged: {g('23', 'review_flags')}")
    check(g('24', 'primary_new').endswith('Primary type depositories: MSNG, SAMC. Primary type specimens: CASENT0900120, CASENT0900121, SAM-ENT-011905.') and g('24', 'clean') == 'yes',
          f"fault 3 (depository added): {g('24', 'primary_new')} | {g('24', 'review_flags')}")
    check('depository differs for a single specimen' in g('25', 'review_flags'), f"holotype in another depository not flagged: {g('25', 'review_flags')}")
    check(g('26', 'primary_new').endswith('Primary type specimen: CASENT0900126.') and 'FOCOL0900127' not in g('26', 'primary_new') and g('26', 'clean') == 'yes',
          f"fault 4 (caste): {g('26', 'primary_new')} | {g('26', 'review_flags')}")
    check('caste worker' in excl2.get('FOCOL0900127', {}).get('reason', ''), 'fault 4: the worker of a male-only species is not in linker_excluded_codes.csv')
    check(g('27', 'primary_new') == 'Primary type depository: BMNH. Primary type specimen: BMNHP24369.' and 'replaces' in g('27', 'review_flags'),
          f"fault 6 (newer registration replaces): {g('27', 'primary_new')} | {g('27', 'review_flags')}")
    check(g('31', 'secondary_new').endswith('Secondary type depositories: BMNH, MHNG. Secondary type specimen: CASENT0900311.') and g('31', 'clean') == 'yes',
          f"sample 2: '(perhaps also BMNH)' with a BMNH syntype must read 'BMNH, MHNG': {g('31', 'secondary_new')} | {g('31', 'review_flags')}")
    check(g('32', 'primary_new').endswith('Primary type depository: MHNG (perhaps also NHMB). Primary type specimen: CASENT0900320.'),
          f"sample 2: a remark no specimen confirms stays: {g('32', 'primary_new')}")
    check('rewrite by hand' in g('34', 'review_flags') and '(perhaps also BMNH or OXUM)' in g('34', 'primary_new') and g('34', 'clean') == '',
          f"sample 2: 'perhaps also BMNH or OXUM' confirmed by a BMNH specimen goes by hand: {g('34', 'primary_new')} | {g('34', 'review_flags')}")
    check(g('33', 'primary_new').endswith('Primary type depositories: NHMB, QMBA, SIZK. Primary type specimens: CASENT0900330, CASENT0900331.') and g('33', 'clean') == 'yes',
          f"sample 2: depositories in alphabetical order: {g('33', 'primary_new')} | {g('33', 'review_flags')}")
    check('CASENT0900131 is a worker, AntCat\'s secondary material has only male, queen' in g('30', 'review_flags') and g('30', 'clean') == '',
          f"a worker paralectotype where AntCat's secondary material has only a queen and a male: {g('30', 'review_flags')}")
    check('28' not in adds2 and '28' not in held2, 'fault 7: the replacement name still has a row')
    check(g('29', 'primary_new').endswith('Primary type depository: MHNG. Primary type specimen: ANTWEB0900128.') and 'moved from replacement name' in g('29', 'review_flags'),
          f"fault 7 (code on the replaced name): {g('29', 'primary_new')} | {g('29', 'review_flags')}")


if __name__ == '__main__':
    main()
    if fails:
        print('SELFTEST FAIL'); [print('  -', f) for f in fails]; sys.exit(1)
    print('SELFTEST PASS')
