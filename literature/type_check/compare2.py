"""AntCat's type and etymology fields against the paper (version 2): code ranges, date ranges, museum names, and the whole paper as second place to look. Output cmp2.pkl.
levels: T = not in the treatment but in the paper; P = nowhere in the paper"""
import pickle,re,unicodedata,difflib,collections,json,os,glob,sys
N=pickle.load(open(sys.argv[1],'rb')); PG='../pages'
TR=str.maketrans({'ø':'o','ł':'l','Ł':'L','ß':'ss','ı':'i','đ':'d','–':'-','—':'-','−':'-','‐':'-','‑':'-','’':"'",'‘':"'",'′':"'",'″':'"','”':'"','“':'"','º':'°','×':'x','æ':'ae','œ':'oe','Ⅰ':'I','Ⅷ':'VIII','Ⅸ':'IX','Ⅹ':'X','Ⅶ':'VII','Ⅵ':'VI','Ⅴ':'V','Ⅳ':'IV','Ⅲ':'III','Ⅱ':'II','Ⅺ':'XI','Ⅻ':'XII'})
fo=lambda s:unicodedata.normalize('NFKD',s.translate(TR)).encode('ascii','ignore').decode().lower()
strip=lambda s:re.sub(r'\{[^}]*\}|<[^>]+>','',s)
ROM=dict(zip('i ii iii iv v vi vii viii ix x xi xii'.split(),range(1,13))); R1='(?:viii|vii|vi|iv|v|iii|ii|ix|xii|xi|x|i)'
M3='jan feb mar apr may jun jul aug sep oct nov dec'.split()
XM={'ene':1,'abr':4,'ago':8,'dic':12,'fev':2,'mai':5,'set':9,'out':10,'dez':12,'juin':6,'juil':7,'aout':8,'okt':10}
MO='|'.join(sorted(set(M3)|set(XM),key=len,reverse=True)); mon=lambda s:(M3.index(s)+1) if s in M3 else XM[s]
def yr(y): y=int(y); return y if y>100 else (2000+y if y<=26 else 1900+y)
def dates(s):
    s=fo(s); out=set(); D=r'(\d{1,2})(?:st|nd|rd|th)?\.?'; RNG=rf'(?:{D}\s*(?:-|to|/|&|and)\s*)?{D}'; Y=r"((?:19|20|18)\d\d|\d\d(?!\d))"
    def add(a,b,m,y):
        for d in (a,b):
            if d: out.add((int(d),m,yr(y)))
        out.add((None,m,yr(y)))
    for m in re.finditer(rf'(?<![\d.]){RNG}[\s.\-/]*({R1})[\s.\-/]*{Y}',s): add(m[1],m[2],ROM[m[3]],m[4])
    for m in re.finditer(rf'(?<![a-z])({R1})[\s.\-/]+((?:19|20|18)\d\d)',s): out.add((None,ROM[m[1]],int(m[2])))
    for m in re.finditer(rf'(?<!\d){RNG}[\s.\-/]*(?:of |de )?({MO})[a-z]*[\s.,\-/]*(?:de |del )?{Y}',s): add(m[1],m[2],mon(m[3]),m[4])
    for m in re.finditer(rf'\b({MO})[a-z]*[\s.]*{RNG},?\s*((?:19|20|18)\d\d)',s): add(m[2],m[3],mon(m[1]),m[4])
    for m in re.finditer(rf'\b({MO})[a-z]*[\s.,\-/]*((?:19|20|18)\d\d)',s): out.add((None,mon(m[1]),int(m[2])))
    # first day of a range over two months
    for m in re.finditer(rf'(?<!\d)(\d{{1,2}})[\s.\-/]*({R1}|{MO})[a-z]*[\s.]*(?:-|to)\s*(\d{{1,2}})[\s.\-/]*({R1}|{MO})[a-z]*[\s.,\-/]*((?:19|20|18)\d\d)',s):
        f=lambda q:ROM.get(q) or mon(q); out.add((int(m[1]),f(m[2]),int(m[5]))); out.add((int(m[3]),f(m[4]),int(m[5])))
    for m in re.finditer(rf'(?<!\d)(?:(\d{{1,2}})\s*-\s*)?(\d{{1,2}})[./\-](\d{{1,2}})[./\-]{Y}',s):
        for a in(m[1],m[2]):
            if a:
                for d,mm in((int(a),int(m[3])),(int(m[3]),int(a))):
                    if 1<=mm<=12: out|={(d,mm,yr(m[4])),(None,mm,yr(m[4]))}
    for m in re.finditer(rf'((?:19|20|18)\d\d)[.,/\-\s]+(\d{{1,2}}|{R1}|{MO})[a-z]*[./\-\s]+(\d{{1,2}})(?:\s*-\s*(\d{{1,2}}))?',s):
        q=m[2]; mm=int(q) if q.isdigit() else ROM.get(q) or (mon(q) if q in M3 or q in XM else 0)
        if 1<=mm<=12: add(m[3],m[4],mm,m[1])
    for m in re.finditer(rf'(?<!\d)(\d{{1,2}})[./\-]((?:19|20|18)\d\d)',s):
        if 1<=int(m[1])<=12: out.add((None,int(m[1]),int(m[2])))
    return out
def acdates(s):
    out=[]
    for m in re.finditer(rf'(?:(\d{{1,2}})\.?(?:({R1})\.?)?\s?-\s?)?(\d{{1,2}})?\.?({R1})\.((?:19|20|18)\d\d)',fo(s)):
        mm=ROM[m[4]]; y=int(m[5]); l=[]
        if m[1]: l.append((int(m[1]),ROM[m[2]] if m[2] else mm,y))
        if m[3]: l.append((int(m[3]),mm,y))
        if not l: l=[(None,mm,y)]
        out+=[(d,m[0]) for d in l]
    return out
def ranges(t):
    out=[]
    for m in re.finditer(r'(\d{2,})[a-z/() ]{0,4}\s*(?:-|to|through|a)\s*(?:[a-z_:.\- ]{0,22}?)(\d{2,})',t):
        a,b=m[1],m[2]
        if len(b)<len(a): b=a[:len(a)-len(b)]+b
        if len(a)==len(b)>=2 and 0<int(b)-int(a)<1500: out.append((len(a),int(a),int(b)))
    return out
INST={}
for l in open(glob.glob('../../snapshots/types-20261217/*institutions.jsonl')[0]):
    d=json.loads(l); al=re.match(r'\[Also ([^\]]*)\]',d['name']); nm=re.sub(r'^\[[^\]]*\]\s*','',d['name'])
    INST[d['abbreviation'].lower()]=([a.strip().lower() for a in re.split('[;,]',al[1])] if al else [],[w for w in re.findall(r'[a-z]{4,}',fo(nm)) if w not in('museum','university','collection','national','natural','history','institute','department','insect','state','personal')])
STOP=set('''casent antweb fantweb mzsphym mold litter sifted primary type types material holotype paratype syntype lectotype neotype worker workers queen queens male males major minor media locality localities depository depositories specimen specimens same data same-data from with near about circa note number numbers stated unknown further prov province dist district county state department region national park nature reserve station forest east west north south mountains mount island islands river road also perhaps collection code codes loc alate dealate gyne gynes ergatoid secondary soldier intercaste designation except previous collectors collector caste castes last indicated given name names presumably temporarily extensive list listed other cited specified remaining original description bottom middle upper specimen deposited republic northern southern eastern western central northeast northwest southeast southwest and the for but not plus single partial various see one two three four five six only exact incorrectly unspecified alcohol ethanol separate damaged missing headless united states kingdom'''.split())|set(INST)
def words(s): return re.findall(r"[a-z][a-z'\-]{3,}",fo(s))
PAPER={}
def paper(ref):
    if ref not in PAPER:
        PAPER.clear(); t=''.join(open(f).read()+'\n' for f in sorted(glob.glob(f'{PG}/{ref}/p*.txt'))); PAPER[ref]=t
    return PAPER[ref]
def prep(t):
    j=re.sub(r'([A-Za-z0-9])-\s*\n\s*([a-z0-9])',r'\1\2',t); j2=re.sub(r'\n',' ',re.sub(r'<<PDF \d+>>','',j)); T=fo(j2)
    return dict(T=T,W=set(re.findall(r"[a-z]{3,}",T))|set(words(j2)),n=re.sub(r'[\s,]','',T),x=re.sub(r'[^a-z0-9]','',T),d=dates(j2)|dates(re.sub(r'\n',' ',t)),r=ranges(T))
def numok(n,p):
    n0=n.replace(',',''); z=n0.lstrip('0')
    if n0 in p['n'] or (len(z)>=2 and z in p['n']): return True
    if '.' not in n0 and any(len(n0) in(l,len(str(a))) and a<=int(n0)<=b for l,a,b in p['r']): return True
    if '.' in n0 and n0.rstrip('0').rstrip('.') in p['n']: return True
    return n0.replace('.',',') in p['T']
for i,x in sorted(N.items(),key=lambda z:z[1]['ref']):
    a=prep(x['text']); full=None; F=[]
    def lev(test):
        global full
        if test(a): return None
        if full is None: full=prep(paper(x['ref']))
        return 'T' if test(full) else 'P'
    for f in('primary','secondary'):
        s=strip(x[f])
        if not s: continue
        s=s.translate(TR)
        for d,raw in acdates(s):
            l=lev(lambda p:d in p['d'])
            if l: F.append((l,f[0],'date',raw))
        body=re.sub(rf'(?:\d{{1,2}}\.?(?:{R1}\.?)?\s?-\s?)?\d{{0,2}}\.?{R1}\.\d{{4}}','',s)
        for m in re.finditer(r'([A-Za-z_]*[\-:# ]?)(\d+(?:[.,]\d+)*)',body):
            n=m[2]
            if len(n.replace(',',''))<2: continue
            after=body[m.end():m.end()+10]
            if re.match(r'\s+paratype',after): continue
            l=lev(lambda p:numok(n,p))
            if l:
                pre=body[max(0,m.start()-14):m.end()]; code=bool(re.search(r'(CASENT|ANTWEB|ANTWeb|FANTWEB|MCZENT|USNMENT|INB|FOCOL|UFV|DZUP|ZRC|KGCOL|MZSP)[A-Z_\-]*\s?\d*$',pre))
                F.append((l,f[0],'code' if code else 'number',pre.strip()))
        for w in dict.fromkeys(words(re.sub(r'\([^)]*=[^)]*\)|\[[^\]]*\]','',body))):
            c=re.sub(r'[^a-z]','',w)
            if w in STOP or c in STOP or len(c)<4: continue
            l=lev(lambda p:w in p['W'] or c in p['x'] or all(q in p['W'] or q in STOP for q in w.split('-') if len(q)>2) and '-' in w)
            if l:
                g=difflib.get_close_matches(w,a['W'],1,.78); F.append((l,f[0],'word',w+('~'+g[0] if g else '')))
        dm=re.search(r'depositor(?:y|ies): (.*?)(?:\. (?:Primary|Secondary)|$)',s)
        for c in re.findall(r'\b[A-Z][A-Z\-][A-Za-z\-]+\b',dm[1] if dm else ''):
            al,nm=INST.get(c.lower(),([],[])); 
            def t(p,c=c.lower(),al=al,nm=nm): return bool(re.search(r'\b'+re.escape(c),p['T'])) or any(re.search(r'\b'+re.escape(q),p['T']) for q in al if len(q)>2) or (nm and sum(q in p['x'] for q in nm)>=max(1,.6*len(nm)))
            l=lev(t)
            if l=='P': F.append(('P',f[0],'museum',c+('' if c.lower() in INST else ' (no record)')))
        tot=re.search(r'material: ([^.]*)',s)
        if f=='secondary':
            lo=s.split('localit',1)[-1].split('Secondary type depos')[0]; A_=sum(int(q) for q in re.findall(r'(\d+) para(?:lecto)?type',tot[1] if tot else '')); B_=sum(int(q) for q in re.findall(r'(\d+) para(?:lecto)?type',lo)); open_=bool(re.search('not stated|>|unspecified',(tot[1] if tot else '')+lo))
            if B_ and A_ and A_!=B_ and not open_: F.append(('S','s','sum',f'{A_} against {B_}'))
            if not tot or not re.search('paratyp|paralect|type',tot[1]): F.append(('S','s','label','no material line'))
    p=strip(x['primary']); 
    if p:
        if not re.search(r'type locality:',p): F.append(('S','p','label','no locality label'))
        if not re.search(r'type depositor',p): F.append(('S','p','label','no depository'))
        km=re.search(r'material: ([^.]*)',p); k=km[1] if km else ''
        H=re.search(r'holotype[^a-z]{0,6}((?:[a-z\-]+[ (]+){0,6})',a['T'])
        for c,q in{'worker':'worker|obrero|operaria|soldier|\(w\)|w\.|media|minor','queen':'queen|gyne|female|reina|rainha','male':r'(?<!fe)male|macho'}.items():
            if re.search(r'(?<!fe)\b'+c,k) and not re.search(q,a['T']) and not re.search('[☿☿♀♂⚲⚪]',x['text']): F.append(('P','p','caste',k))
        ty=re.search(r'(holotype|lectotype|neotype|syntype)',k)
        if not x['secondary'] and re.search(r'\bparatypes?\b',a['T']): F.append(('S','s','paratype','AntCat has no paratypes; the word stands in the treatment'))
    e=strip(x['ety']); es=None
    if e:
        q=re.sub(r'[^a-z0-9]','',fo(e)); 
        if q in a['x']: es=1.0
        else:
            sm=difflib.SequenceMatcher(None,q,a['x'],autojunk=False); es=round(sum(m.size for m in sm.get_matching_blocks() if m.size>=8)/max(1,len(q)),2)
            if es<.8:
                if full is None: full=prep(paper(x['ref']))
                if q in full['x']: es=1.0
    x.update(F=F,es=es)
pickle.dump(N,open(sys.argv[2] if len(sys.argv)>2 else 'cmp2.pkl','wb'))
q=[x for x in N.values() if x['primary']]
print(len(q),'type text; clean',sum(not x['F'] for x in q)); print(collections.Counter((l,k) for x in q for l,_,k,_ in set(x['F'])))
print('names by worst level',collections.Counter('P' if any(l=='P' and k!='code' for l,_,k,_ in x['F']) else 'S' if any(l=='S' for l,*_ in x['F']) else 'T' if any(l=='T' for l,*_ in x['F']) else 'code' if x['F'] else 'clean' for x in q))
