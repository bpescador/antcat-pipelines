"""each series of AntCat (part with a date) against the paper's passage around the same date: numbers, counts and collectors must stand there"""
exec(open('compare2.py').read().split('for i,x in sorted(N.items()')[0].replace("sys.argv[1]","'cmp2.pkl'"))
S=lambda s:re.sub(r'\s+',' ',strip(s)); NUM={1:'one|a',2:'two',3:'three',4:'four',5:'five',6:'six',7:'seven',8:'eight',9:'nine',10:'ten',11:'eleven',12:'twelve'}
def datepos(t):
    out=[]
    for m in re.finditer(r'\d',t):
        if m.start() and t[m.start()-1].isdigit(): continue
        w=t[m.start():m.start()+24]
        for d in dates(w):
            if d[0] and w.startswith((str(d[0]),'0'+str(d[0]),str(d[2]))) : out.append((m.start(),d))
    return out
n=0
import collections
for i,x in sorted(N.items()):
    if not x['secondary']: continue
    t=re.sub(r'\s+',' ',re.sub(r'([a-z])-\s*\n\s*([a-z])',r'\1\2',x['text'])).translate(TR); 
    s=S(x['secondary']).translate(TR); s=s.split('localit',1)[-1].split('Secondary type depos')[0]; s=re.sub(r'^(?:y|ies): ','',s)
    seg=re.split(r'[,;.] (?=(?:\d+|one) (?:paratype|worker))',s); dp=None; o=[]
    for g in seg:
        ad=[d for d,_ in acdates(g) if d[0]]
        if len(set(ad))!=1 : continue
        if dp is None: dp=datepos(t)
        ps=[p for p,d in dp if d==ad[0]]
        if not ps or len(ps)>6: continue
        wins=[t[max(0,p-330):p+330] for p in ps]; W=' '.join(wins); f=fo(W); c=re.match(r'(\d+) ',g); miss=[]
        if c:
            k=int(c[1])
            if not re.search(rf'(?<![\d.]){k}(?![\d.])',W) and not re.search(rf'\b(?:{NUM.get(k,"zzz")})\b',f) and not(k==1): miss.append(f'count {k}')
        body=re.sub(rf'(?:\d{{1,2}}\.?(?:{R1}\.?)?\s?-\s?)?\d{{0,2}}\.?{R1}\.\d{{4}}','',g)
        z=re.sub(r'[\s,]','',f)
        for q in re.findall(r'\d+(?:\.\d+)?',body):
            if len(q)<3: continue
            if q not in z: miss.append(q)
        for w in re.findall(r"\(([^)]*)\)",body)[-1:]:
            for u in re.findall(r"[A-Z][a-zà-ÿ'\-]{3,}",w):
                if fo(u) not in f: miss.append(u)
        if miss: o.append((g[:170],miss))
    if o:
        n+=1; print(f"## {i} {x['name']} r{x['ref']}"); [print('  ',m,'|',g) for g,m in o[:4]]
print(n)
