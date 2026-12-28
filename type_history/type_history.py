#!/usr/bin/env python3
"""Type Material History Register: one cumulative register of every deletion and substantive
change of a type material record in TaxonWorks, with the complete original records behind it.

  type_history.py capture <file>   archive the originals of a batch (before the write), print the receipt
  type_history.py result  <file>   after the write: add the entries, rebuild the workbook
  type_history.py build            rebuild the workbook from the register
  type_history.py verify           check register, original records and checksums
  type_history.py find <code or id>

The register is append-only: an entry is never edited; a correction is a new entry.
The folder is $TYPE_HISTORY_DIR, or the folder above this script when the script is in its tools/.
"""
import csv, datetime, gzip, hashlib, json, os, re, shutil, sys
from zoneinfo import ZoneInfo

csv.field_size_limit(10 ** 9)
HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.environ.get('TYPE_HISTORY_DIR') or os.path.dirname(HERE)
REG = os.path.join(DIR, 'type_material_history_register.tsv')
XLSX = os.path.join(DIR, 'type_material_history.xlsx')
ORIG = os.path.join(DIR, 'original_records')
SUMS = os.path.join(DIR, 'CHECKSUMS.sha256')
COLS = ('entry_id event_date event specimen_code collection_object_id type_material_id type_material_id_after '
        'protonym_id_before protonym_before antcat_id_before kind_before protonym_id_after protonym_after antcat_id_after kind_after '
        'VerbatimTypeStatus_before VerbatimTypeStatus_after assessment_before assessment_after reason evidence decided_by '
        'batch source_files original_record associated_data inferred recorded_on').split()
REVIEW, SERIES, NOT, RECORDED, NONE = ('requires review', 'original type series, role unresolved', 'not type material', 'recorded as type', 'no type status')
PT = ZoneInfo('America/Los_Angeles')
pacific = lambda t: datetime.datetime.fromisoformat(t.replace('Z', '+00:00')).astimezone(PT).date().isoformat()
clean = lambda s: re.sub(r'\s+', ' ', '' if s is None else str(s)).strip()


def assess(verbatim, has_record):
    """The current assessment, read from the VerbatimTypeStatus wording."""
    v = (verbatim or '').strip().lower()
    if v.startswith('type status requires review') or v.startswith('historical type label (requires'):
        return REVIEW
    if v.startswith('original type series'):
        return SERIES
    if v.startswith('historical type label (not'):
        return NOT
    return RECORDED if has_record else (NONE if not v else 'type status in words only')


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def read_reg():
    if not os.path.exists(REG):
        return []
    with open(REG, encoding='utf-8', newline='') as f:
        r = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE, quotechar=None)
        if next(r) != COLS:
            raise SystemExit('register: unexpected columns')
        rows = [dict(zip(COLS, x, strict=True)) for x in r]
    return rows


def append(entries):
    """Add entries at the end; what was there before must stay byte for byte."""
    old = open(REG, 'rb').read() if os.path.exists(REG) else ('\t'.join(COLS) + '\n').encode()
    n = len(read_reg())
    today = datetime.datetime.now(PT).date().isoformat()
    out = []
    for e in entries:
        n += 1
        e = {**{c: '' for c in COLS}, 'recorded_on': today, **e, 'entry_id': f'TMH-{n:06d}'}
        if set(e) != set(COLS):
            raise SystemExit(f'unknown columns {set(e) - set(COLS)}')
        for need in ('event_date', 'event', 'specimen_code', 'collection_object_id', 'reason', 'original_record'):
            if not clean(e[need]):
                raise SystemExit(f'entry without {need}: {e["specimen_code"]} {e["event"]}')
        out.append('\t'.join(clean(e[c]) for c in COLS) + '\n')
    new = old + ''.join(out).encode()
    tmp = REG + '.new'
    with open(tmp, 'wb') as f:
        f.write(new)
    if open(tmp, 'rb').read() != new:
        raise SystemExit('register: write not verified, nothing changed')
    os.replace(tmp, REG)
    assert open(REG, 'rb').read().startswith(old)
    return n


def lines(path):
    op = gzip.open if path.endswith('.gz') else open
    with op(path, 'rt', encoding='utf-8') as f:
        return [json.loads(x) for x in f if x.strip()]


def store(path):
    """Copy a file into original_records/<year>, read it back, never overwrite."""
    d = os.path.join(ORIG, str(datetime.datetime.now(PT).year))
    os.makedirs(d, exist_ok=True)
    out = os.path.join(d, os.path.basename(path))
    if os.path.exists(out):
        if sha(out) != sha(path):
            raise SystemExit(f'{out} exists with other content')
    else:
        shutil.copyfile(path, out)
    if sha(out) != sha(path):
        raise SystemExit('copy not verified')
    return out


def capture(path):
    rec = lines(path)
    bad = []
    for r in rec:
        t = r.get('type_materials')
        if r.get('kind') != 'original' or not r.get('specimen_code') or not r.get('collection_object_id') or t is None or not r.get('object_annotations'):
            bad.append(r.get('specimen_code') or r.get('n'))
        elif r['op']['op'] != 'create' and r['op']['tm'] not in [x['record']['id'] for x in t]:
            bad.append(r['specimen_code'])
        elif any(k not in x for x in t for k in ('record', 'protonym', 'citations', 'notes', 'tags', 'confidences', 'data_attributes')):
            bad.append(r['specimen_code'])
    if bad or not rec:
        raise SystemExit(f'not complete, no receipt: {bad}')
    out = store(path)
    sums()
    receipt = hashlib.sha256(f'archived {sha(out)} {len(rec)}'.encode()).hexdigest()[:16]
    print(f'ARCHIVED {len(rec)} original records: {out}\nreceipt {receipt}')


def attr(s, pred):
    return next((a['value'] for a in s['object_annotations']['data_attributes'] if a['controlled_vocabulary_term_id'] == pred), '')


def tm_state(s, tm):
    return next((x for x in s['type_materials'] if x['record']['id'] == tm), None)


def pname(p):
    # an original combination is cited without the parentheses around the author
    return clean(re.sub('<[^>]+>', '', p.get('cached_original_combination') or p.get('cached') or '') + ' ' + (p.get('cached_author_year') or '').strip('()'))


def result(path, verbatim=3638):
    res = lines(path)
    srcs = {r['original_file_sha256'] for r in res}
    originals = {}
    for root, _, fs in os.walk(ORIG):
        for f in fs:
            p = os.path.join(root, f)
            if f.startswith('tw_type_original_') and sha(p) in srcs:
                originals.update({(sha(p), r['n']): (r, os.path.relpath(p, DIR)) for r in lines(p)})
    out = store(path)
    done = {(e['source_files'], e['collection_object_id'], e['type_material_id'], e['event']) for e in read_reg()}
    entries, nok = [], []
    for r in res:
        if r['result'] != 'ok':
            nok.append((r['specimen_code'], r['result']))
            continue
        o, ofile = originals[(r['original_file_sha256'], r['n'])]
        op, a = r['op'], r['after']
        b, c = tm_state(o, op.get('tm')), tm_state(a, r['type_material_id_after'])
        ev = []
        if op['op'] == 'delete':
            ev.append('type material record deleted')
        elif op['op'] == 'create':
            ev.append('type material record created')
        else:
            if b['record']['protonym_id'] != c['record']['protonym_id']:
                ev.append('protonym changed')
            if b['record']['type_type'] != c['record']['type_type']:
                ev.append('kind of type changed')
        v0, v1 = attr(o, verbatim), attr(a, verbatim)
        s0, s1 = assess(v0, bool(b)), op.get('assessment_after') or assess(v1, bool(c))
        if s0 != s1 and op['op'] not in ('delete', 'create'):
            ev.append('assessment changed')
        if op.get('confidence'):
            ev.append('Confidence level added')
        assoc = {k: v for x in ([b] if b else []) for k, v in x.items() if k not in ('record', 'protonym') and v}
        e = {'event_date': pacific(r['written_at']), 'event': '; '.join(ev) or 'wording changed', 'specimen_code': r['specimen_code'], 'collection_object_id': r['collection_object_id'],
             'type_material_id': op.get('tm') or '', 'type_material_id_after': r['type_material_id_after'] or '',
             'VerbatimTypeStatus_before': v0, 'VerbatimTypeStatus_after': v1, 'assessment_before': s0, 'assessment_after': s1,
             'reason': op['reason'], 'evidence': op.get('evidence', ''), 'decided_by': op.get('decided_by', ''), 'batch': r['batch'],
             'source_files': os.path.relpath(out, DIR), 'original_record': f'{ofile} line {[k[1] for k in sorted(k for k in originals if k[0] == r["original_file_sha256"])].index(r["n"]) + 1}',
             'associated_data': json.dumps(assoc, ensure_ascii=False) if assoc else 'none on the type material record'}
        for x, k in ((b, 'before'), (c, 'after')):
            if x:
                e.update({f'protonym_id_{k}': x['record']['protonym_id'], f'protonym_{k}': pname(x['protonym']), f'kind_{k}': x['record']['type_type'], f'antcat_id_{k}': op.get('antcat_id', '')})
        if (e['source_files'], str(e['collection_object_id']), str(e['type_material_id']), e['event']) not in done:
            entries.append(e)
    n = append(entries) if entries else len(read_reg())
    print(f'{len(entries)} entries added, {n} in the register; not written in TaxonWorks: {len(nok)}')
    for x in nok:
        print('  ', *x)
    build()


def review_list(rows):
    """One row per specimen whose latest assessment is 'requires review', whether or not its record still exists."""
    last, deleted, there, marked = {}, {}, {}, set()
    for r in rows:
        k = r['collection_object_id']
        t = there.setdefault(k, set())
        t.discard(r['type_material_id'])
        if r['type_material_id_after']:
            t.add(r['type_material_id_after'])
        if r['event'].startswith('type material record deleted'):
            deleted[k] = r
        if 'Confidence level added' in r['event']:
            marked.add(k)
        last[k] = r
    out = []
    for k, r in last.items():
        if not r["assessment_after"].endswith(REVIEW):  # an operation may write "type status requires review"
            continue
        d = deleted.get(k) if not there[k] else None
        s = d or r
        side = 'before' if d else 'after'
        why = next((x for x in reversed(rows) if x['collection_object_id'] == k and 'Confidence level added' not in x['event']), r) if not d else d
        out.append([r['specimen_code'], s[f'protonym_{side}'], s[f'kind_{side}'], 'deleted, kept in this register' if d else 'in TaxonWorks',
                    'yes' if k in marked and not d else 'no', s['type_material_id' if d else 'type_material_id_after'], s[f'protonym_id_{side}'], s[f'antcat_id_{side}'], k, r['VerbatimTypeStatus_after'], why['reason'], why['evidence'], r['entry_id']])
    return sorted(out, key=lambda x: (x[1], x[0]))


def build():
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    rows = read_reg()
    wb = Workbook()
    def sheet(ws, head, data, widths, start=1):
        for i, h in enumerate(head, 1):
            c = ws.cell(start, i, h)
            c.font, c.fill, c.alignment = Font(bold=True), PatternFill('solid', fgColor='DDDDDD'), Alignment(wrap_text=True, vertical='top')
        for r in data:
            ws.append([int(x) if isinstance(x, str) and x.isdigit() and len(x) < 12 else x for x in r])
        for i in range(1, len(head) + 1):
            ws.column_dimensions[get_column_letter(i)].width = widths.get(head[i - 1], 16)
        ws.freeze_panes = ws.cell(start + 1, 2)
        ws.auto_filter.ref = f'A{start}:{get_column_letter(len(head))}{start + len(data)}'
    rl = review_list(rows)
    ws = wb.active
    ws.title = 'Read me'
    ev = {}
    for r in rows:
        ev[r['event']] = ev.get(r['event'], 0) + 1
    info = [['Type Material History Register'], ['Made by type_history.py from type_material_history_register.tsv. Do not edit this workbook: it is written again after every batch.'], [],
            ['Sheet', 'What it holds'], ['History', 'Every deletion and substantive change, one row each, oldest first; a specimen can have several rows'],
            ['Requires review', 'One row per specimen whose type status requires review, with or without a record in TaxonWorks'], [],
            ['Entries', len(rows)], ['Specimens', len({r['collection_object_id'] for r in rows})], ['Specimens that require review', len(rl)],
            ['  record still in TaxonWorks', sum(x[3] == 'in TaxonWorks' for x in rl)], ['  record deleted, kept here', sum(x[3] != 'in TaxonWorks' for x in rl)], [], ['Event', 'Entries']]
    for x in info + [[k, v] for k, v in sorted(ev.items(), key=lambda t: -t[1])]:
        ws.append(x)
    ws['A1'].font = Font(bold=True, size=14)
    ws.column_dimensions['A'].width, ws.column_dimensions['B'].width = 60, 90
    w = {'specimen_code': 20, 'protonym_before': 44, 'protonym_after': 44, 'VerbatimTypeStatus_before': 44, 'VerbatimTypeStatus_after': 44, 'reason': 60, 'evidence': 50, 'event': 30, 'assessment_after': 24,
         'Specimen': 20, 'Name': 48, 'Status text': 50, 'Reason': 70, 'Evidence': 50, 'Record': 26}
    order = 'specimen_code event_date event protonym_before kind_before protonym_after kind_after assessment_before assessment_after reason evidence'.split()
    order += [c for c in COLS if c not in order]
    sheet(wb.create_sheet('History'), order, [[r[c] for c in order] for r in rows], w)
    sheet(wb.create_sheet('Requires review'), ['Specimen', 'Name', 'Kind of type', 'Record', 'Confidence level set', 'Type material id', 'TaxonWorks protonym id', 'AntCat protonym', 'Collection object id', 'Status text', 'Reason', 'Evidence', 'Latest entry'], rl, w)
    tmp = XLSX + '.new.xlsx'
    wb.save(tmp)
    os.replace(tmp, XLSX)
    sums()
    print(f'workbook: {len(rows)} entries, {len(rl)} specimens require review')


def sums():
    with open(SUMS + '.new', 'w') as o:
        for root, ds, fs in os.walk(DIR):
            ds.sort()
            for f in sorted(fs):
                p = os.path.join(root, f)
                if not f.startswith(('.', 'CHECKSUMS', '~$')) and '__pycache__' not in p:
                    o.write(f'{sha(p)}  {os.path.relpath(p, DIR)}\n')
    os.replace(SUMS + '.new', SUMS)


def verify():
    bad = []
    rows = read_reg()
    for i, r in enumerate(rows, 1):
        if r['entry_id'] != f'TMH-{i:06d}':
            bad.append(f'entry {i}: id {r["entry_id"]}')
    refs = {r['original_record'].split(' ')[0] for r in rows}
    have = {}
    for p in refs:
        f = os.path.join(DIR, p)
        if not os.path.exists(f):
            bad.append('missing file ' + p)
            continue
        have[p] = {(str(x['collection_object_id'])) for x in lines(f)}
    for r in rows:
        if r['collection_object_id'] not in have.get(r['original_record'].split(' ')[0], ()):
            bad.append(f'{r["entry_id"]}: no original record')
    for l in open(SUMS):
        h, p = l.rstrip('\n').split('  ', 1)
        f = os.path.join(DIR, p)
        if not os.path.exists(f) or sha(f) != h:
            bad.append('checksum ' + p)
    print(f'{len(rows)} entries, {len(refs)} files of original records: ' + ('OK' if not bad else f'{len(bad)} PROBLEMS'))
    for b in bad[:20]:
        print('  ', b)
    return not bad


def find(q):
    for r in read_reg():
        if q.upper() in (r['specimen_code'].upper(), r['collection_object_id'], r['type_material_id'], r['protonym_id_before'], r['antcat_id_before']):
            print('\n'.join(f'{k}: {v}' for k, v in r.items() if v) + '\n')


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['capture'] and len(a) == 2: capture(a[1])
    elif a[:1] == ['result'] and len(a) == 2: result(a[1])
    elif a == ['build']: build()
    elif a == ['verify']: sys.exit(not verify())
    elif a[:1] == ['find'] and len(a) == 2: find(a[1])
    else: sys.exit(__doc__)
