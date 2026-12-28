#!/usr/bin/env python3
"""The archive side on made-up records: a receipt only for complete originals, append-only register,
two decisions = two entries, the review list, and a deleted relationship readable from the archive."""
import contextlib, io, json, os, sys, tempfile

d = tempfile.mkdtemp()
os.environ['TYPE_HISTORY_DIR'] = d
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import type_history as th
th.build = th.sums  # the workbook needs openpyxl; not tested here


def snap(tm, kind='syntype', words='syntype of Aus bus', conf=()):
    rec = [] if tm is None else [{'record': {'id': tm, 'protonym_id': 7, 'type_type': kind}, 'protonym': {'cached_original_combination': '<i>Aus bus</i>', 'cached_author_year': '(Mayr, 1862)'},
                                  'citations': [], 'notes': [{'text': 'n'}], 'tags': [], 'confidences': list(conf), 'data_attributes': []}]
    return {'specimen_code': 'X1', 'collection_object_id': 5, 'object_annotations': {'data_attributes': [{'controlled_vocabulary_term_id': 3638, 'value': words}] if words else []}, 'type_materials': rec}


def put(name, rows):
    p = os.path.join(tempfile.mkdtemp(), name)
    with open(p, 'w') as f:
        f.write(''.join(json.dumps(r) + '\n' for r in rows))
    return p


def batch(name, op, before, after):
    o = put(f'tw_type_original_{name}.jsonl', [{'n': 0, 'kind': 'original', 'batch': name, 'op': op, **before}])
    th.capture(o)
    r = {'n': 0, 'kind': 'result', 'batch': name, 'original_file_sha256': th.sha(o), 'op': op, 'specimen_code': 'X1', 'collection_object_id': 5, 'result': 'ok',
         'type_material_id_after': after['type_materials'][0]['record']['id'] if after['type_materials'] else None, 'after': after, 'written_at': '2026-12-28T05:00:00Z'}
    th.result(put(f'tw_type_result_{name}.jsonl', [r]))


W = 'type status requires review: Aus bus'
with contextlib.redirect_stdout(io.StringIO()):
    batch('a', {'op': 'annotate', 'tm': 1, 'confidence': 9, 'reason': 'r1'}, snap(1, words=W), snap(1, words=W, conf=[{'confidence_level_id': 9}]))
    assert th.review_list(th.read_reg())[0][3:5] == ['in TaxonWorks', 'yes']
    with open(th.REG, 'rb') as f:
        first = f.read()
    batch('b', {'op': 'delete', 'tm': 1, 'reason': 'r2'}, snap(1, words=W), snap(None, words=W))
    rows = th.read_reg()
    with open(th.REG, 'rb') as f:
        assert f.read().startswith(first) and len(rows) == 2
    e = rows[1]
    assert (e['event'], e['event_date'], e['protonym_before'], e['protonym_id_before'], e['kind_before']) == ('type material record deleted', '2026-12-27', 'Aus bus Mayr, 1862', '7', 'syntype'), e
    assert '"notes"' in e['associated_data'] and th.review_list(rows)[0][3] == 'deleted, kept in this register'
    assert th.verify()
    name, _, line = e['original_record'].split(' ')
    assert th.lines(os.path.join(d, name))[int(line) - 1]['type_materials'][0]['record'] == {'id': 1, 'protonym_id': 7, 'type_type': 'syntype'}
    broken = snap(1)
    del broken['type_materials'][0]['citations']
    try:
        th.capture(put('tw_type_original_c.jsonl', [{'n': 0, 'kind': 'original', 'op': {'op': 'delete', 'tm': 1}, **broken}]))
    except SystemExit:
        pass
    else:
        raise AssertionError('receipt for an incomplete original')
    with open(th.REG, 'a') as f:
        f.write('x')
    try:
        ok = th.verify()
    except (SystemExit, ValueError):
        ok = False
    assert not ok, 'a damaged register passed'
print('type_history selftest OK')
