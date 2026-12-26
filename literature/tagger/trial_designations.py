"""Trial: find lectotype and neotype designations in the library text; test = the designations AntCat records."""
import json,re,csv,sqlite3,collections,unicodedata,random
F=lambda s:''.join(c for c in unicodedata.normalize('NFKD',s) if not unicodedata.combining(c)).lower()
T=[json.loads(l) for l in open('snapshots/types-20261217/typeinfo_20261217_protonyms_species_typeinfo.jsonl')]
db=sqlite3.connect('file:/tmp/lib.sqlite?mode=ro',uri=True); lib={r for r, in db.execute('select ref_id from refs')}
pages=collections.defaultdict(dict)
for r,p,t in db.execute("select ref_id,page,text from pages_fts where pages_fts match 'lectotyp* OR neotyp* OR lectoholotyp* OR lectotipo* OR neotipo* OR лектотип* OR неотип* OR лектотипа OR лектотипу'"): pages[int(r)][int(p)]=F(t)
print('papers with the words',len(pages),'pages',sum(map(len,pages.values())))
stem=lambda e:F(e)[:max(5,len(e)-2)]
have=collections.defaultdict(set); test=[]
for t in T:
    s=' '.join(t[k] or '' for k in('primary_type_taxt','secondary_type_taxt','type_notes_taxt'))
    if not re.search('lectotype|neotype',s,re.I): continue
    pid=str(t['protonym_id'])
    for m in re.finditer(r'designat[^{]{0,40}\{ref (\d+)\}(?::\s*(\d+))?',s): have[pid].add(int(m[1])); test.append((pid,t['name'],int(m[1]),m[2]))
print('recorded designations with a paper',len(test),'paper in library',sum(x[2] in lib for x in test))
KEY=re.compile(r'(lecto|neo)(holo)?t[yi]p|лектотип|неотип')
STR=re.compile(r'(designat|select|here(by|with)|chosen|choose|festgelegt|bestimm|designe|design(e|o|a)|present designation|by (the )?present)')
def near(r,e,w=700):
    q=[]
    for p,t in pages.get(r,{}).items():
        for m in re.finditer(r'\b'+re.escape(e),t):
            if KEY.search(t[max(0,m.start()-250):m.end()+w]): q.append(p); break
    return q
ok=0;n=0;miss=[]
for pid,name,r,pg in test:
    if r not in lib: continue
    n+=1; e=stem(name.split()[-1]); q=near(r,e)
    if q: ok+=1
    else: miss.append((pid,name,r,pg))
print('found near the name',ok,'of',n,'; paper has no such word at all',sum(m[2] not in pages for m in miss))
random.seed(4); print(random.sample(miss,min(10,len(miss))))
M={r['reference_id']:r['full_reference'] for r in csv.DictReader(open('snapshots/pdf-status-20261222/pdfstatus_20261222_references_pdf_status.tsv'),delimiter='\t')}
w=csv.writer(open('literature/tagger_20261226/designations_not_found.tsv','w'),delimiter='\t'); w.writerow('protonym_id name paper_ref page_cited paper_has_the_word full_reference'.split())
for m in sorted(miss,key=lambda m:(m[2] in pages,m[2])): w.writerow([*m,'yes' if m[2] in pages else 'no',M.get(str(m[2]),'')])
