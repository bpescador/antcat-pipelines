#!/usr/bin/env python3
"""
history_question_sheet.py -- NGC question sheets for the reviewer, one row per history LINE (a protonym, a kind of
statement, the other name), not per citation. READ ONLY: day CSVs and week.json for bolton/review_week.py.

  python3 bolton/history_question_sheet.py --compare history_compare_all.tsv --antcat PREFIX --out DIR \
      --title "NGC against AntCat, sheet 1" [--kinds conflict,other_name] [--per-day 15] [--minutes 9]
  python3 bolton/review_week.py --spec DIR/week.json --xlsx SHEET.xlsx

Kinds of question (from bolton/compare_history.py):
  conflict     the NGC cites a paper and page for one status (species, subspecies, junior synonym) and AntCat cites
               the same paper and page for another
  other_name   the NGC and AntCat cite the same paper and page for the same kind of statement, about different names
  new_line     the NGC has a statement AntCat lacks altogether (no line of that kind for that other name)
Each row shows the NGC's line as printed and every AntCat line of the same kinds on that protonym, so the reviewer can
answer without opening the catalogue: NGC right, AntCat right, Both (two statements, both valid), Unsure.
"""
import argparse, csv, json, os, re
from collections import OrderedDict, defaultdict

csv.field_size_limit(10**9)
LABEL = {'StatusAsSpecies': 'Status as species', 'SubspeciesOf': 'Subspecies of', 'JuniorSynonymOf': 'Junior synonym of',
         'SeniorSynonymOf': 'Senior synonym of', 'CombinationIn': 'Combination in',
         'UnavailableInfrasubspecificName': 'As unavailable (infrasubspecific) name',
         'DeclaredUnavailableInfrasubspecificName': 'Declared as unavailable (infrasubspecific) name',
         'FormDescriptions': 'Form descriptions', 'MisspelledAs': 'Misspelled as',
         'MaterialReferredTo': 'Material referred to', 'IncertaeSedisIn': 'Incertae sedis in'}
SHOW = {'status_as_species': ['StatusAsSpecies', 'SubspeciesOf', 'JuniorSynonymOf'],
        'subspecies_of': ['SubspeciesOf', 'StatusAsSpecies', 'JuniorSynonymOf'],
        'junior_synonym_of': ['JuniorSynonymOf', 'SubspeciesOf', 'StatusAsSpecies', 'SeniorSynonymOf'],
        'senior_synonym_of': ['SeniorSynonymOf', 'JuniorSynonymOf'], 'synonym_of': ['SeniorSynonymOf', 'JuniorSynonymOf'],
        'combination_in': ['CombinationIn'], 'forms': ['FormDescriptions'],
        'unavailable_infrasub': ['UnavailableInfrasubspecificName', 'DeclaredUnavailableInfrasubspecificName'],
        'misspelling': ['MisspelledAs'], 'material_referred': ['MaterialReferredTo', 'MaterialOfUnavailableNameReferredHere'],
        'unidentifiable': ['IncertaeSedisIn', 'UnplacedUnidentifiableTaxon', 'SubgenusIndeterminate']}


def rd(path):
    return list(csv.DictReader(open(path, encoding='utf-8'), delimiter='\t', quoting=csv.QUOTE_NONE))


def main():
    ap = argparse.ArgumentParser()
    for k in ('compare', 'antcat', 'out', 'title'):
        ap.add_argument('--' + k, required=True)
    ap.add_argument('--kinds', default='conflict,other_name')
    ap.add_argument('--per-day', type=int, default=15)
    ap.add_argument('--minutes', type=float, default=9)
    ap.add_argument('--skip', type=int, default=0, help='statements already sent in earlier sheets')
    ap.add_argument('--take', type=int, default=0, help='statements in this sheet (0 = all the rest)')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    R = {r['id']: r for r in rd(a.antcat + '_references.tsv')}
    P = {p['id']: p for p in rd(a.antcat + '_protonyms.tsv')}
    T = {t['id']: t for t in rd(a.antcat + '_taxa.tsv')}
    items = defaultdict(list)
    for h in rd(a.antcat + '_history_items.tsv'):
        items[h['protonym_id']].append(h)

    def other(h):
        if h['object_protonym_id']: return P.get(h['object_protonym_id'], {}).get('name', '')
        if h['object_taxon_id']: return T.get(h['object_taxon_id'], {}).get('name', '')
        return re.sub(r'</?i>', '', h['text_value'] or '')

    def antcat_lines(pid, types):
        """AntCat's lines of these types on the protonym, as the catalogue prints them (plain text)"""
        g = OrderedDict()
        for h in items.get(pid, []):
            if h['type'] in types:
                g.setdefault((h['type'], other(h)), []).append(
                    f"{re.sub(r'</?i>', '', R.get(h['reference_id'], {}).get('key', '?'))}: {h['pages']}")
        return '\n'.join(f"{LABEL.get(t, t)}{' ' + o if o else ''}: {'; '.join(c)}." for (t, o), c in g.items()) or '(none)'

    want = set(a.kinds.split(','))
    rows = csv.DictReader(open(a.compare, encoding='utf-8'), delimiter='\t')
    lines = OrderedDict()
    for r in rows:
        if r['action'].startswith('add citation') and r['elsewhere']:
            k = ('conflict', r['protonym_id'], r['kind'], r['target'])
        elif r['result'] in ('under another name', 'line missing'):
            k = ('line', r['protonym_id'], r['kind'], r['target'])       # sorted into other_name or new_line below
        else:
            continue
        e = lines.setdefault(k, dict(r, q=k[0], cites=[], has=[], names=[]))
        e['cites'].append(r['citation'])
        if r['result'] == 'under another name': e['names'].append(r['antcat_has'].split(':')[0])
        if r['antcat_has'] and r['antcat_has'] not in e['has']: e['has'].append(r['antcat_has'])
        if r['elsewhere'] and r['elsewhere'] not in e['has']: e['has'].append(r['elsewhere'])
    # A line whose citations AntCat gives (same paper and page) under ONE other name is a "different name" question.
    # A stray shared page (one page listing several synonyms) is not: that line is simply not in AntCat.
    from collections import Counter
    for k, e in list(lines.items()):
        if e['q'] != 'line':
            continue
        top = Counter(e['names']).most_common(1)
        n = len(e['cites'])
        if top and top[0][1] >= 0.6 * n and (top[0][1] >= 2 or n == 1):
            e['q'], e['one_name'] = 'other_name', top[0][0]
        else:
            e['q'] = 'new_line'
    lines = OrderedDict(((e['q'],) + k[1:], e) for k, e in lines.items() if e['q'] in want)
    out = []
    for (q, pid, kind, target), e in lines.items():
        say = {'conflict': f"The NGC cites {'; '.join(e['cites'])} under this status. AntCat cites the same paper and page as: {'; '.join(e['has'])}.",
               'other_name': f"The NGC gives this statement for \"{target}\" ({len(e['cites'])} citations). AntCat has the same papers and pages for \"{e.get('one_name', '')}\" and no line for \"{target}\". Same name under two spellings, or two names?",
               'new_line': f"AntCat has no such line. NGC citations: {'; '.join(e['cites'][:8])}{' ...' if len(e['cites']) > 8 else ''}."}[q]
        out.append(dict(ref=e['antcat_protonym'], pid=pid, q={'conflict': 'Different status', 'other_name': 'Different name', 'new_line': 'Line not in AntCat'}[q],
                        genus=e['genus'], ngc_entry=e['ngc_entry'], ngc_line=e['ngc_line'], antcat=antcat_lines(pid, SHOW[kind]),
                        question=say, url=f'https://antcat.org/protonyms/{pid}', n=len(e['cites'])))
    order = {'Different status': 0, 'Different name': 1, 'Line not in AntCat': 2}
    out.sort(key=lambda r: (order[r['q']], r['genus'], r['ref']))
    total = len(out)
    out = out[a.skip:a.skip + a.take] if a.take else out[a.skip:]
    cols = ['ref', 'pid', 'q', 'genus', 'ngc_entry', 'ngc_line', 'antcat', 'question', 'url', 'n']
    days = [out[i:i + a.per_day] for i in range(0, len(out), a.per_day)]
    spec = {'title': a.title,
            'link_note': 'The first column links to the AntCat protonym.',
            'intro': ["Bolton's June 2026 catalogue (NGC) was compared with AntCat's history line by line. About 200,000 NGC citations "
                      "are already in AntCat; plain additions are made by script. These rows are the ones where the two "
                      "catalogues say different things, so a person has to decide.",
                      "Each row is one statement about one name. You see the NGC's line as printed and AntCat's lines of the same "
                      "kinds on that name. Answer NGC right (AntCat should change), AntCat right (a slip in the NGC), Both (two "
                      "different statements, both valid: AntCat should add the NGC's), or Unsure, with a short note and the source.",
                      "Answers only: we make the AntCat changes by script from your answers."],
            'assumptions': [f"We guess about {a.minutes:g} minutes a row; please fill in your actual time."],
            'days': []}
    for i, d in enumerate(days, 1):
        p = f'{a.out}/day{i}.csv'
        with open(p, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(d)
        spec['days'].append(dict(tab=f'Day {i}', title=f'NGC against AntCat, {len(d)} statements', csv=p, minutes_per_row=a.minutes,
                                 what=["Different status: the same paper and page, cited for species status in one catalogue and for "
                                       "subspecies or synonym in the other. Different name: the same papers and pages, cited for two "
                                       "different names (often only a spelling slip in the NGC: answer AntCat right). Line not in "
                                       "AntCat: the NGC has a statement AntCat lacks; is it right, and should AntCat add it?"],
                                 columns=[['ref', 'AntCat protonym', 30], ['q', 'Kind of difference', 14], ['ngc_entry', 'NGC entry', 30],
                                          ['ngc_line', 'NGC line', 50], ['antcat', 'AntCat lines', 60], ['question', 'The difference', 46]],
                                 inputs=[['Answer', 13, ['NGC right', 'AntCat right', 'Both', 'Unsure']], ['Note (what is right, with the source)', 40, None]],
                                 link='url'))
    json.dump(spec, open(f'{a.out}/week.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f"{total} statements in all; this sheet {a.skip + 1} to {a.skip + len(out)};", f"{len(out)} statements in {len(days)} days:", dict(Counter(r['q'] for r in out)))


if __name__ == '__main__':
    main()
