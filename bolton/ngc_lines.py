#!/usr/bin/env python3
"""
ngc_lines.py -- read one species-group entry of Bolton's NGC (a block from parse_bolton.py's
bolton_species_blocks.jsonl) as lines with a kind, a target name and citations.

Used by diff_editions.py (what changed between two NGC editions) and by the per-kind comparison with AntCat's
stored history. No file is read or written here.

  lines(block_text) -> [Line(kind, target, cites, text)]
    kind    one of KINDS below; 'header' for the first line
    target  the other name the line is about ("ferox" in "Junior synonym of ferox: ..."), '' when none
    cites   [Cite(author, year, pages, note, raw)] for lines that carry citations
    text    the line as printed

Bolton writes "Combination in A: ...;" and continues on the next line with a lower-case "combination in B: ...":
each is its own line here, with the same kind.
"""
import re, unicodedata
from collections import namedtuple

Line = namedtuple('Line', 'kind target cites text')
Cite = namedtuple('Cite', 'author year pages note raw')

REGIONS = 'Oriental|Malesian|Palaearctic|Nearctic|Neotropical|Austral|Afrotropical|Malagasy|Oceanian|Oceania'
# (kind, regex on the start of the line; group "t" = target when present). First match wins.
RULES = [
    ('type',                 r'Type-(?:material|localit(?:y|ies)|depositor(?:y|ies))\b'),
    ('distribution',         r'(?:Distribution\b|Current subspecies\b|(?:' + REGIONS + r'):)'),
    ('note',                 r'\[Notes?\b'),
    ('status_as_species',    r'Status as\s+species\s*:'),
    ('combination_error',    r'\[Combination in (?P<t>[^:]+):'),
    ('combination_in',       r'Combination(?: \(provisional\))? in (?P<t>[^:]+):'),
    ('subspecies_of',        r'(?:Currently )?Subspecies of (?P<t>[^:]+):'),
    ('junior_synonym_of',    r'(?:Junior synonym|Provisional junior synonym) of (?P<t>[^:]+):'),
    # "Synonym of X": authors treated X as the senior name although this name has priority; AntCat records it as
    # "Senior synonym of X" with a note, so it is compared against both directions
    ('synonym_of',           r'(?:Synonym|Nomen oblitum, synonym) of (?P<t>[^:]+):'),
    ('senior_synonym_of',    r'Senior synony[mn] of (?P<t>[^:]+):'),
    ('unavailable_infrasub', r'(?:As|Declared as) unavailable \(infrasubspecific\) name\s*:'),
    ('misspelling',          r'\[Misspelled as (?P<t>.+?) by '),
    ('first_available_use',  r'\[First available use of '),
    ('also_described',       r'\[Also (?:described|cited|noted) as '),
    ('material_referred',    r'Material (?:referred to (?P<t>.+?) by |of .{1,120}? referred here)'),
    ('unnecessary_replacement', r'\[?Unnecessary (?:\(second\) )?replacement name for '),
    ('replacement_name_for', r'\[?(?:Unavailable (?:\(infrasubspecific\) )?)?[Rr]eplacement name (?:\([^)]*\) )?for '),
    ('replacement_name',     r'Replacement name\s*:'),
    ('homonym',              r'\[(?:Unresolved )?[Jj]unior (?:primary|secondary) homonym of '),
    ('emendation',           r'\[(?:Justified|Unjustified) emendation of '),
    ('unavailable_name',     r'\[Unavailable name\b'),
    ('unidentifiable',       r'(?:Unidentifiable|Incertae sedis|Nomen dubium|Nomen oblitum|Excluded from|Subgenus indeterminate|Unplaced)\b'),
]
RULES = [(k, re.compile(rx, re.I if k in ('combination_in', 'unidentifiable', 'subspecies_of') else 0)) for k, rx in RULES]
KINDS = ['header'] + [k for k, _ in RULES] + ['forms', 'see_under', 'nomen_nudum', 'other']
# kinds whose text after the label is a list of citations
CITED = {'status_as_species', 'combination_in', 'subspecies_of', 'junior_synonym_of', 'senior_synonym_of', 'synonym_of',
         'unavailable_infrasub', 'unidentifiable', 'forms', 'material_referred', 'misspelling'}

CITE = re.compile(r"^\s*(?:by\s+)?(?P<a>(?:(?:von|van|de|del|da|di|du|le|la|den|der)\s+)*[A-ZÀ-ÞŁŠŽČĐ][^\d:;]*?),?\s+(?:in\s+[^\d;]*?\s)?(?P<y>1[6789]\d\d|20\d\d)(?P<s>[a-z]?)\s*:?\s*(?P<p>[^(;\[]*)(?P<n>.*)$")


# a form-description line names castes in brackets: "(w.)", "(q.m.)", "(ergatoid q.)", "(l.)", "(k.)"
CASTES = re.compile(r'\((?:[^()]*\b)?(?:w|q|m|s|l|k|eq|em|ew|gyne|gynandromorph|ergatoid|larva|pupa|karyotype)\b\.?[^()]*\)')


def fold(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', ' ', s.lower()).strip()


def cites(text):
    """'Emery, 1911d: 36; Wheeler, W.M. 1923e: 189.' -> [Cite, Cite]; pieces without an author and year are kept raw"""
    out = []
    for piece in re.split(r';', text):
        piece = piece.strip().rstrip('.').strip()
        if not piece:
            continue
        m = CITE.match(piece)
        if m:
            out.append(Cite(m['a'].strip(), m['y'] + m['s'], m['p'].strip().rstrip(',').strip(), m['n'].strip(), piece))
        else:
            out.append(Cite('', '', '', '', piece))
    return out


def classify(text):
    text = re.sub(r'[ \u00a0]{2,}', ' ', text)
    for kind, rx in RULES:
        m = rx.match(text)
        if m:
            t = (m.groupdict().get('t') or '').strip()
            return kind, t, text[m.end():]
    if re.search(r'[;:,] (?:misspelling, )?see under ', text[:160]):
        return 'see_under', '', ''
    if text.startswith('[') and 'omen nudum' in text:
        return 'nomen_nudum', '', ''
    if re.match(r"^[A-ZÀ-ÞŁŠŽČĐ][\w'’\-\.]+", text) and re.search(r'\b(1[6789]\d\d|20\d\d)[a-z]?\s*:', text[:160]):
        return 'forms', '', text
    return 'other', '', ''


def lines(block_text):
    out = []
    for i, t in enumerate((block_text or '').split('\n')):
        t = t.strip()
        if not t:
            continue
        if i == 0:
            out.append(Line('header', '', [], t)); continue
        kind, target, rest = classify(t)
        if kind == 'forms' and not CASTES.search(t) and out and out[-1].kind in CITED and out[-1].kind != 'forms':
            kind, target = out[-1].kind, out[-1].target      # a citation list that Bolton continued in a new paragraph
        if kind == 'unidentifiable' and ':' in rest:      # "Unidentifiable taxon; incertae sedis in X: Author, year: page"
            m = re.search(r':\s+(?=(?:[a-z]+ )*[A-ZÀ-Þ][^:]*\b(?:1[6789]|20)\d\d)', rest)
            rest = rest[m.end():] if m else rest
        out.append(Line(kind, target, cites(rest) if kind in CITED else [], t))
    return out


if __name__ == '__main__':
    demo = ("panamensis. Odontomachus affinis r. panamensis Forel, 1899c: 19 (w.q.m.) PANAMA.\n"
            "Type-material: syntype workers.\n"
            "Subspecies of affinis: Emery, 1911d: 113; Wheeler, W.M. 1923a: 3.\n"
            "Status as species: Kempf, 1972a: 7, 172; França, Fernandes, et al. 2024: 133 (redescription).\n"
            "Senior synonym of mayi: França, Fernandes, et al. 2024: 133.\n"
            "Combination in Myrmecia: Fabricius, 1804: 425;\ncombination in Odontomachus: Latreille, 1804: 179.\n"
            "[Misspelled as haematodes by Smith, F. 1858b: 76.]\nDistribution: Neotropical: Panama.")
    L = lines(demo)
    assert [l.kind for l in L] == ['header', 'type', 'subspecies_of', 'status_as_species', 'senior_synonym_of',
                                   'combination_in', 'combination_in', 'misspelling', 'distribution'], [l.kind for l in L]
    assert L[2].target == 'affinis' and [(c.author, c.year, c.pages) for c in L[2].cites] == \
        [('Emery', '1911d', '113'), ('Wheeler, W.M.', '1923a', '3')]
    assert L[3].cites[1] == Cite('França, Fernandes, et al.', '2024', '133', '(redescription)',
                                 'França, Fernandes, et al. 2024: 133 (redescription)'), L[3].cites[1]
    assert L[6].target == 'Odontomachus' and L[7].target == 'haematodes'
    # a double space in a label, and "Material of X referred here", are their own kinds, not a continuation
    M = lines("x. A x B, 1900: 1 (w.) Y.\nSubspecies of a: Forel, 1912: 1.\nStatus as  species: Kempf, 1972a: 7.\n"
              "Material of ferganensis referred here by Emery, 1925b: 101.")
    assert [l.kind for l in M] == ['header', 'subspecies_of', 'status_as_species', 'material_referred'], [l.kind for l in M]
    print('ngc_lines selftest ok')
