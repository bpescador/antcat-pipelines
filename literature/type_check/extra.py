import pickle,re,difflib
exec(open('compare2.py').read().split('for i,x in sorted(N.items()')[0].replace("sys.argv[1]","'cmp2.pkl'"))
S=lambda s:re.sub(r'\s+',' ',strip(s))
print('=== no kind of primary type')
for i,x in sorted(N.items()):
    if x['primary'] and x['year']>=2017 and not re.search('holotype|lectotype|neotype|syntype',x['primary'],re.I): print(i,x['name'],x['ref'],S(x['primary'])[:160])
print('=== caste')
for i,x in sorted(N.items()):
    for l,f,k,r in x['F']:
        if k=='caste':
            t=re.sub(r'\s+',' ',x['text']); m=re.search(r'(?i)holotype',t); print(i,x['name'],x['ref'],'| A:',r,'| P:',t[m.start()-60 if m and m.start()>60 else 0:m.start()+130] if m else t[:150])
print('=== codes one or two signs off')
for i,x in sorted(N.items()):
    s=S(x['primary']+' '+x['secondary']); t=re.sub(r'\s+',' ',x['text']); W=set(re.findall(r'[A-Za-z\-_]*\s?\d{4,}',t)); D={re.search(r'\d+$',w)[0] for w in W}; o=[]
    P=paper(x['ref']) if any(k=='code' or k=='number' for _,_,k,_ in x['F']) else ''
    for l,f,k,r in x['F']:
        if l=='P' and k in('code','number'):
            n=re.search(r'(\d+)$',r)
            if not n or len(n[1])<4: continue
            c=[d for d in D if d!=n[1] and abs(len(d)-len(n[1]))<=1 and difflib.SequenceMatcher(None,d,n[1]).ratio()>=.83]
            inA=[d for d in c if d not in s]
            if inA: o.append((r,inA[:3]))
    if o: print(i,x['name'],x['ref'],o[:4])
print('=== depository of the holotype')
for i,x in sorted(N.items()):
    p=S(x['primary']); m=re.search(r'type depositor(?:y|ies): ([A-Z][A-Za-z\-]{2,})',p)
    if not m: continue
    c=m[1].lower(); al,nm=INST.get(c,([],[])); t=re.sub(r'\s+',' ',x['text']); hs=[h.start() for h in re.finditer('(?i)holotype',t)]
    if not hs: continue
    ok=False; oth=set()
    for h in hs[:12]:
        w=t[max(0,h-60):h+650]; f=fo(w)
        if any(re.search(r'\b'+re.escape(q),f) for q in [c]+[a for a in al if len(a)>2]) or (nm and sum(q in re.sub('[^a-z]','',f) for q in nm)>=max(1,.5*len(nm))): ok=True
        oth|={q for q in re.findall(r'\b[A-Z]{3,6}\b',w) if q.lower() in INST}
    if not ok: print(i,x['name'],x['ref'],'A:',m[1],'P:',sorted(oth)[:8])
