import subprocess,re,html,unicodedata,sys,os,pickle
from PIL import Image,ImageDraw,ImageChops
exec(open('rows2.py').read()); N=pickle.load(open('cmp2.pkl','rb'))
exec(open('../review1_20261226/crop.py').read().split('def crop(')[0].split('\n',4)[4] if 0 else re.search(r'fo=lambda.*?(?=def crop)',open('../review1_20261226/crop.py').read(),re.S)[0])
CW={}
def W_(ref,p):
    if (ref,p) not in CW: CW[ref,p]=words(ref,p)
    return CW[ref,p]
def npages(ref): return int(re.search(r'Pages:\s+(\d+)',subprocess.run(['pdfinfo',f'../pdf/{ref}.pdf'],capture_output=True,text=True).stdout)[1])
def allhits(seq,q):
    q=fo(q); s='';pos=[]
    for k,w in enumerate(seq):
        for ch in fo(w[4]): s+=ch; pos.append(k)
    a=0; o=[]
    while (a:=s.find(q,a))>=0: o.append((pos[a],pos[a+len(q)-1])); a+=len(q)
    return s,pos,o
def crop(ref,p0,p1,hl,ctx,out,up=3,down=6):
    """hl: words to mark; ctx: words that must stand near (chosen from AntCat's text)"""
    best=None
    for p in range(p0,p1+1):
        try: W,H,Ls=W_(ref,p)
        except Exception: continue
        seq=[w for l in Ls for w in l]; s,pos,hh=allhits(seq,hl)
        for a,b in hh:
            near=fo(' '.join(w[4] for w in seq[max(0,a-60):b+60])); sc=sum(c in near for c in ctx)
            if best is None or sc>best[0]: best=(sc,p,a,b)
    if not best: return 'NOT FOUND'
    sc,p,a,b=best; W,H,Ls=W_(ref,p); seq=[w for l in Ls for w in l]; hs=seq[a:b+1]; a0=hs[0]; line=next(l for l in Ls if a0 in l)
    h=max(6,a0[3]-a0[1]); col=[l for l in Ls if l[-1][2]-l[0][0]>W*.18 and abs(l[0][0]-line[0][0])<W*.09]+[line]
    x0=min(l[0][0] for l in col); x1=max(l[-1][2] for l in col); y0=max(0,a0[1]-up*h*1.25-3); y1=min(H,max(w[3] for w in hs if w[0]<x1+5 and w[3]>=a0[1])+down*h*1.25)
    S=170/72; subprocess.run(['pdftoppm','-cropbox','-r','170','-f',str(p),'-l',str(p),'-png','-singlefile',f'../pdf/{ref}.pdf','/tmp/cr'],check=True)
    im=Image.open('/tmp/cr.png').convert('RGB'); ov=Image.new('RGB',im.size,'white'); d=ImageDraw.Draw(ov)
    for w in hs: d.rectangle([w[0]*S-3,w[1]*S-2,w[2]*S+3,w[3]*S+2],fill=(255,236,120))
    im=ImageChops.multiply(im,ov).crop((max(0,int((x0-7)*S)),int(y0*S),min(im.size[0],int((x1+7)*S)),int(y1*S)))
    im=im.quantize(48); im.save(out); return f'p{p} ctx{sc}/{len(ctx)} {im.size}'
if __name__=='__main__':
    st=lambda s:re.sub(r'\s+',' ',re.sub(r'\{[^}]*\}|<[^>]+>','',s)); only=set(sys.argv[1:]); bad=0; PGS=pickle.load(open('pages.pkl','rb')) if os.path.exists('pages.pkl') else {}
    for k,r in enumerate(R):
        i,kind,now,prop,why,hl=r[:6]
        if only and str(i) not in only: continue
        x=N[str(i)]; t=st(x['primary']+' || '+x['secondary'])
        if now not in t: print('NOW NOT IN ANTCAT',i,now); bad+=1; continue
        q=t.index(now); ctx=[c for c in dict.fromkeys(fo(w) for w in re.findall(r"[\w'’.\-]{4,}",t[max(0,q-160):q+len(now)+90])) if len(c)>3 and c not in('type','paratype','holotype','primary','secondary','locality','worker','workers','material','depository','same','data')][:24]
        out=f'img/r{k:03d}_{i}.png'
        if os.path.exists(out) and not only: continue
        e=crop(x['ref'],max(1,x['page']-1),x['end']+2,hl,ctx,out)
        if e=='NOT FOUND': e=crop(x['ref'],1,min(npages(x['ref']),450),hl,ctx,out)
        PGS[k]=e; pickle.dump(PGS,open('pages.pkl','wb')); print(k,i,x['name'],kind,'|',e,flush=True)
    print('bad',bad,'rows',len(R),'names',len({r[0] for r in R}))
