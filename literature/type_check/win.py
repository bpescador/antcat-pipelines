"""names whose treatment was cut in the wrong place: take the stretch of the paper that shares most tokens with AntCat's text"""
exec(open('compare2.py').read().split('for i,x in sorted(N.items()')[0].replace("sys.argv[1]","'cmp2.pkl'"))
O={}
for i,x in N.items():
    if sum(l=='T' for l,*_ in x['F'])<3 or not x['primary']: continue
    raw=paper(x['ref']); s=fo(strip(x['primary']+' '+x['secondary']).translate(TR)); T=fo(raw)
    # keep offsets: use lower raw text of same length
    R=raw.lower(); tok={w for w in words(s) if w not in STOP}|{n for n in re.findall(r'\d[\d.]*\d',s) if len(n)>2}
    pos=[]
    for w in tok:
        for m in re.finditer(re.escape(w),R): pos.append((m.start(),w))
    pos.sort(); best=(0,0)
    j=0
    for a in range(len(pos)):
        W=len({w for p,w in pos[a:a+400] if p<pos[a][0]+1800})
        if W>best[0]: best=(W,pos[a][0])
    x=dict(x); x['text']=raw[max(0,best[1]-150):best[1]+max(2600,len(x['secondary'])*2)]; x['win']=(best[0],len(tok)); O[i]=x
pickle.dump(O,open('names_w.pkl','wb')); print(len(O))
