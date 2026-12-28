// tw_type_write.js: the write routine for type material in TaxonWorks.
// Loaded into a signed-in TaxonWorks tab. Every change of a type material record, its
// VerbatimTypeStatus or its Confidence goes through TWT.run(), which refuses to write until
// the complete original records are archived on disk (receipt from type_history.py capture).
//
//   await TWT.capture(batch, ops)   read every record twice, hold what is not complete, save a file
//   unpack.py, then python3 type_history.py capture <file>   archives and verifies it, prints the receipt
//   await TWT.run(receipt)          writes; a record that changed since the capture is held
//   python3 type_history.py result <file>       adds the entries to the register, rebuilds Excel
//
// op: {code | co, op:'delete'|'update'|'create'|'annotate', tm, set:{protonym_id,type_type},
//      verbatim:'text'|null (null clears it; leave out = unchanged), note:'text to append',
//      confidence:<level id>, assessment_after, reason, evidence, decided_by, decision}
(() => {
  const PRED = location.host.startsWith('sfg.') ? {verbatim: 3638, note: 3635} : (window.TWT_PRED || {});
  const TOOL = 'tw_type_write.js 2';
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  async function api(method, url, body) {
    for (let k = 0; ; k++) {
      let r;
      try {
        r = await fetch(url, {method, credentials: 'same-origin', headers: {'Content-Type': 'application/json', Accept: 'application/json',
          'X-CSRF-Token': document.querySelector('meta[name=csrf-token]').content}, body: body ? JSON.stringify(body) : undefined});
      } catch (e) { if (method === 'GET' && k < 4) { await sleep(2000 * (k + 1)); continue; } throw e; }
      if (!r.ok && method === 'GET' && r.status >= 429 && k < 4) { await sleep(2000 * (k + 1)); continue; }
      if (!r.ok) throw new Error(method + ' ' + r.status + ' ' + (await r.text()).slice(0, 200));
      return r.status === 204 ? null : r.json();
    }
  }
  const get = u => api('GET', u);
  const sha = async s => [...new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s)))].map(b => b.toString(16).padStart(2, '0')).join('');
  const drop = o => { const c = {...o}; for (const k of ['global_id', 'base_class', 'url_for', 'object_url', 'object_tag']) delete c[k]; return c; };
  async function list(url, ok) { // every list answer is checked: a filter the server ignores must not pass
    const a = await get(url + '&per=500');
    if (!Array.isArray(a) || a.length >= 500 || !a.every(ok)) throw new Error('unexpected list from ' + url);
    return a.map(drop);
  }
  async function annotations(type, id) { // one id, not a list: /confidences ignores confidence_object_id[]
    const f = (path, stem) => list(`/${path}.json?${stem}_type=${type}&${stem}_id=${id}`, x => x[stem + '_id'] === id && x[stem + '_type'] === type);
    const [citations, notes, tags, confidences] = await Promise.all([f('citations', 'citation_object'), f('notes', 'note_object'), f('tags', 'tag_object'), f('confidences', 'confidence_object')]);
    const data_attributes = await list(`/data_attributes.json?attribute_subject_type=${type}&attribute_subject_id=${id}`, x => x.attribute_subject_id === id && x.attribute_subject_type === type);
    return {citations, notes, tags, confidences, data_attributes};
  }
  async function coFor(code) {
    let a = await get('/collection_objects.json?identifier=' + encodeURIComponent(code) + '&identifier_exact=true');
    if (a.length !== 1) throw new Error(a.length + ' specimens for ' + code);
    return a[0].id;
  }
  async function snap(op) { // the complete record of one specimen and its type material
    const co = op.co || await coFor(op.code);
    const obj = drop(await get(`/collection_objects/${co}.json`));
    const identifiers = await list(`/identifiers.json?identifier_object_type=CollectionObject&identifier_object_id[]=${co}`, x => x.identifier_object_id === co);
    const determinations = await list(`/taxon_determinations.json?taxon_determination_object_type=CollectionObject&taxon_determination_object_id[]=${co}`, x => x.taxon_determination_object_id === co);
    const object_annotations = await annotations('CollectionObject', co);
    const type_materials = [];
    for (const t of await list(`/type_materials.json?collection_object_id=${co}`, x => x.collection_object_id === co)) {
      const p = drop(await get(`/taxon_names/${t.protonym_id}.json`));
      type_materials.push({record: t, protonym: p, ...await annotations('TypeMaterial', t.id)});
    }
    const code = (op.code || (identifiers.find(i => /Catalog/.test(i.type)) || identifiers[0] || {}).cached || '').toUpperCase();
    return {specimen_code: code, collection_object_id: co, collection_object: obj, identifiers, determinations, object_annotations, type_materials};
  }
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const attr = (s, p) => s.object_annotations.data_attributes.filter(a => a.controlled_vocabulary_term_id === p);
  function missing(s, op) { // why a capture is not complete enough to write
    if (!s.specimen_code || !s.identifiers.length) return 'no specimen code';
    if (op.op !== 'create' && !s.type_materials.some(t => t.record.id === op.tm)) return 'type material record ' + op.tm + ' is not on this specimen';
    for (const t of s.type_materials) if (!t.record.type_type || !t.record.protonym_id || !t.protonym.cached_original_combination && !t.protonym.cached) return 'type material without protonym or kind';
    if (attr(s, PRED.verbatim).length > 1) return 'several VerbatimTypeStatus values';
    if (!op.reason) return 'no reason given';
    return '';
  }
  async function pool(items, n, fn) { let i = 0; await Promise.all(Array.from({length: n}, async () => { while (i < items.length) { const k = i++; await fn(items[k], k); } })); }
  // Files leave the page as text pages (gzip, base64url): read them with TWT.show(0..n-1) and
  // get_page_text in ONE browser_batch; unpack.py puts the file together and checks its SHA-256.
  async function save(name, text) {
    const gz = new Uint8Array(await new Response(new Blob([text]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer());
    let bin = ''; for (let i = 0; i < gz.length; i += 8192) bin += String.fromCharCode(...gz.subarray(i, i + 8192));
    const b = btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''), pages = [];
    for (let i = 0; i < b.length; i += 45000) pages.push(b.slice(i, i + 45000));
    while (pages.length < 3) pages.push('');
    T.out = {name, sha: await sha(text), pages};
    return pages.length;
  }
  const stamp = () => new Date().toISOString().replace(/[-:]/g, '').slice(0, 15) + 'Z';
  const T = window.TWT = {PRED, api, snap, save, out: null, state: window.TWT ? window.TWT.state : null, progress: '',
    show(k) {
      const o = T.out; let e = document.getElementById('twt-page');
      if (!e) { document.querySelectorAll('article').forEach(x => x.remove()); e = document.createElement('article'); e.id = 'twt-page'; e.style.cssText = 'position:fixed;left:0;top:60px;width:900px;height:80px;overflow:hidden;white-space:pre;background:#fff'; document.body.appendChild(e); }
      e.textContent = `TWTPAGE|${o.name}|${o.sha}|${k + 1}|${o.pages.length}|${o.pages[k]}|END ` + '.'.repeat(45000 - o.pages[k].length);
      return `${k + 1}/${o.pages.length}`;
    },
    async capture(batch, ops) {
      if (!PRED.verbatim || !PRED.note) throw new Error('set TWT_PRED for this server first');
      const seen = new Set(); for (const o of ops) { const k = (o.co || o.code) + '|' + (o.tm || o.op); if (seen.has(k)) throw new Error('twice in the batch: ' + k); seen.add(k); }
      const lines = [], held = []; let done = 0;
      await pool(ops, 4, async (op, i) => {
        try {
          const a = await snap(op), b = await snap({...op, co: a.collection_object_id});
          if (!same(a, b)) throw new Error('two reads differ');
          const m = missing(a, op); if (m) throw new Error(m);
          lines.push({n: i, kind: 'original', tool: TOOL, server: location.host, batch, captured_at: new Date().toISOString(), op, ...a});
        } catch (e) { held.push({n: i, code: op.code, co: op.co, why: String(e.message || e)}); }
        T.progress = `capture ${++done}/${ops.length}, held ${held.length}`;
      });
      lines.sort((x, y) => x.n - y.n);
      const text = lines.map(l => JSON.stringify(l)).join('\n') + '\n';
      const file = `tw_type_original_${batch}_${stamp()}.jsonl`;
      T.state = {batch, lines, held, sha: await sha(text), file}; const pages = await save(file, text);
      return {file, pages, records: lines.length, held};
    },
    async run(receipt, {limit} = {}) {
      const S = T.state; if (!S) throw new Error('nothing captured');
      if (receipt !== (await sha('archived ' + S.sha + ' ' + S.lines.length)).slice(0, 16)) throw new Error('the originals of this batch are not archived: nothing written');
      S.done = S.done || new Set(); const todo = S.lines.filter(l => !S.done.has(l.n)).slice(0, limit); const out = []; let done = 0;
      await pool(todo, 3, async l => {
        const op = l.op, co = l.collection_object_id, r = {n: l.n, kind: 'result', tool: TOOL, server: location.host, batch: S.batch, original_file_sha256: S.sha, op, specimen_code: l.specimen_code, collection_object_id: co};
        let wrote = 0;
        try {
          const now = await snap({...op, co});
          for (const k of ['collection_object', 'identifiers', 'object_annotations', 'type_materials']) if (!same(now[k], l[k])) throw new Error('changed since the capture: ' + k);
          const v = attr(now, PRED.verbatim)[0], n = attr(now, PRED.note)[0];
          const mk = (term, value) => api('POST', '/data_attributes.json', {data_attribute: {type: 'InternalAttribute', controlled_vocabulary_term_id: term, attribute_subject_id: co, attribute_subject_type: 'CollectionObject', value}});
          wrote = 1;
          if (op.note) n ? await api('PATCH', `/data_attributes/${n.id}.json`, {data_attribute: {value: n.value + '; ' + op.note}}) : await mk(PRED.note, op.note);
          if (op.verbatim) v ? await api('PATCH', `/data_attributes/${v.id}.json`, {data_attribute: {value: op.verbatim}}) : await mk(PRED.verbatim, op.verbatim);
          if (op.verbatim === null && v) await api('DELETE', `/data_attributes/${v.id}.json`);
          let id = op.tm;
          if (op.op === 'update') await api('PATCH', `/type_materials/${op.tm}.json`, {type_material: op.set});
          if (op.op === 'create') id = (await api('POST', '/type_materials.json', {type_material: {collection_object_id: co, ...op.set}})).id;
          if (op.confidence) await api('POST', '/confidences.json', {confidence: {confidence_level_id: op.confidence, confidence_object_id: id, confidence_object_type: 'TypeMaterial'}});
          if (op.op === 'delete') await api('DELETE', `/type_materials/${op.tm}.json`);
          const after = await snap({...op, co}), t = after.type_materials.find(x => x.record.id === id), bad = [];
          if (op.op === 'delete' ? t : !t) bad.push('type material');
          if (t && op.set) for (const k in op.set) if (t.record[k] !== op.set[k]) bad.push(k);
          if (t && op.confidence && !t.confidences.some(c => c.confidence_level_id === op.confidence)) bad.push('confidence');
          const v2 = attr(after, PRED.verbatim)[0];
          if ('verbatim' in op ? (op.verbatim === null ? v2 : !v2 || v2.value !== op.verbatim) : !same(v, v2)) bad.push('VerbatimTypeStatus');
          const n2 = attr(after, PRED.note)[0]; if (op.note ? !n2 || !n2.value.endsWith(op.note) : !same(n, n2)) bad.push('note');
          const others = s => s.type_materials.filter(x => x.record.id !== id); if (!same(others(l), others(after))) bad.push('another type material record changed');
          Object.assign(r, {result: bad.length ? 'WRITTEN, READ BACK DIFFERS: ' + bad.join(', ') : 'ok', type_material_id_after: op.op === 'delete' ? null : id, after});
        } catch (e) { r.result = (wrote ? 'STOPPED DURING THE WRITE: ' : 'held: ') + (e.message || e); }
        r.written_at = new Date().toISOString(); out.push(r); if (wrote) S.done.add(l.n); // a held record can be tried again
        T.progress = `run ${++done}/${todo.length}, not ok ${out.filter(x => x.result !== 'ok').length}`;
      });
      out.sort((x, y) => x.n - y.n);
      const file = `tw_type_result_${S.batch}_${stamp()}.jsonl`; const pages = await save(file, out.map(x => JSON.stringify(x)).join('\n') + '\n');
      return {file, pages, ok: out.filter(x => x.result === 'ok').length, not_ok: out.filter(x => x.result !== 'ok').map(x => [x.specimen_code, x.result]), left: S.lines.length - S.done.size};
    }};
})();
