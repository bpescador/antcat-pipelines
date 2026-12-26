import pickle,re,sys,difflib
exec(open('compare2.py').read().split('for i,x in sorted(N.items()')[0].replace("sys.argv[1]","'cmp2.pkl'"))
st=lambda s:re.sub(r'\s+',' ',strip(s)).translate(TR)
def near(tok,t,k=1):
    c={w for w in re.findall(r'[\w.,°\']*\d[\w.,°\']*',t)}; return difflib.get_close_matches(tok,c,2,.75)
def v(i,mx=6):
    x=N[i]; t=re.sub(r'\s+',' ',re.sub(r'([A-Za-z0-9])-\s*\n\s*([a-z0-9])',r'\1\2',x['text'])).translate(TR); out=[f"## {i} {x['name']} r{x['ref']} p{x['page']}-{x['end']}"]; seen=set(); n=0
    for l,f,k,raw in dict.fromkeys(x['F']):
        if k=='code': continue
        if n>=mx: out.append(f'   +{len(set(x["F"]))-n} more'); break
        if k=='code' : 
            if 'code' in seen: continue
            seen.add('code')
        n+=1; s=st(x['primary'] if f=='p' else x['secondary']); r0=raw.split('~')[0]; m=re.search(re.escape(r0),fo(s) if k in('word','date') else s); a=s[max(0,m.start()-50):m.end()+22] if m else ''
        pc=''
        if k in('number','code'):
            g=near(re.findall(r'\d[\d.,]*$',raw)[0],t) if re.findall(r'\d[\d.,]*$',raw) else []
        elif k=='word' and '~' in raw: g=[raw.split('~')[1]]
        else: g=[]
        T=fo(t)
        # context: use the three words before the finding in AntCat
        if a and not g:
            w=sorted([q for q in re.findall(r'[a-z]{5,}',fo(s[max(0,m.start()-75):m.start()])) if q in T and q not in STOP],key=lambda q:T.count(q))[:1]; g=w
        for q in g[:1]:
            y=[z.start() for z in re.finditer(re.escape(fo(q)),T)]
            H=re.search('holotype',T); h=H.start() if H else 0
            if y: p=min(y,key=lambda z:abs(z-h)) ; pc=T[max(0,p-60):p+110]
        out.append(f' {l}{f} {k}: {raw} | A: {a} | P: {pc}')
    print('\n'.join(out))
if __name__=='__main__':
    for i in sys.argv[1:]: v(i)
