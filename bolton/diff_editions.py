#!/usr/bin/env python3
"""
diff_editions.py -- what changed between two editions of Bolton's NGC, species-group entries. READ ONLY.

Why (Brian, 6 Dec 2026): Bradley was finding Barry's recent changes by reading the old and new catalogues side by
side in Word (he had reached Odontomachus). This lists them by script: every history line or citation that is in
the new edition and not in the old one, so only Barry's changes need checking against AntCat.

  python3 bolton/diff_editions.py OLD/bolton_species_blocks.jsonl NEW/bolton_species_blocks.jsonl OUTDIR

Entries are paired on original combination + first author + year (and current genus when that pairs more than one).
Outputs:
  edition_changes.tsv   one row per change: genus, entry, change, kind, target, citation, old text, new text
      change = new entry | entry gone | new line | line gone | citation added | citation gone | text changed
      (text changed is used for type, distribution and note lines, which carry no citation list)
  edition_summary.txt   counts by change and kind
"""
import csv, json, os, sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ngc_lines import lines, fold, CITED

TEXT_KINDS = {'type', 'distribution', 'note', 'other', 'nomen_nudum', 'see_under', 'homonym', 'first_available_use',
              'also_described', 'replacement_name', 'replacement_name_for', 'unnecessary_replacement', 'emendation',
              'unavailable_name', 'combination_error'}


def load(path):
    return [json.loads(l) for l in open(path, encoding='utf-8') if l.strip()]


def key(b):
    return (fold(b['original_combination']), fold(b['author']), b['year'])


def pair(old, new):
    """[(old block or None, new block or None)]; a key shared by several entries is paired by current genus,
    then by order"""
    O, N = defaultdict(list), defaultdict(list)
    for b in old: O[key(b)].append(b)
    for b in new: N[key(b)].append(b)
    out = []
    for k in list(dict.fromkeys(list(N) + list(O))):
        o, n = list(O.get(k, [])), list(N.get(k, []))
        for b in list(n):
            m = next((x for x in o if x['genus'] == b['genus']), None)
            if m is not None:
                out.append((m, b)); o.remove(m); n.remove(b)
        while o and n:
            out.append((o.pop(0), n.pop(0)))
        out += [(x, None) for x in o] + [(None, x) for x in n]
    return out


def ckey(c):
    return (fold(c.author), c.year, fold(c.pages)) if c.author else ('', '', fold(c.raw))


def index(block):
    """{(kind, target): {'cites': {ckey: Cite}, 'texts': [text]}}"""
    d = defaultdict(lambda: {'cites': {}, 'texts': []})
    for l in lines(block['block_text']):
        e = d[(l.kind, fold(l.target))]
        e['texts'].append(l.text)
        for c in l.cites:
            e['cites'][ckey(c)] = c
    return d


def main():
    old, new, out = load(sys.argv[1]), load(sys.argv[2]), sys.argv[3]
    os.makedirs(out, exist_ok=True)
    rows = []

    def add(b, change, kind='', target='', cite='', old_t='', new_t=''):
        rows.append(dict(genus=b['genus'], entry=f"{b['original_combination']} {b['author']}, {b['year']}", epithet=b['epithet'],
                         change=change, kind=kind, target=target, citation=cite, old_text=old_t, new_text=new_t))

    for o, n in pair(old, new):
        if o is None:
            add(n, 'new entry', new_t=n['block_text'].replace('\n', ' | ')); continue
        if n is None:
            add(o, 'entry gone', old_t=o['block_text'].split('\n')[0]); continue
        if o['block_text'] == n['block_text'] and o['genus'] == n['genus']:
            continue
        if o['genus'] != n['genus']:
            add(n, 'moved', 'genus', n['genus'], old_t=o['genus'], new_t=n['genus'])
        io, in_ = index(o), index(n)
        for k in list(dict.fromkeys(list(in_) + list(io))):
            kind, target = k
            eo, en = io.get(k), in_.get(k)
            if eo is None:
                add(n, 'new line', kind, target, new_t=' | '.join(en['texts'])); continue
            if en is None:
                add(n, 'line gone', kind, target, old_t=' | '.join(eo['texts'])); continue
            if kind in CITED:
                for ck, c in en['cites'].items():
                    if ck not in eo['cites']:
                        add(n, 'citation added', kind, target, c.raw, new_t=' | '.join(en['texts']))
                for ck, c in eo['cites'].items():
                    if ck not in en['cites']:
                        add(n, 'citation gone', kind, target, c.raw, old_t=' | '.join(eo['texts']))
            elif [fold(t) for t in eo['texts']] != [fold(t) for t in en['texts']]:
                add(n, 'text changed', kind, target, old_t=' | '.join(eo['texts']), new_t=' | '.join(en['texts']))
    cols = ['genus', 'epithet', 'entry', 'change', 'kind', 'target', 'citation', 'old_text', 'new_text']
    rows.sort(key=lambda r: (r['genus'], r['epithet'], r['change'], r['kind']))
    with open(f'{out}/edition_changes.tsv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter='\t'); w.writeheader(); w.writerows(rows)
    c = Counter((r['change'], r['kind']) for r in rows)
    with open(f'{out}/edition_summary.txt', 'w', encoding='utf-8') as f:
        f.write(f"old {len(old)} entries, new {len(new)} entries; {len(rows)} changes on "
                f"{len({(r['genus'], r['entry']) for r in rows})} entries\n")
        for (ch, k), v in sorted(c.items(), key=lambda x: (x[0][0], -x[1])):
            f.write(f"{v:7d}  {ch:15s} {k}\n")
    print(open(f'{out}/edition_summary.txt').read())


if __name__ == '__main__':
    main()
