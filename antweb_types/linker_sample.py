#!/usr/bin/env python3
"""
linker_sample.py -- a reviewer's sample of the linker's CLEAN rows (build_inserts.py, clean = yes),
drawn across the kinds of change, as one day CSV plus week.json for bolton/review_week.py.

  python3 antweb_types/linker_sample.py --adds OUT/primary_adds.csv --antweb ANTWEB.tsv[.gz]
        --out WEEKDIR --title "..." [--n 30] [--seed 20261207] [--skip-ids FILE] [--minutes 9]
  python3 bolton/review_week.py --spec WEEKDIR/week.json --xlsx WEEK.xlsx

Each row shows the field as it is and as it will read, the codes added with what AntWeb says of
each, and the reviewer answers: Add as drafted / Add with change / Do not add / Unsure.
Pass rule for the bulk write (plan step A7): at least 27 of 30 as drafted and no new kind of fault.

Strata (a row falls in the first that fits):
  remark         a "(perhaps also X)" remark resolved by a specimen in X (from 9 Dec; quota 0 unless --quota names it)
  secondary      a lectotype or neotype record: AntWeb's syntypes go in the secondary field
  lectotype      AntWeb's lectotype or neotype added as "CODE (lectotype)"
  depository     a depository is added to the line
  append         codes appended to an existing specimen line
  line           a specimen line added
--skip-ids: protonym ids not to sample again (one per line; the 30 of the first sample).
--quota "remark:5,secondary:6,...": other quotas (default the five above). --sample N, --history TEXT,
--changes TEXT: the tab name and the workbook's opening lines for a sample after the second (9 Dec).
"""
import argparse, csv, gzip, json, random, re
from collections import Counter, defaultdict
csv.field_size_limit(10**9)

QUOTA = [('secondary', 7), ('lectotype', 3), ('depository', 7), ('append', 6), ('line', 7)]
KIND = {'remark': "depository remark resolved by a specimen", 'secondary': "syntypes to the secondary field (lectotype record)", 'lectotype': "lectotype or neotype code",
        'depository': "specimen line, depository added", 'append': "appended to a specimen line", 'line': "specimen line added"}


def deps(t, which):
    m = re.search(which + r' type depositor(?:y|ies): ([^.]*)', t or '')
    return m.group(1).strip() if m else ''


def stratum(d):
    for now, new in ((d['primary_now'], d['primary_new']), (d['secondary_now'], d['secondary_new'])):
        if new and now.count('perhaps also') > new.count('perhaps also'): return 'remark'
    if d['secondary_new']: return 'secondary'
    if re.search(r'\((?:lectotype|neotype)\)', d['primary_new'].replace(d['primary_now'].rstrip('.'), '')): return 'lectotype'
    if deps(d['primary_new'], 'Primary') != deps(d['primary_now'], 'Primary'): return 'depository'
    return 'append' if d['case'] == 'specimen_append' else 'line'


def changed(now, new):
    """The part of the field that changes: from the first line that differs to the end."""
    if not new: return ''
    i = 0
    while i < min(len(now), len(new)) and now[i] == new[i]: i += 1
    cut = new.rfind('. ', 0, i)
    return new[cut + 2:] if cut >= 0 else new


def short(t, n=600):
    t = (t or '').strip(); return t if len(t) <= n else t[:n - 1] + '…'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--adds', required=True); ap.add_argument('--antweb', required=True)
    ap.add_argument('--out', required=True); ap.add_argument('--title', required=True)
    ap.add_argument('--n', type=int, default=30); ap.add_argument('--seed', type=int, default=20261207)
    ap.add_argument('--skip-ids'); ap.add_argument('--minutes', type=float, default=9)
    ap.add_argument('--data-note', default='')
    ap.add_argument('--quota', default=''); ap.add_argument('--sample', type=int, default=2)
    ap.add_argument('--history', default=''); ap.add_argument('--changes', default='')
    a = ap.parse_args()
    global QUOTA
    if a.quota: QUOTA = [(k, int(v)) for k, v in (x.split(':') for x in a.quota.split(','))]
    if 'line' not in dict(QUOTA): QUOTA.append(('line', 0))

    rows = list(csv.DictReader(open(a.adds, encoding='utf-8')))
    skip = {l.strip() for l in open(a.skip_ids)} if a.skip_ids else set()
    clean = [d for d in rows if d['clean'] == 'yes']
    pool = defaultdict(list)
    for d in clean:
        if d['protonym_id'] not in skip: pool[stratum(d)].append(d)

    op = gzip.open(a.antweb, 'rt', encoding='utf-8', errors='replace', newline='') if a.antweb.endswith('.gz') \
        else open(a.antweb, encoding='utf-8', errors='replace', newline='')
    aw = {}
    with op as f:
        r = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE); H = {h: i for i, h in enumerate(next(r))}
        G = lambda row, k: row[H[k]] if (k in H and len(row) > H[k]) else ''
        for row in r:
            if G(row, 'type_status'): aw[G(row, 'code').upper()] = (G(row, 'type_status'), G(row, 'life_stage') or G(row, 'caste'), G(row, 'ownedby'))

    rnd = random.Random(a.seed); picked = []
    scale = a.n / sum(q for _, q in QUOTA)
    for name, q in QUOTA:
        got = rnd.sample(sorted(pool[name], key=lambda d: d['protonym_id']), min(round(q * scale), len(pool[name])))
        picked += [(name, d) for d in got]
    short_by = a.n - len(picked)              # a thin stratum: fill from the plain lines
    if short_by > 0:
        have = {d['protonym_id'] for _, d in picked}
        rest = [d for d in sorted(pool['line'], key=lambda d: d['protonym_id']) if d['protonym_id'] not in have]
        picked += [('line', d) for d in rnd.sample(rest, min(short_by, len(rest)))]
    picked = picked[:a.n]

    out = []
    for i, (name, d) in enumerate(picked, 1):
        codes = [c.strip() for c in d['specimen_codes'].split(',') if c.strip()]
        said = []
        for c in codes:
            ts, life, own = aw.get(c, ('', '', ''))
            said.append(f"{c}: {ts or '(not in this dump)'}; {life or 'caste not given'}; {own or 'no depository'}")
        out.append(dict(n=f"L{i:02d}", protonym_id=d['protonym_id'], protonym=d['protonym'], kind=KIND[name],
                        now=short(d['primary_now']), new=short(changed(d['primary_now'], d['primary_new'])) or '(no change)',
                        now_sec=short(d['secondary_now']) or '(empty)',
                        new_sec=short(changed(d['secondary_now'], d['secondary_new'])) or '(no change)',
                        antweb='\n'.join(said), url=d['antcat_url'], min=a.minutes))
    cols = ['n', 'protonym_id', 'protonym', 'kind', 'now', 'new', 'now_sec', 'new_sec', 'antweb', 'url', 'min']
    import os
    os.makedirs(a.out, exist_ok=True)
    with open(f'{a.out}/linker_sample.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(out)

    flagged = len(rows) - len(clean)
    spec = {
        'title': a.title,
        'link_note': 'The first column links to the AntCat protonym. The AntWeb column lists each code; open it as antweb.org/specimen/CODE.',
        'intro': [
            (a.history or f"Your first sample (week 3, 11 Nov) found seven faults in how the linker drafts its additions. All seven are fixed. "
            f"This is the second sample: {len(out)} rows, all from the rows the linker now calls clean."),
            f"The linker found AntWeb type specimens for {len(rows):,} protonyms whose AntCat type fields lack the code. "
            f"{len(clean):,} are clean; {flagged:,} are flagged and will not be written without a decision (they come to you later, by kind).",
            "If at least 27 of the 30 are right as drafted, and no new kind of fault shows up, the clean rows are written by AntCatBot "
            "through the staged write. Otherwise we fix and send another sample." + (' ' + a.data_note if a.data_note else '')],
        'assumptions': [
            f"About {a.minutes:g} minutes a row, from your week 3 time (8.5 minutes a linker row).",
            "What changed since the first sample: (1) specimen / specimens and depository / depositories follow the count; "
            "(2) on a lectotype record AntWeb's syntypes go in the secondary field and its lectotype is written CODE (lectotype); "
            "(3) a specimen in a depository AntCat does not list adds that depository, as the code AntCat uses most (BMNH, not NHMUK; MNHU, not ZMHB); "
            "(4) a specimen whose caste AntCat's material does not include is left out; (5) full blocks are never clean; "
            "(6) a newer registration of a code AntCat has is flagged as a replacement; (7) a replacement name's code goes to the name it replaces."
            + (' ' + a.changes if a.changes else ''),
            "Not in the clean rows, so not sampled: material-kind conflicts (AntWeb syntype, AntCat holotype), a holotype in another depository, "
            "depositories that are not AntCat codes, depository remarks no specimen resolves, records still on NGC-style labels, full blocks."],
        'days': [
            dict(tab=f'Linker sample {a.sample}', title=f'{len(out)} clean linker additions', csv=f'{a.out}/linker_sample.csv',
                 what=["Each row is one protonym. \"Will read\" shows the lines that change, as they will read; lines not shown stay as they are.",
                       "Check against the AntCat page and the AntWeb specimens (labels, caste, depository): is the drafted text right as it stands? "
                       "Locality is never taken from AntWeb.",
                       "Add as drafted = write it exactly so. Add with change = say what to change. Do not add = the specimen is not this name's type."],
                 columns=[['n', 'Row', 6], ['protonym', 'Name', 24], ['kind', 'Kind of change', 20], ['now', 'AntCat primary now', 44],
                          ['new', 'Primary will read (changed lines)', 44], ['now_sec', 'AntCat secondary now', 30],
                          ['new_sec', 'Secondary will read (changed lines)', 34], ['antweb', 'AntWeb: code, type status, caste, depository', 44]],
                 inputs=[['Verdict', 14, ['Add as drafted', 'Add with change', 'Do not add', 'Unsure']], ['Note', 34, None]], link='url')]}
    json.dump(spec, open(f'{a.out}/week.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f"clean {len(clean)} of {len(rows)}; pools " + ', '.join(f"{k} {len(pool[k])}" for k, _ in QUOTA)
          + f"; sampled {len(out)}: " + ', '.join(f"{k} {v}" for k, v in Counter(n for n, _ in picked).items()) + f" -> {a.out}/week.json")


if __name__ == '__main__':
    main()
