#!/usr/bin/env python3
# propose_adjectives_set4.py -- READ ONLY. Names without a part of speech whose adjectival form Lewis & Short shows
# (word, final component, or a Latin suffix on a dictionary stem); holds nouns, chance matches and spelling questions.
#   LS_INDEX=ls_index.tsv python3 gender/propose_adjectives_set4.py COMPLETENESS.jsonl OUT.json
import json, re, sys, collections
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lexicon import load, lookup, fold
LS = load(os.environ.get('LS_INDEX', 'ls_index.tsv'))
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'propose_adjective_forms.py')).read().split('def last(n)')[0]
ns = {'__file__': os.path.join(os.path.dirname(os.path.abspath(__file__)), 'propose_adjective_forms.py')}; exec(src.replace("src, outdir = sys.argv[1], sys.argv[2]\nR = [json.loads(l) for l in open(src)]\nS = [r for r in R if r['group'] == 'species_group']", ''), ns)
forms = ns['forms']
EXPORT = sys.argv[1]
R = [json.loads(l) for l in open(EXPORT)]
S = [r for r in R if r['group'] == 'species_group' and not r['gender_agreement_type']]
GEN = re.compile(r'(ii|i|ae|orum|arum)$')
ADJ_ITYPE = re.compile(r'^(a, um|a|e|is, e|ra, rum|era, erum|us|ōris|ntis|cis|tis|is|e, is|ĭcis|ācis|ōcis|ĭtis|ŭlis|ĭdis|ĭpĭtis|ipitis|ĭpitis)\b')
NOUNISH = re.compile(r'(cola|colus|colum|perda|perdus|gyne|chaeta|membrum|noda|nodus|nodum|spina|spinus|cephala|cephalus|cephalum|scapa|scapus|scapum|nota|notus|notum|gnatha|gnathus|gnathum|gaster|gastra|thorax|soma|ura|derma|ops|odon|odus|pus|phila|philus|phyta|myrmex|ponera)$')
SUFFIXES = [
  ('atus', 'the suffix -atus "provided with"', ['a', 'us', 'um', 'is', 'es', 'o', 'are', '']),
  ('osus', 'the suffix -osus "full of"', ['a', 'us', 'um', 'is', 'es', '']),
  ('ulosus', 'the suffix -ulosus', ['us', 'a', 'um', '']),
  ('alis', 'the suffix -alis "of, belonging to"', ['a', 'us', 'um', 'is', 'es', '']),
  ('aris', 'the suffix -aris', ['a', 'us', 'um', 'is', '']),
  ('aceus', 'the suffix -aceus "like"', ['a', 'us', 'um', 'is', '']),
  ('eus', 'the suffix -eus "made of, coloured like"', ['a', 'us', 'um', 'is', 'es', '']),
  ('ellus', 'the diminutive -ellus', ['us', 'a', 'um', 'er', '']),
  ('ulus', 'the diminutive -ulus', ['us', 'a', 'um', 'is', '']),
  ('olus', 'the diminutive -olus', ['us', 'a', 'um', 'eus', '']),
  ('escens', 'the inchoative participle -escens "becoming"', ['us', 'a', 'eus', 'esco', 'eo', 'or', '']),
  ('iventris', 'the adjectival compound -ventris (venter, -tris)', ['us', 'a', 'is', '']),
  ('ipes', 'the compound -pes (pes, pedis)', ['us', 'is', '']),
  ('icornis', 'the adjectival compound -cornis (cornu)', ['us', 'is', '']),
  ('ipennis', 'the adjectival compound -pennis (penna)', ['us', 'is', '']),
  ('inervis', 'the adjectival compound -nervis (nervus)', ['us', 'is', '']),
  ('iformis', 'the adjectival compound -formis (forma)', ['us', 'a', 'is', '']),
  ('oides', 'the Greek suffix -oides "like"', []),
]
HOLD_WORDS = {
  'felis': 'felis is the noun "cat"', 'liberta': 'liberta is the noun "freedwoman"', 'dextra': 'dextra is also the noun "right hand"',
  'volucris': 'volucris is also the noun "bird"', 'hospita': 'hospita is also the noun "hostess, guest"', 'regia': 'regia is also the noun "palace"',
  'venefica': 'venefica is also the noun "witch"', 'vicaria': 'vicaria is also a noun', 'cognata': 'cognata is also the noun "kinswoman"',
  'minus': 'minus is the neuter or adverb of minor, not a word in -us', 'extra': 'extra is the adverb or preposition "outside"',
  'kitectum': 'no Latin analysis (ki- + tectum is a chance match)', 'vodensa': 'no Latin analysis', 'difficulta': 'no Latin analysis',
  'socorda': 'not a regular form (Latin socors, socordis)', 'flavocassis': 'ends in the noun cassis "helmet"', 'scifictus': 'no Latin analysis',
  'mimicans': 'no Latin analysis (mimic- + -ans)', 'cognatus': 'also a noun', 'isolatus': 'Neo-Latin or Italian isolato; not solatus', 'isolata': 'Neo-Latin or Italian isolato; not solatus',
}
G = {'masculine': 0, 'feminine': 1, 'neuter': 2}
def adjreadings(word):
    out = []
    for x in lookup(LS, word):
        if x['matched'] != 'as spelled': continue
        it = (x.get('itype') or '').strip()
        if x['kind'] in ('adjective', 'participle') or (x['kind'] == 'other' and ADJ_ITYPE.match(it)):
            if x['kind'] == 'adjective' or x['kind'] == 'participle' or it: out.append(x)
    return out
def nounreadings(word):
    return [x for x in lookup(LS, word) if x['matched'] == 'as spelled' and x['kind'] in ('noun', 'proper noun')]
prop, hold = [], []
VALID = ('valid', 'synonym', 'homonym', 'unidentifiable')
for r in S:
    e = r['epithet']; pid = r['protonym_id']
    def h(why): hold.append(dict(pid=pid, name=r['name'], epithet=e, why=why))
    if GEN.search(e): continue
    if r['nomen_nudum']: h('nomen nudum'); continue
    if len(e) <= 4: h('short word'); continue
    if e in HOLD_WORDS: h('held on reading: ' + HOLD_WORDS[e]); continue
    if e.endswith('matum'): h('-matum may be the Greek genitive plural of a noun in -ma (diastematum "of the gaps")'); continue
    if NOUNISH.search(e): h('ends in a noun or noun-forming element (policy of 23 Nov: noun phrase)'); continue
    f = forms(e)
    if not f or f == 'NOUN': h('ending not handled by the form rules'); continue
    m, fe, n, rule = f
    if e not in (m, fe, n): h(f'original spelling not among the forms {m}/{fe}/{n}'); continue
    # verification: the word in any of its three forms is an adjective or participle in L&S, and not a noun as spelled
    ev, level = '', ''
    nouns = nounreadings(e)
    for w in dict.fromkeys([e, m, fe, n]):
        a = adjreadings(w)
        if a:
            x = a[0]; ev = f"Lewis & Short: {x['headword']} {x.get('itype','')} ({x['kind'] if x['kind']!='other' else 'adjective'})"; level = 'dictionary'; break
    if not ev:
        for i in range(1, len(m) - 5):
            pre, suf = m[:i], m[i:]
            if not (re.search(r'[io]$', pre) or pre in ('sub','bi','tri','semi','ob','per','prae','pro','re','in','dis','ex','con','super','supra','infra','inter','para','pseudo','neo','quadri','multi','pauci','de','ad','circum')): continue
            a = adjreadings(suf)
            if a:
                x = a[0]; ev = f"final component {suf}: Lewis & Short {x['headword']} {x.get('itype','')}"; level = 'dictionary (component)'; break
    if not ev:
        for suf, what, bases in SUFFIXES:
            if not m.endswith(suf) or len(m) - len(suf) < 4: continue
            stem = m[: -len(suf)]
            for b in bases:
                cand = stem + b
                kinds = ('adjective', 'participle') if suf in ('ulus', 'olus', 'ellus', 'escens') else ('noun', 'adjective', 'participle', 'verb', 'other')
                hits = [x for x in lookup(LS, cand) if x['matched'] == 'as spelled' and x['kind'] in kinds]
                if hits:
                    x = hits[0]; ev = f"regular formation: {what} on {x['headword']} ({x['kind'] if x['kind']!='other' else 'word'}, Lewis & Short)"; level = 'compound in -ventris, -cornis, -pennis, -nervis, -formis, -pes' if suf.startswith('i') and suf not in ('itus',) else 'formation'; break
            if ev: break
    if not ev:
        st = re.search(r'(ensis|ense)$', e)
        if st and len(e) >= 8: ev, level = f"adjective with the Latin suffix -ensis on a place name (type locality: {r['locality'] or 'not given'})", 'formation'
    if not ev: h('forms not verified in Lewis & Short (word or final component) and no -ensis place adjective'); continue
    if nouns and level != 'formation': h('Lewis & Short has the word as spelled also as a noun: ' + '; '.join(sorted({x['headword'] for x in nouns}))); continue
    bad = []
    for t in r['taxa']:
        if t['status'] in VALID and t['genus_gender'] in G and t['name']:
            want = (m, fe, n)[G[t['genus_gender']]]
            if t['name'].split()[-1] != want: bad.append(f"{t['name']} ({t['status']}, {t['genus_gender']}) would be {want}")
    if bad: h('present spelling does not agree with the genus gender (a spelling question): ' + '; '.join(bad)); continue
    pos = 'participle' if re.search(r'(ens|ans|atus|itus|utus|sus|tus)$', m) and 'participle' in ev else 'adjective'
    prop.append(dict(pid=pid, name=r['name'], epithet=e, pos=pos, forms='/'.join((m, fe, n)), rule=rule, evidence=ev, level=level,
                     author=(r['authorship_key'] or '').replace('<i>', '').replace('</i>', ''), etym=r['etymology_taxt'] or ''))
print('proposed', len(prop), collections.Counter(p['level'] for p in prop), collections.Counter(p['pos'] for p in prop))
print('held', len(hold), collections.Counter(h['why'].split(':')[0] for h in hold).most_common())
json.dump(dict(prop=prop, hold=hold), open(sys.argv[2], 'w'), ensure_ascii=False)
