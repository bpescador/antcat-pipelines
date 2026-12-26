"""Second sample: 100 names, 25 per period, one per paper, no paper of the first sample. AntCat's answers go to key.tsv, not opened before the table is filled.
Changed method: the passage runs from this name's heading to the heading of the next name of the paper; the reader also gets the paper's title and first page; numbers of scans are read on the page image."""
import json,csv,random,re,collections,os,unicodedata,sqlite3
csv.field_size_limit(10**9); random.seed(2026122602); O='literature/review10_20261226/'
D={}
for l in open('taxonworks_sync/sync-20261221/completeness_20261221_20261221182013.jsonl'):
    d=json.loads(l)
    if d['group']=='species_group': D[str(d['protonym_id'])]=d
T={}
for l in open('snapshots/types-20261217/typeinfo_20261217_protonyms_species_typeinfo.jsonl'):
    d=json.loads(l); T[str(d['protonym_id'])]=d
L=[r for r in csv.DictReader(open('literature/name_ledger/ledger_20261226_v8.tsv'),delimiter='\t') if r['state'] in('text','eye') and r['pdf_page'].isdigit()]
B=collections.defaultdict(list)
for r in L: B[r['pdf_ref_id']].append(r)
A={r['id']:r for r in csv.DictReader(open('taxonworks_sync/antcat_references.csv'))}
M={(a,b):m for a,b,m in sqlite3.connect('file:/tmp/lib.sqlite?mode=ro',uri=True).execute('select ref_id,page,method from pages')}
per=lambda y:'1 before 1900' if y<1900 else '2 1900-1949' if y<1950 else '3 1950-1999' if y<2000 else '4 2000 on'
fo=lambda s:unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower()
C={}
def page(ref,p):
    k=(ref,p)
    if k not in C:
        try: C[k]=open(f'literature/pages/{ref}/p{p:04d}.txt').read()
        except FileNotFoundError: C[k]=''
    return C[k]
MARK=re.compile(r'\b(n\.? ?sp|sp\.? ?n|nov|n\. ?(var|st|subsp|ssp|r|spec|stirps)|new (species|sub|name|var)|mihi|neue|especie nueva|n\. ?g)|新种|♀|☿|♂|^\s*(\d+\.|[A-Z]\w+ (\([A-Z]\w+\) )?\w+)',re.I|re.M)
def head(r):
    t=page(r['pdf_ref_id'],int(r['pdf_page'])); e=fo(r['word'] or r['epithet'] if 'epithet' in r else r['word']).strip(); st=e[:max(4,len(e)-2)]; pos=0; best=None
    for l in t.splitlines(True):
        f=fo(l)
        if st and st in f:
            s=(2 if re.search(r'n\.? ?sp|sp\.? ?n|nov|new |n\. ?(var|st|subsp|ssp|r\b)|mihi|especie nueva',l,re.I) else 0)+(1 if f.strip().find(st)<45 else 0)+(1 if len(l.strip())<90 else 0)-(2 if re.search(r'fig|\bkey\b|\.{4}',l,re.I) else 0)
            if best is None or s>best[0]: best=(s,pos)
        pos+=len(l)
    return best

import pickle
out={}
for r in L:
    d=D.get(r['protonym_id'])
    if not d or not d['year'] or not 2017<=int(d['year'])<=2024: continue
    i,p,ref=r['protonym_id'],int(r['pdf_page']),r['pdf_ref_id']; h=head(r); a=h[1] if h else 0; end=None
    for o in B[ref]:
        op=int(o['pdf_page'])
        if o['protonym_id']!=i and p<=op<=p+8 and o['word']!=r['word']:
            g=head(o); g=g[1] if g else 0
            if (op,g)>(p,a+40) and (end is None or (op,g)<end): end=(op,g)
    last=end[0] if end else p+5; t=''; pages=[]
    for z in range(p,last+1):
        x=page(ref,z); u=a if z==p else 0; v=end[1] if end and z==end[0] else len(x); t+=f'\n<<PDF {z}>>\n'+x[u:v]
        if len(t)>40000: break
    x=T.get(i,{})
    out[i]=dict(id=i,name=d['name'],year=d['year'],key=d['authorship_key'],aref=d['authorship_reference_id'],pages=d['pages'],ref=ref,page=p,end=last,text=t,heading=t.strip().split('\n')[1][:80] if '\n' in t.strip() else '',primary=x.get('primary_type_taxt') or '',secondary=x.get('secondary_type_taxt') or '',tnotes=x.get('type_notes_taxt') or '',in_t=i in T,ety=d['etymology_taxt'] or '',deriv=d['etymology_derivation'] or '',pos=d['gender_agreement_type'] or '',fossil=d['fossil'],taxa=[t_['name']+' ('+t_['status']+')' for t_ in d['taxa']])
pickle.dump(out,open(O+'names.pkl','wb')); print(len(out))
