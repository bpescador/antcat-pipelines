"""First trial: cut each species treatment out of the library text and tag its etymology and type sections.
Scored against what AntCat already holds (completeness export 21 Dec, type fields 17 Dec). Reads only."""
import json,re,csv,collections,unicodedata,os,sys,html
csv.field_size_limit(10**9)
D={}
for l in open('taxonworks_sync/sync-20261221/completeness_20261221_20261221182013.jsonl'):
    d=json.loads(l)
    if d['group']=='species_group': D[str(d['protonym_id'])]=d
T={}
for l in open('snapshots/types-20261217/typeinfo_20261217_protonyms_species_typeinfo.jsonl'):
    d=json.loads(l); T[str(d['protonym_id'])]=d
L=[r for r in csv.DictReader(open('literature/name_ledger/ledger_20261224_v7.tsv'),delimiter='\t') if r['pdf_page'].isdigit() and r['protonym_id'] in D]
def F(s): 
    s=unicodedata.normalize('NFKD',html.unescape(s or '')); return ''.join(c for c in s if not unicodedata.combining(c)).lower().replace('æ','ae').replace('œ','oe').replace('ß','ss').replace('ſ','s')
clean=lambda s:re.sub(r'<[^>]+>|\{[^}]*\}',' ',s or '')
by=collections.defaultdict(list)
for r in L: by[r['pdf_ref_id'] or r['ref_id']].append(r)
MARK=r'(?:n\.? ?sp|sp\.? ?n|spec\.? ?nov|nov\.? ?spec|new species|sp\.? ?nov|n\.? ?var|var\.? ?n|nov\.? ?var|n\.? ?subsp|subsp\.? ?n|n\.? ?st|st\.? ?n|n\.? ?ssp|ssp\.? ?n|stirps|new subspecies|new variety|n\. ?r\.)'
ETY=re.compile(r'^[ \t\W]*(etymolog\w*|etimolog\w*|derivatio(?:n)?(?: nominis| of (?:the )?name)?|name derivation|origin of (?:the )?name|derivation|词源|名称由来)\b[ \t]*[:.\-–—]*',re.I|re.M)
ETY2=re.compile(r'(?:named (?:in hono|after|for)|(?:specific|species|subspecific) (?:name|epithet)|this name (?:is|refers)|the name (?:is|refers|alludes)|dedicat|dedie|dedico|dedik|gewidmet|zu ehren|en honneur|en el honor|nombre)',re.I)
SEC=re.compile(r'\n[ \t]*(?:holotype|paratype|type|description|diagnosis|worker|queen|gyne|male|discussion|comment|remark|distribution|material|biolog|ecolog|habitat|measurement|etymolog|affinit|notes?\b|key|additional|differential|geograph|relationship|taxonom|natural history|type.?locality|variation|references|acknowledg|figs?\b|table)',re.I)
TYP=re.compile(r'\b(holotyp\w*|holotipo|paratyp\w*|syntyp\w*|cotyp\w*|lectotyp\w*|types?\b(?: material| locality| series)?|typus|typen|tipo|material(?:s)? examined|locality|localite|localidad|fundort|patrie|habitat|habitab\w*|hab\.|collection|leg\.|coll\.|collected|recoltee?s?|gesammelt|from )',re.I)
out=[]
def page(ref,p):
    f=f'literature/pages/{ref}/p{p:04d}.txt'
    return open(f,encoding='utf-8').read() if os.path.exists(f) else ''
for ref,rows in by.items():
    rows.sort(key=lambda r:int(r['pdf_page'])); pages={}
    def pg(p):
        if p not in pages: pages[p]=page(ref,p)
        return pages[p]
    pos={}
    for r in rows:
        p=int(r['pdf_page']); t=pg(p); ft=t.lower(); w=(D[r['protonym_id']]['epithet'] or r['name'].split()[-1]).lower()
        best=None
        for m in re.finditer(re.escape(w[:max(4,len(w)-2)]),ft):
            ls=t.rfind('\n',0,m.start())+1; le=t.find('\n',m.end()); le=len(t) if le<0 else le; line=t[ls:le+60]
            s=(m.start()-ls<45)+2*bool(re.search(MARK,line,re.I))+(len(t[ls:le])<90)-(' key ' in ft[max(0,ls-40):ls])
            if best is None or s>best[0]: best=(s,ls)
        pos[r['protonym_id']]=(p,best[1] if best else 0,best is not None)
    order=sorted(pos.items(),key=lambda x:x[1][:2])
    for i,(pid,(p,a,found)) in enumerate(order):
        nx=next((x[1] for x in order[i+1:] if x[1][:2]>(p,a+5)),None); s=''; q=p
        while q<=p+5:
            t=pg(q); b=len(t)
            if nx and nx[0]==q: b=nx[1]
            s+=t[a if q==p else 0:b]+'\n'
            if nx and nx[0]<=q: break
            q+=1
        s=s[:14000]
        ety='';how=''
        m=ETY.search(s)
        if m:
            e=SEC.search(s,m.end()+15); ety=s[m.end():min(e.start() if e else len(s),m.end()+1200)];how='heading'
        else:
            m=ETY2.search(s)
            if m:
                b=max(s.rfind('.',0,m.start())+1,m.start()-200); e=s.find('.',m.end()+30); ety=s[b:(e+1 if e>0 else m.end()+300)]; how='phrase'
        typ=[]
        for m in TYP.finditer(s): typ.append((max(0,m.start()-60),min(len(s),m.end()+260)))
        tt='';last=-1
        for x,y in typ: tt+=s[max(x,last):y] if y>last else ''; last=max(last,y)
        out.append((pid,ref,found,s,ety,how,tt))
tok=lambda s:[w for w in re.findall(r'[a-z]{4,}',F(clean(s)))]
def cov(g,s):
    g=set(g); S=set(tok(s)); S6={x[:6] for x in S}
    return sum(w in S or w[:6] in S6 for w in g)/len(g) if g else None
E=collections.defaultdict(lambda:[0,0,0,0]); TY=collections.defaultdict(lambda:[0,0,0,0.,0.]); cand=collections.Counter(); bad=[]
for pid,ref,found,s,ety,how,tt in out:
    d=D[pid]; y=d['year'] or 0; dec='2000 on' if y>=2000 else '1950-1999' if y>=1950 else '1900-1949' if y>=1900 else 'before 1900'
    g=d.get('etymology_taxt')
    if g and len(tok(g))>=4 and d.get('etymology_reference_id') in (None,0):
        c=cov(tok(g),ety);w=cov(tok(g),s); E[dec][0]+=1;E[dec][1]+=c>=.6;E[dec][2]+=w>=.6; E[dec][3]+=how=='heading'
        if c<.6: bad.append((pid,ref,d['name'],y,round(c,2),round(w,2),how,g[:110]))
    elif not g: cand[dec,how or 'none']+=1
    t=T.get(pid,{}).get('primary_type_taxt') or ''
    m=re.search(r'localit(?:y|ies):(.*?)(?:Primary type depositor|$)',t,re.S)
    if m:
        # country and state are often AntCat's own words: score the finer place words and the collectors
        g=[w for w in re.findall(r'[a-z]{4,}',F(' '.join(re.findall(r'[A-ZÀ-Ý][\w’\'-]{3,}',clean(m[1].split(':',1)[-1])))))]
        if len(set(g))>=2:
            c=cov(g,tt);w=cov(g,s); TY[dec][0]+=1;TY[dec][1]+=c>=.6;TY[dec][2]+=w>=.6;TY[dec][3]+=len(tt);TY[dec][4]+=len(s)
print('treatments cut',len(out),'name found on its page',sum(o[2] for o in out))
print('ETYMOLOGY: with AntCat text | tagged right | present in the treatment | with a heading'); [print(k,v) for k,v in sorted(E.items())]
print('etymology passages found for names whose AntCat field is empty',dict(cand))
print('TYPES: compared | in tagged text | in treatment | mean letters tagged / treatment'); [print(k,v[:3],round(v[3]/v[0]),round(v[4]/v[0])) for k,v in sorted(TY.items())]
import random; random.seed(2); print(*random.sample(bad,min(14,len(bad))),sep='\n')
import pickle; pickle.dump(out,open('/tmp/proto.pkl','wb'))
