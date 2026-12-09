#!/usr/bin/env python3
"""
build_inserts.py — draft the AntCat type-field changes that add AntWeb type specimen codes.

Usage:
    python3 build_inserts.py PROTONYMS.jsonl ANTWEB.tsv type_link_queue.csv [OUTDIR]
                             [--flags=protonym_flags.jsonl] [--institutions=institutions.jsonl]
                             [--crosswalk=depository_crosswalk.csv]

Inputs
  PROTONYMS.jsonl  bolton/export_protonyms.rb (.jsonl or .jsonl.gz)
  ANTWEB.tsv       AntWeb specimen dump (.tsv or .tsv.gz); columns used: code, type_status,
                   caste, life_stage, ownedby
  queue            type_link_queue.csv from reconcile_types.py
  --flags          export_protonym_flags.rb. Names AntCat gives no type information under
                   (nomina nuda, unavailable names, quadrinomials to check) are held. A
                   replacement name's specimens go to the name it replaces when the export
                   says which protonym that is (replaces_protonym_ids); otherwise held.
  --institutions   AntCat institutions export: which depository codes AntCat knows, and
                   [Also]/[Formerly] aliases.
  --crosswalk      Bradley's depository crosswalk (code_a, code_b, relation = same): two codes
                   for one collection (BMNH = NHMUK, MNHU = ZMHB).

Outputs
  primary_adds.csv        one row per protonym. primary_new / secondary_new are the whole field
                          as it reads after the change (empty = field unchanged). clean = yes
                          when nothing in review_flags: only those rows may be written in bulk.
  primary_adds_held.csv   held by convention, with hold_reason (only with --flags)
  linker_excluded_codes.csv  AntWeb type specimens NOT added, with the reason (caste not in
                          AntCat's material; type status that is not a kind of type)

Rules settled in June 2026 (selftest.py checks them)
  - Enter the bare specimen code, uppercased. Never write a locality taken from AntWeb.
  - Material conflicts are flagged, not withheld.

Rules from Bradley's review of the first sample (week 3, returned 11 Nov 2026; the seven faults)
  1. "specimen" / "depository" become "specimens" / "depositories" when the line holds more
     than one.
  2. Where AntCat records a lectotype (or neotype), AntWeb's syntypes are paralectotypes: they
     go in the secondary field. AntWeb's lectotype goes in the primary field as
     "CODE (lectotype)". A syntype in the lectotype's own depository may be the lectotype
     itself: flagged, not drafted as clean.
  3. A specimen in a depository AntCat does not list gets that depository added, as the AntCat
     code. For a single specimen (holotype, lectotype, neotype) another depository is a
     conflict: flagged.
  4. A specimen whose caste AntCat's material does not include is not type material
     (FOCOL1145, a worker of a species described from males): not added, listed in
     linker_excluded_codes.csv.
  5. A full block (AntCat has no type text) needs the publication's material; AntWeb alone is
     never enough: always flagged.
  6. A code that is a newer registration of the code AntCat has (BMNHP24369 for
     "BMNH In.24369") replaces it, and is flagged for a look.
  7. A replacement name's type is the type of the name it replaces: the code goes on that
     protonym.
"""
import csv, gzip, json, re, sys
from collections import defaultdict, Counter
csv.field_size_limit(10**9)

OPTS = dict(a[2:].split('=', 1) for a in sys.argv[1:] if a.startswith('--') and '=' in a)
ARGS = [a for a in sys.argv[1:] if not a.startswith('--')]
PROT = ARGS[0] if len(ARGS) > 0 else 'protonyms_species_typeinfo.jsonl'
AW   = ARGS[1] if len(ARGS) > 1 else 'aw.tsv'
QUEUE= ARGS[2] if len(ARGS) > 2 else 'type_link_queue.csv'
OUT  = (ARGS[3].rstrip('/') + '/') if len(ARGS) > 3 else ''

def opener(path, **kw):
    return gzip.open(path, 'rt', **kw) if path.endswith('.gz') else open(path, **kw)

# ---------------------------------------------------------------- optional inputs
FLAGS = {}
if OPTS.get('flags'):
    for line in open(OPTS['flags'], encoding='utf-8'):
        if line.strip():
            f_ = json.loads(line); FLAGS[str(f_['protonym_id'])] = f_

def is_replacement(pid):
    f_ = FLAGS.get(pid) or {}
    return bool(f_.get('replacement_name') or f_.get('replacement_name_taxt'))

def replaced_protonym(pid):
    """The one protonym this replacement name replaces, or '' (unknown, or more than one)."""
    ids = [str(x) for x in ((FLAGS.get(pid) or {}).get('replaces_protonym_ids') or [])]
    return ids[0] if len(ids) == 1 else ''

def hold_reason(pid):
    f_ = FLAGS.get(pid)
    if not f_: return ''
    why = []
    if f_.get('nomen_nudum'): why.append('nomen nudum')
    if f_.get('replacement_name'): why.append('replacement name')
    elif f_.get('replacement_name_taxt'): why.append('history text says replacement name')
    st = f_.get('taxon_statuses') or []
    if st and all(x == 'unavailable' for x in st): why.append('unavailable name')
    if f_.get('name_type') == 'InfrasubspeciesName': why.append('quadrinomial: check whether the name was later used at another rank')
    return '; '.join(why)

ABBR, ALIAS, ALSO = set(), {}, []
if OPTS.get('institutions'):
    for line in open(OPTS['institutions'], encoding='utf-8'):
        if not line.strip(): continue
        i_ = json.loads(line); ab = (i_.get('abbreviation') or '').strip()
        if not ab: continue
        ABBR.add(ab)
        m = re.match(r'^[\[\{]\s*(?:Also|Formerly)\s+([^\]\}]+)[\]\}]', i_.get('name') or '', re.I)
        if m:
            for x in re.split(r'[;,]', m.group(1)):
                if x.strip(): ALIAS.setdefault(x.strip(), ab); ALSO.append((x.strip(), ab))

SAME = defaultdict(set)          # crosswalk: codes that name one collection
if OPTS.get('crosswalk'):
    with open(OPTS['crosswalk'], newline='', encoding='utf-8') as f:
        for d in csv.DictReader(f):
            if (d.get('relation') or '').strip() == 'same':
                a, b = d['code_a'].strip(), d['code_b'].strip()
                SAME[a].add(b); SAME[b].add(a)

for a_, b_ in ALSO:               # [Also] notes: one collection under two codes
    SAME[a_].add(b_); SAME[b_].add(a_)
USE = Counter()                   # how often AntCat's type fields use each depository code (filled on load)

def same_dep(a, b):
    return a == b or b in SAME.get(a, ()) or ALIAS.get(a) == b or ALIAS.get(b) == a

def preferred(d):
    """Of the AntCat codes for one collection, the one AntCat's type fields use most
    (BMNH 3,756 against NHMUK 142 on 6 Dec 2026), so one catalogue does not mix both."""
    cands = [x for x in {d} | set(SAME.get(d, ())) if (not ABBR or x in ABBR)]
    if not cands: return d
    return max(cands, key=lambda x: (USE[x], x == d))

def antcat_dep(d, listed=()):
    """AntWeb ownedby -> (the code to write in AntCat, problem). A code AntCat's line already has
    under another spelling wins; then the code itself, an [Also] alias, a crosswalk partner."""
    for x in listed:
        if same_dep(d, x): return x, ''
    if not ABBR: return d, ''
    if d in ABBR or d in ALIAS or any(x in ABBR for x in SAME.get(d, ())): return preferred(d), ''
    return d, f"not an AntCat code: {d}"

def depository_check(deps):
    """Kept from 2026-11-03: AntWeb ownedby values that are not AntCat codes."""
    if not ABBR: return ''
    out = []
    for d in deps:
        if d in ABBR: continue
        out.append(f"AntWeb {d} = AntCat {ALIAS[d]} ([Also] note)" if d in ALIAS else f"not an AntCat code: {d}")
    return '; '.join(out)

def ncode(s): return re.sub(r'[^A-Z0-9]', '', (s or '').upper())

def present_check(codes, p):
    """2026-11-08. reconcile_types.py finds codes in AntCat text with one regex, which misses
    spellings like "USNM# 609605" and does not read type notes. Same letters and digits, up to
    3 separators between them, not inside a longer code."""
    out = []
    for fld, lab in (('primary_type_taxt', ''), ('secondary_type_taxt', 'secondary field'), ('type_notes_taxt', 'type notes')):
        t = p.get(fld) or ''
        for c in codes:
            n = ncode(c)
            if not n: continue
            m = re.search(r'(?<![A-Za-z0-9])' + r'[^A-Za-z0-9]{0,3}'.join(re.escape(ch) for ch in n) + r'(?![A-Za-z0-9])', t, re.I)
            if m:
                out.append(f"already in AntCat{' ' + lab if lab else ''}, written \"{m.group(0)}\"")
    return '; '.join(dict.fromkeys(out))

# ---------------------------------------------------------------- kinds and castes
SING = {'holotype', 'lectotype', 'neotype'}
KIND_FIX = {'lecotype': 'lectotype', 'cotype': 'syntype', 'cotypu': 'syntype'}
PRIMARY_KINDS = {'holotype', 'lectotype', 'neotype', 'syntype', 'type'}
SECONDARY_KINDS = {'paratype', 'paralectotype'}

def kind_of(ts):
    k = ts.split(' of ')[0].strip().lower().rstrip('s')
    return KIND_FIX.get(k, k)

def ac_material(t):
    """AntCat's material kind from a field's material line: (kind, uncertain)."""
    m = re.search(r'type[- ]material:\s*(?:[\d\s]+)?([a-z]+)\s*(\(\?\))?', t or '', re.I)
    if not m or m.group(1).lower() not in ('holotype', 'lectotype', 'neotype', 'syntype', 'syntypes', 'cotype', 'cotypes'):
        return ('', False)
    return (KIND_FIX.get(m.group(1).lower().rstrip('s'), m.group(1).lower().rstrip('s')), bool(m.group(2)))

def ac_material_kind(t): return ac_material(t)[0]

def material_count(t):
    """How many specimens a field's material line states, or 0 when any part gives no number."""
    m = re.search(r'material:(.*?)(?:\.\s+(?:Primary|Secondary|Type|Paratype)[ -]|\.?$)', t or '', re.I | re.S)
    if not m: return 0
    total = 0
    for part in re.split(r',\s*', re.sub(r'\([^)]*\)', '', m.group(1))):
        n = re.match(r'\s*(\d+)\s', part)
        if not n: return 0
        total += int(n.group(1))
    return total

CASTE_WORDS = (('worker', 'worker'), ('soldier', 'worker'), ('ergate', 'worker'),
               ('queen', 'queen'), ('gyne', 'queen'), ('female', 'queen'), ('male', 'male'))
def castes_in_material(t):
    """Castes named in a field's material line. Empty when no caste is named."""
    m = re.search(r'material:(.*?)(?:\.\s+(?:Primary|Secondary|Type|Paratype)[ -]|$)', t or '', re.I | re.S)
    if not m: return set()
    s = re.sub(r'\bfemales?\b', ' queen ', m.group(1).lower())   # "female" holds "male"
    return {c for w, c in CASTE_WORDS if re.search(r'\b' + w, s)}

def subcastes_in_material(t):
    """'major' / 'minor' named for workers in a field's material line (empty when neither is)."""
    m = re.search(r'material:(.*?)(?:\.\s+(?:Primary|Secondary|Type|Paratype)[ -]|$)', t or '', re.I | re.S)
    if not m: return set()
    return {w for w in ('major', 'minor') if re.search(r'\b' + w + r'\b', m.group(1).lower())}

def spec_subcaste(s):
    l = (s.get('life') or '').lower()
    return {w for w in ('major', 'minor') if re.search(r'\b' + w + r'\b', l)}

def spec_caste(s):
    c = (s.get('caste') or '').strip().lower()
    return c if c in ('worker', 'queen', 'male') else ''

def caste_word(s):
    c = (s.get('caste') or '').lower()
    if c in ('worker', 'queen', 'male'): return c
    l = (s.get('life') or '').lower()
    for w in ['worker', 'queen', 'male', 'gyne', 'soldier']:
        if w in l: return w
    return 'specimen'

def material_line(specs):
    kinds = defaultdict(int)
    for s in specs: kinds[(s['kind'], caste_word(s))] += 1
    out = []
    for (k, c), n in kinds.items():
        if k in SING: out.append(f"{k} {c}")
        else: out.append(f"{n} {k} {c}s" if n > 1 else f"{k} {c}s (number not stated)")
    return ', '.join(out)

# ---------------------------------------------------------------- reading and editing a field
LABEL = re.compile(r'(Primary|Secondary) type (material|localit(?:y|ies)|depositor(?:y|ies)|specimens?)( and specimens?)?:')
NGC_LABEL = re.compile(r'\b(?:Type|Paratype|Lectotype|Paralectotype|Syntype|Holotype)-(?:material|localit|depositor|specimen)', re.I)

def segments(t):
    """[(what, start_of_label, start_of_content, end_of_content)] for the standard labels."""
    ms = list(LABEL.finditer(t))
    out = []
    for i, m in enumerate(ms):
        what = {'m': 'material', 'l': 'locality', 'd': 'depository', 's': 'specimen'}[m.group(2)[0]]
        if m.group(3): what = 'depository_and_specimen'
        out.append((what, m.start(), m.end(), ms[i + 1].start() if i + 1 < len(ms) else len(t)))
    return out

CODE_LIST = re.compile(r'^[A-Za-z][A-Za-z\-]*(?:, [A-Za-z][A-Za-z\-]*)*$')
def dep_codes(content):
    """The depository codes of a line, or None when the line is more than a plain list."""
    c = content.strip().rstrip('.').strip()
    return c.split(', ') if CODE_LIST.match(c) else None

def set_segment(t, seg, label, content):
    what, a, b, e = seg
    tail = t[e:]
    return t[:a] + f"{label}: {content}." + (' ' + tail.lstrip() if tail.strip() else '')

PERHAPS = re.compile(r'^([A-Za-z][A-Za-z\-]*(?:, [A-Za-z][A-Za-z\-]*)*) \(perhaps also ([A-Za-z][A-Za-z\-]*(?:,? (?:and )?[A-Za-z][A-Za-z\-]*)*)\)$')
def resolve_perhaps(content, confirmed):
    """9 Dec (Bradley, sample 2): "MHNG (perhaps also BMNH)" with a type specimen in BMNH on
    AntWeb reads "BMNH, MHNG". Codes of the remark that no specimen confirms stay in it.
    Returns the new content, or None when the line is not of this form or nothing is confirmed."""
    m = PERHAPS.match(content.strip().rstrip('.').strip())
    if not m: return None
    if re.search(r'\bor\b', m.group(2)): return None      # "perhaps also BMNH or OXUM": by hand (flagged by the caller)
    main = m.group(1).split(', '); maybe = re.split(r',? (?:and )?|, ', m.group(2))
    maybe = [x for x in maybe if x]
    yes = [x for x in maybe if any(x == c or same_dep(c, x) for c in confirmed)]
    if not yes: return None
    rest = [x for x in maybe if x not in yes]
    out = ', '.join(sorted(set(main) | set(yes)))
    return out + (f" (perhaps also {', '.join(rest)})" if rest else '')

def add_codes(t, which, new_codes, deps_to_add, flags, replace=None, confirmed=()):
    """Return the field text with new_codes on its specimen line (and deps_to_add on its
    depository line). which = 'Primary' or 'Secondary'. Problems go to flags and the field is
    still drafted as well as it can be. replace = {old text: new code} (fault 6).
    confirmed = AntCat codes of the depositories of the specimens being added: a
    "(perhaps also X)" remark that one of them confirms is resolved (resolve_perhaps)."""
    t = (t or '').strip()
    if confirmed and t and not NGC_LABEL.search(t):
        for s_ in [s for s in segments(t if t.endswith('.') else t + '.') if s[0] == 'depository']:
            tt = t if t.endswith('.') else t + '.'
            new = resolve_perhaps(tt[s_[2]:s_[3]], confirmed)
            mo = re.search(r'\(perhaps also ([^)]*\bor\b[^)]*)\)', tt[s_[2]:s_[3]])
            if mo and any(re.search(rf'\b{re.escape(c)}\b', mo.group(1)) for c in confirmed):
                flags.append(f"{which.lower()} depository remark \"perhaps also {mo.group(1)}\": a specimen confirms one; rewrite by hand")
            if new is not None:
                n_ = len(new.split(' (perhaps')[0].split(', '))
                t = set_segment(tt, s_, f"{which} type depositor{'ies' if n_ > 1 else 'y'}", new)
                break
    if t and NGC_LABEL.search(t):
        flags.append(f"{which.lower()} field has NGC-style labels: relabel first"); return ''
    if t and not t.endswith('.'): t += '.'
    segs = segments(t)
    if t and not segs:
        flags.append(f"{which.lower()} field has no standard labels: by hand"); return ''
    for m_ in re.finditer(r'(?:^|(?<=[.)] ))([A-Z][A-Za-z\- ]{3,45}?):', t):
        if not LABEL.match(t, m_.start()):
            flags.append(f"{which.lower()} field has a label that is not standard (\"{m_.group(1)}:\"): by hand")
    if ABBR:
        for s_ in segs:
            if s_[0] == 'depository':
                have_ = dep_codes(t[s_[2]:s_[3]]) or []
                for x_ in have_:
                    if x_ not in ABBR and x_ not in ALIAS: flags.append(f"AntCat's {which.lower()} depository line has a code that is not an institution: {x_}")
    # depositories first (the segment offsets change afterwards)
    if deps_to_add:
        dsegs = [s for s in segs if s[0] == 'depository']
        if len(dsegs) > 1 or any(s[0] == 'depository_and_specimen' for s in segs):
            flags.append(f"{which.lower()} depository line: by hand (add {', '.join(deps_to_add)})")
        elif dsegs:
            have = dep_codes(t[dsegs[0][2]:dsegs[0][3]])
            if have is None:
                flags.append(f"{which.lower()} depository line is not a plain list: add {', '.join(deps_to_add)} by hand")
            else:
                # 9 Dec (Bradley, sample 2): AntCat lists depositories in alphabetical order
                allc = sorted(set(have) | set(deps_to_add))
                t = set_segment(t, dsegs[0], f"{which} type depositor{'ies' if len(allc) > 1 else 'y'}", ', '.join(allc))
        else:
            ssegs = [s for s in segs if s[0] == 'specimen']
            line = f"{which} type depositor{'ies' if len(deps_to_add) > 1 else 'y'}: {', '.join(sorted(deps_to_add))}."
            if ssegs: t = (t[:ssegs[0][1]].rstrip() + ' ' + line + ' ' + t[ssegs[0][1]:]).strip()
            else: t = (t + ' ' + line).strip()
        segs = segments(t)
    ssegs = [s for s in segs if s[0] == 'specimen']
    if any(s[0] == 'depository_and_specimen' for s in segs) or len(ssegs) > 1:
        flags.append(f"{which.lower()} specimen line: by hand"); return t
    if ssegs:
        what, a, b, e = ssegs[0]
        if t[e:].strip():
            flags.append(f"{which.lower()} specimen line is not the last line: by hand"); return t
        content = t[b:e].strip().rstrip('.').strip()
        for old, new in (replace or {}).items():
            if old in content: content = content.replace(old, new)
            else: flags.append(f"cannot find \"{old}\" to replace: by hand")
        add = [c for c in new_codes if c not in (replace or {}).values()]
        if add: content = content + ', ' + ', '.join(add)
        n = len([x for x in re.split(r',\s*', content) if x.strip()])
        t = t[:a] + f"{which} type specimen{'s' if n > 1 else ''}: {content}."
    else:
        t = (t + ' ' + f"{which} type specimen{'s' if len(new_codes) > 1 else ''}: {', '.join(new_codes)}.").strip()
    return t

def listed_deps(t, which):
    """Depository codes a field names, loosely (every capitalised code-like word of its lines)."""
    out = []
    for what, a, b, e in segments(t or ''):
        if what.startswith('depository') and t[a:].startswith(which):
            if ABBR: out += [w for w in re.findall(r'[A-Za-z][A-Za-z\-]+', t[b:e]) if w in ABBR]
            else: out += re.findall(r'\b[A-Z][A-Za-z]{1,}[A-Z][A-Za-z\-]*\b|\b[A-Z]{3,}\b', t[b:e])
    return list(dict.fromkeys(out))

def reregistered(code, field_text):
    """Fault 6: the text AntCat has for the same specimen under an older registration: same
    digits (4 or more), same leading letters, e.g. "BMNH In.24369" for BMNHP24369."""
    m = re.search(r'(\d{4,})$', ncode(code))
    lead = re.match(r'[A-Z]+', ncode(code))
    if not m or not lead: return ''
    for what, a, b, e in segments(field_text or ''):
        if what != 'specimen': continue
        for tok in re.split(r',\s*', field_text[b:e].strip().rstrip('.')):
            tok = tok.strip(); core = re.sub(r'\s*\([^)]*\)\s*$', '', tok)
            n = ncode(core)
            if n and n != ncode(code) and n.endswith(m.group(1)) and re.match(r'[A-Z]+', n) \
               and (lead.group(0).startswith(re.match(r'[A-Z]+', n).group(0)[:4]) or re.match(r'[A-Z]+', n).group(0).startswith(lead.group(0)[:4])):
                return core
    return ''

# ---------------------------------------------------------------- load
prot = {}
for line in opener(PROT, encoding='utf-8'):
    if line.strip():
        p = json.loads(line); prot[str(p['protonym_id'])] = p
        for fld in ('primary_type_taxt', 'secondary_type_taxt'):
            for m_ in re.finditer(r'depositor(?:y|ies)[^:]*:([^.]*)', p.get(fld) or ''):
                for w_ in re.findall(r'[A-Za-z][A-Za-z\-]+', m_.group(1)): USE[w_] += 1

awf = {}
with opener(AW, newline='', encoding='utf-8', errors='replace') as f:
    r = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE); hdr = next(r); H = {h: i for i, h in enumerate(hdr)}
    G = lambda row, k: row[H[k]] if (k in H and len(row) > H[k]) else ''
    for row in r:
        if not G(row, 'type_status'): continue
        awf[ncode(G(row, 'code'))] = dict(code=G(row, 'code'), ts=G(row, 'type_status'), kind=kind_of(G(row, 'type_status')),
            caste=G(row, 'caste'), life=G(row, 'life_stage'), dep=G(row, 'ownedby').strip())

autoP = defaultdict(list); autoS = defaultdict(list); qname = {}
with open(QUEUE, newline='') as f:
    for d in csv.DictReader(f):
        if d['tier'] == 'auto' and d['antcat_protonym_ids']:
            (autoP if d['primary'] == 'True' else autoS)[d['antcat_protonym_ids']].append(d)
            qname[d['antcat_protonym_ids']] = d['antcat_protonyms']

# fault 7: a replacement name's specimens belong on the name it replaces
moved = {}                       # target pid -> [(from pid, from name)]
for src in [p_ for p_ in list(autoP) + list(autoS) if is_replacement(p_)]:
    tgt = replaced_protonym(src)
    if not tgt or tgt not in prot: continue
    for A in (autoP, autoS):
        if src in A: A[tgt] += A.pop(src)
    moved.setdefault(tgt, [])
    if (src, qname.get(src, '')) not in moved[tgt]: moved[tgt].append((src, qname.get(src, '')))

# ---------------------------------------------------------------- draft
rows = []; excluded = []
for pid in list(autoP):
    P = prot.get(pid, {})
    cur = (P.get('primary_type_taxt') or '').strip(); sec = (P.get('secondary_type_taxt') or '').strip()
    name = P.get('name') or qname.get(pid, '')
    specs = [dict(awf[ncode(r_['code'])]) for r_ in autoP[pid] if ncode(r_['code']) in awf]
    if not specs: continue
    flags = []; fixes = []
    if pid in moved:
        frm = '; '.join(f"{n_} ({i_})" for i_, n_ in moved[pid])
        flags.append(f"moved from replacement name {frm}: AntWeb names the replacement name")
    # codes this protonym already has, written another way or in type notes: never add again
    already = [s for s in specs if present_check([s['code']], P)]
    specs = [s for s in specs if s not in already]
    pres = present_check([s['code'] for s in already], P)

    ack, unsure = ac_material(cur)
    has_block = bool(cur); ngc = bool(NGC_LABEL.search(cur))
    case_full = not has_block
    pcast = castes_in_material(cur)
    to_primary = []; to_secondary = []
    for s in specs:
        k = s['kind']
        if k not in PRIMARY_KINDS:
            excluded.append(dict(protonym_id=pid, protonym=name, code=s['code'].upper(), antweb_type_status=s['ts'],
                                 reason=f"AntWeb type status is not a kind of type: \"{s['ts'].split(' of ')[0]}\""))
            continue
        sc = spec_caste(s)
        if has_block and sc and pcast and sc not in pcast and not (ack in SING and k in ('syntype', 'type')):
            excluded.append(dict(protonym_id=pid, protonym=name, code=s['code'].upper(), antweb_type_status=s['ts'],
                                 reason=f"caste {sc}: AntCat's primary material has only {', '.join(sorted(pcast))}"))
            continue
        if has_block and ack in ('lectotype', 'neotype') and k in ('syntype', 'type'):
            to_secondary.append(s)                       # fault 2
        else:
            to_primary.append(s)
            if has_block and ack and k != ack and not (k == 'type' and ack == 'syntype'):
                flags.append(f"AntWeb {k} vs AntCat material {ack}{' (?)' if unsure else ''}: {s['code'].upper()}")
    if not to_primary and not to_secondary: continue

    prim_new = ''; sec_new = ''; needs_locality = ''
    plisted = listed_deps(cur, 'Primary'); slisted = listed_deps(sec, 'Secondary')
    dep_problems = []

    if case_full:
        # fault 5: the publication's material is needed; this is only a starting draft
        case = 'full_block'; needs_locality='yes (from publication)'
        flags.append('full block: material, numbers and castes from the publication, not from AntWeb')
        deps = []
        for s in to_primary:
            d, prob = antcat_dep(s['dep']) if s['dep'] else ('', '')
            if prob: dep_problems.append(prob)
            if d and d not in deps: deps.append(d)
        codes = [s['code'].upper() for s in to_primary]
        prim_new = (f"Primary type material: {material_line(to_primary)}. "
                    f"Primary type depositor{'ies' if len(deps) > 1 else 'y'}: {', '.join(sorted(deps))}. "
                    f"Primary type specimen{'s' if len(codes) > 1 else ''}: {', '.join(codes)}.")
        sspecs = [dict(awf[ncode(r_['code'])]) for r_ in autoS.get(pid, []) if ncode(r_['code']) in awf]
        sspecs = [s for s in sspecs if s['kind'] in SECONDARY_KINDS and not present_check([s['code']], P)]
        if sspecs and not sec:
            sdeps = []
            for s in sspecs:
                d, prob = antcat_dep(s['dep']) if s['dep'] else ('', '')
                if prob: dep_problems.append(prob)
                if d and d not in sdeps: sdeps.append(d)
            scodes = [s['code'].upper() for s in sspecs]
            sec_new = (f"Secondary type material: {material_line(sspecs)}. "
                       f"Secondary type depositor{'ies' if len(sdeps) > 1 else 'y'}: {', '.join(sorted(sdeps))}. "
                       f"Secondary type specimen{'s' if len(scodes) > 1 else ''}: {', '.join(scodes)}.")
            to_secondary = sspecs
    else:
        has_spec = any(s_[0] == 'specimen' for s_ in segments(cur)) or bool(re.search(r'type[- ]specimen', cur, re.I))
        has_dep = bool(re.search(r'type[- ]deposit', cur, re.I))
        case = 'specimen_append' if has_spec else ('specimen_addline' if has_dep else 'add_depository')
        # ---- primary field
        if to_primary:
            codes = []; deps_add = []; repl = {}
            existing_codes = any(s_[0] == 'specimen' for s_ in segments(cur))
            for s in to_primary:
                c = s['code'].upper()
                old = reregistered(c, cur)
                if old:
                    repl[old] = c; flags.append(f"replaces AntCat's \"{old}\" (newer registration of the same specimen?)")
                if ack in ('lectotype', 'neotype') and s['kind'] == ack: c = f"{c} ({ack})"
                codes.append(c)
                if not s['dep']:
                    flags.append(f"AntWeb gives no depository for {s['code'].upper()}"); continue
                d, prob = antcat_dep(s['dep'], plisted)
                if prob: dep_problems.append(prob); continue
                if d in plisted or any(same_dep(d, x) for x in plisted): continue
                if ack in SING and plisted:
                    flags.append(f"depository differs for a single specimen: AntCat {', '.join(plisted)}, AntWeb {s['dep']} ({s['code'].upper()})")
                elif ngc: pass                                         # relabel first; nothing can be read yet
                elif has_dep and not plisted:
                    flags.append(f"AntCat's depository line names no collection, AntWeb {s['dep']} ({s['code'].upper()})")
                elif d not in deps_add: deps_add.append(d)             # fault 3
            if ack in SING and (len([s for s in to_primary if s['kind'] in SING or s['kind'] == 'type']) > 1
                                or (existing_codes and not repl and any(s['kind'] == ack for s in to_primary))):
                flags.append(f"more than one specimen for a {ack}")
            conf = [x for s in to_primary if s['dep'] for x in (s['dep'], antcat_dep(s['dep'], plisted)[0])]
            prim_new = add_codes(cur, 'Primary', codes, deps_add, flags, repl, confirmed=conf)
        # ---- secondary field (fault 2: paralectotypes)
        if to_secondary:
            scast = castes_in_material(sec)
            keep = []
            for s in to_secondary:
                sc = spec_caste(s)
                if sc and (pcast or scast) and sc not in (pcast | scast):
                    excluded.append(dict(protonym_id=pid, protonym=name, code=s['code'].upper(), antweb_type_status=s['ts'],
                                         reason=f"caste {sc}: AntCat's material has only {', '.join(sorted(pcast | scast))}"))
                    continue
                if sc and scast and sc not in scast:
                    flags.append(f"{s['code'].upper()} is a {sc}, AntCat's secondary material has only {', '.join(sorted(scast))}")
                keep.append(s)
            to_secondary = keep
            if to_secondary and not sec:
                flags.append("secondary field is empty: its material and locality come from the designation")
            deps_add = []
            for s in to_secondary:
                if not s['dep']:
                    flags.append(f"AntWeb gives no depository for {s['code'].upper()}"); continue
                if plisted and any(same_dep(s['dep'], x) for x in plisted) and not any(t_['kind'] == ack for t_ in to_primary) \
                   and not any(s_[0] == 'specimen' for s_ in segments(cur)):
                    flags.append(f"{s['code'].upper()} is in the {ack}'s depository ({s['dep']}): it may be the {ack}")
                d, prob = antcat_dep(s['dep'], slisted)
                if prob: dep_problems.append(prob); continue
                if d in slisted or any(same_dep(d, x) for x in slisted): continue
                if d not in deps_add: deps_add.append(d)
            if to_secondary:
                conf = [x for s in to_secondary if s['dep'] for x in (s['dep'], antcat_dep(s['dep'], slisted)[0])]
                sec_new = add_codes(sec, 'Secondary', [s['code'].upper() for s in to_secondary], deps_add, flags, confirmed=conf)
                stated = material_count(sec)
                have = sum(len([x for x in re.split(r',\s*', sec[b_:e_].strip().rstrip('.')) if x.strip()])
                           for w_, a_, b_, e_ in segments(sec) if w_ == 'specimen')
                if stated and have + len(to_secondary) > stated:
                    flags.append(f"AntCat's secondary material counts {stated}, with these codes the field lists {have + len(to_secondary)} specimens")
        if not to_primary and not to_secondary: continue
    for dprob in dict.fromkeys(dep_problems): flags.append(dprob)
    for s in to_primary + to_secondary:          # 7 Dec: a major where AntCat's material has only minors, or the reverse
        mat = cur if s in to_primary else (sec or cur)
        want = subcastes_in_material(mat) or subcastes_in_material(cur)
        got = spec_subcaste(s)
        if want and got and not (got & want):
            flags.append(f"{s['code'].upper()} is a {'/'.join(sorted(got))} worker, AntCat's material names only {'/'.join(sorted(want))} workers")

    added = to_primary + to_secondary
    pcodes = ', '.join(s['code'].upper() for s in added)
    awurls = ' '.join(f"https://www.antweb.org/specimen.do?name={s['code']}" for s in added)
    mat_flag = '; '.join(dict.fromkeys(re.sub(r'( \(\?\))?: [^:]*$', '', f_) for f_ in flags
                                       if f_.startswith('AntWeb ') and ' vs AntCat material ' in f_))
    flags = list(dict.fromkeys(flags))
    rows.append(dict(protonym_id=pid, protonym=name, antcat_url=f"https://antcat.org/protonyms/{pid}", case=case,
        specimen_codes=pcodes,
        add_text=' '.join(x for x in [('primary: ' + ', '.join(s['code'].upper() for s in to_primary)) if to_primary else '',
                                      ('secondary: ' + ', '.join(s['code'].upper() for s in to_secondary)) if to_secondary else ''] if x),
        material_flag=mat_flag, needs_locality=needs_locality, antweb_urls=awurls,
        primary_add=prim_new, secondary_add=sec_new,
        primary_now=cur, secondary_now=sec, primary_new=prim_new, secondary_new=sec_new,
        depository_check=depository_check(sorted({s['dep'] for s in added if s['dep']})),
        present_check=pres, review_flags='; '.join(flags), clean='' if flags else 'yes',
        hold_reason=hold_reason(pid)))

rows.sort(key=lambda d: (d['clean'] != 'yes', d['case'], d['protonym']))
COLS = ['protonym_id', 'protonym', 'antcat_url', 'case', 'specimen_codes', 'add_text', 'material_flag',
        'needs_locality', 'antweb_urls', 'primary_add', 'secondary_add', 'depository_check', 'present_check',
        'primary_now', 'secondary_now', 'primary_new', 'secondary_new', 'review_flags', 'clean']
held = [d for d in rows if d['hold_reason']]; rows = [d for d in rows if not d['hold_reason']]
with open(OUT + 'primary_adds.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=COLS, extrasaction='ignore'); w.writeheader(); [w.writerow(d) for d in rows]
if FLAGS:
    with open(OUT + 'primary_adds_held.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=COLS + ['hold_reason'], extrasaction='ignore'); w.writeheader(); [w.writerow(d) for d in held]
held_ids = {d['protonym_id'] for d in held}
excluded = [e for e in excluded if e['protonym_id'] not in held_ids]
with open(OUT + 'linker_excluded_codes.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=['protonym_id', 'protonym', 'code', 'antweb_type_status', 'reason']); w.writeheader(); [w.writerow(e) for e in excluded]

cc = Counter(d['case'] for d in rows); clean = [d for d in rows if d['clean'] == 'yes']
print(f"primary_adds.csv: {len(rows)} protonyms")
for k, v in sorted(cc.items()): print(f"  {k:16} {v}")
print(f"  clean (no review flag): {len(clean)}")
kinds = Counter()
def flag_kind(fl):
    fl = re.sub(r'AntWeb \w+ vs AntCat material \w+.*', 'material kind conflict', fl)
    fl = re.sub(r'^\S+ is in the (\w+)\'s depository.*', "a syntype in the lectotype's (neotype's) depository: may be it", fl)
    fl = re.sub(r'^replaces AntCat.*', "replaces a code AntCat has (newer registration)", fl)
    fl = re.sub(r"^AntCat's secondary material counts.*", "more secondary specimens than AntCat's material counts", fl)
    fl = re.sub(r"^AntCat's depository line names no collection.*", "AntCat's depository line names no collection", fl)
    fl = re.sub(r"^AntWeb gives no depository.*", "AntWeb gives no depository for a specimen", fl)
    fl = re.sub(r"^\S+ is a (major|minor).*", "a major or minor worker AntCat's material does not name", fl)
    fl = re.sub(r"^moved from replacement name.*", "moved from a replacement name to the name it replaces", fl)
    fl = re.sub(r"^\S+ is a (worker|queen|male), AntCat's secondary.*", "a caste AntCat's secondary material does not name", fl)
    fl = re.sub(r"^secondary field is empty.*", "secondary field is empty (material from the designation)", fl)
    fl = re.sub(r"^AntCat's \w+ depository line has a code.*", "AntCat's depository line has a code that is not an institution", fl)
    return re.sub(r'[:(].*', '', fl).strip()
for d in rows:
    for k in {flag_kind(fl) for fl in d['review_flags'].split('; ') if fl}: kinds[k] += 1
for k, v in kinds.most_common(): print(f"  flag: {k:68} {v} protonyms")
print(f"  material_flag set on {sum(1 for d in rows if d['material_flag'])}")
print(f"  secondary field changed on {sum(1 for d in rows if d['secondary_new'])}")
if FLAGS: print(f"primary_adds_held.csv: {len(held)} protonyms held (no type information by AntCat convention, or to check)")
if moved: print(f"  moved from a replacement name to the name it replaces: {len(moved)} protonyms")
print(f"linker_excluded_codes.csv: {len(excluded)} AntWeb type specimens not added")
print(f"  present_check set on {sum(1 for d in rows if d['present_check'])} (code already in AntCat, written another way or in type notes)")
