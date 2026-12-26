#!/usr/bin/env python3
"""
page_status.py -- a status for every page and paper of the Mac literature library: can its text stand as evidence?

  1 modern text   the PDF's own text, from 2000 on: 0 wrong words in 45 lines read by eye (26 Dec 2026)
  2 good, 2b fair finds and reads the passage; names, numbers and signs are checked on the image (3 to 4 wrong words in 100)
  3               read the image       4 little or no text
Known words = share of the letters of words of four letters or more that stand in lexicon.tsv.

  cd ~/antcat/literature/evidence_<date> && python3 page_status.py COPY_OF_library.sqlite
Reads ../reocr_20261224/lexicon.tsv and ../name_ledger/ledger_20261224_v7.tsv; writes page_status.tsv and paper_status.tsv here.
"""
import sqlite3,re,csv,collections,sys
db=sqlite3.connect(sys.argv[1]);L={l.split('\t')[0] for l in open('../reocr_20261224/lexicon.tsv',encoding='utf-8')}
WORD=re.compile(r'[^\W\d_]{4,}');Y={a:(int(str(b)[:4]) if b else 0,c) for a,b,c in db.execute('select ref_id,year,citation from refs')}
M={(a,b):(m,l) for a,b,m,l in db.execute('select ref_id,page,method,lang from pages')}
D=collections.defaultdict(list)
for r in csv.DictReader(open('../name_ledger/ledger_20261224_v7.tsv'),delimiter='\t'):
  if r['pdf_page'].isdigit(): D[int(r['pdf_ref_id'] or r['ref_id']),int(r['pdf_page'])].append(r['name'])
T={}
for t,r,p in db.execute('select text,ref_id,page from pages_fts'):
  k=(int(r),int(p))
  letters=len(re.findall(r'[^\W\d_]',t))
  if k in T and T[k][0]>=letters: continue
  w=[x.lower() for x in WORD.findall(t)];tot=sum(map(len,w));kn=sum(len(x) for x in w if x in L)
  o=len(re.findall('[а-яѣіїєґђјљњћџ\u3040-\u30ff\u4e00-\u9fff]',t))
  T[k]=(letters,(kn/tot if tot else 0),o>.3*max(1,letters))
W=csv.writer(open('page_status.tsv','w',newline='',encoding='utf-8'),delimiter='\t',lineterminator='\n');W.writerow('ref_id page year status known_words method description_page'.split())
C=collections.Counter();P=collections.defaultdict(collections.Counter);PD=collections.defaultdict(collections.Counter)
for k,(m,l) in sorted(M.items()):
  y=Y[k[0]][0];le,s,other=T.get(k,(0,0,False))
  if m=='missing' or le<150: st='4 little or no text'
  elif other: st='2 Cyrillic, Chinese or Japanese, not scored'
  elif s>=.85: st='1 modern text' if y>=2000 and (m=='text layer' or 'text layer' in (l or '')) else '2 good'
  elif s>=.7: st='2b fair'
  else: st='3 read the image'
  d=k in D;C[st,'desc' if d else 'other']+=1;P[k[0]][st[0]]+=1
  if d: PD[k[0]][st[:2].strip()]+=1
  W.writerow([*k,y,st,round(s,2),m,int(d)])
W=csv.writer(open('paper_status.tsv','w',newline='',encoding='utf-8'),delimiter='\t',lineterminator='\n');W.writerow('ref_id citation year pages status1 status2 status3 status4 description_pages description_pages_to_read_from_image'.split())
for r,c in sorted(P.items()): W.writerow([r,Y[r][1],Y[r][0],sum(c.values()),c['1'],c['2'],c['3'],c['4'],sum(PD[r].values()),PD[r]['3']+PD[r]['4']])
for a,b in sorted(C.items()): print(*a,b)
bad=[(k,D[k]) for k in D if k in M and T.get(k,(0,0,0))[1]<.7 and not T.get(k,(0,0,0))[2]]
print(len(bad),'description pages below fair',collections.Counter(Y[k[0]][1][:35] for k,_ in bad).most_common(25))
