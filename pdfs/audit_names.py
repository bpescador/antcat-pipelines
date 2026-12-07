import csv,os,re,html,unicodedata,collections,sys
csv.field_size_limit(10**9)
H=os.environ['HOME']+'/mnt/antcat'; L=H+'/literature'
def fold(s): return unicodedata.normalize('NFKD',s or '').encode('ascii','ignore').decode().lower()
def ref_range(full):
    m=re.search(r':\s*(\d+)\s*-\s*(\d+)\.?\s*$',full) or re.search(r'Pp\. (\d+)-(\d+) in:',full)
    return (int(m.group(1)),int(m.group(2))) if m else None
st={r['reference_id']:r for r in csv.DictReader(open(H+'/snapshots/pdf-status-20261207/pdfstatus_20261207_references_pdf_status.tsv'),delimiter='\t')}
desc=collections.defaultdict(list)
for r in csv.DictReader(open(H+'/taxonworks_sync/protonym_pages_20261114.tsv'),delimiter='\t'):
    desc[r['authorship_reference_id']].append((r['epithet'],r['authorship_pages'],r['protonym_name']))
pname={r['id']:r['name'] for r in csv.DictReader(open(H+'/snapshots/ngc-history-20261206/ngchist_20261206_protonyms.tsv'),delimiter='\t')}
hist=collections.defaultdict(set)
for r in csv.DictReader(open(H+'/snapshots/ngc-history-20261206/ngchist_20261206_history_items.tsv'),delimiter='\t'):
    if r['reference_id'] and r['protonym_id'] in pname: hist[r['reference_id']].add(pname[r['protonym_id']].split()[-1])
ids=sys.argv[1:]
c=collections.Counter(); flagged=[]
for rid in ids:
    d=f'{L}/pages/{rid}'
    if not os.path.isdir(d): c['not in library']+=1; continue
    pages=[fold(open(f'{d}/{f}',errors='replace').read()) for f in sorted(os.listdir(d)) if f.endswith('.txt')]
    alltext=' '.join(pages); full=html.unescape(st[rid]['full_reference']); rr=ref_range(full)
    def stem(e): e=fold(e); return e[:max(5,len(e)-2)]
    names=[e for e,_,_ in desc.get(rid,[])]; cited=[e for e in hist.get(rid,()) if e not in names]
    fn=sum(1 for e in names if stem(e) in alltext); fc=sum(1 for e in cited if stem(e) in alltext)
    onpage=0; tested=0
    if rr:
        for e,p,_ in desc.get(rid,[]):
            m=re.match(r'\d+',p or '')
            if not m: continue
            tested+=1; i=int(m.group())-rr[0]
            if any(0<=j<len(pages) and stem(e) in pages[j] for j in (i-2,i-1,i,i+1,i+2)): onpage+=1
    pn=''
    if rr and pages:
        a=re.search(r'(?<![\d.])'+str(rr[0])+r'(?!\d)',pages[0]) is not None or (len(pages)>1 and re.search(r'(?<![\d.])'+str(rr[0]+1)+r'(?!\d)',pages[1]) is not None)
        b=any(re.search(r'(?<![\d.])'+str(rr[1]-k)+r'(?!\d)',pages[-1-k]) for k in (0,1) if len(pages)>k)
        pn=('first ' if a else 'NOfirst ')+('last' if b else 'NOlast')
        c['printed first page number seen' if a else 'printed first page number not seen']+=1
    tot=len(names)+len(cited); found=fn+fc
    if tot: c['has names to test']+=1
    if names: c['describes names']+=1
    verdict='ok'
    if tot and found/tot<0.5: verdict='NAMES NOT FOUND'
    elif tested and onpage/tested<0.5: verdict='names not on the cited pages'
    elif pn.startswith('NOfirst') and pn.endswith('NOlast') and not tot: verdict='no page numbers, no names'
    c[verdict]+=1
    if verdict!='ok': flagged.append((verdict,rid,st[rid]['key'],f'described {fn}/{len(names)} cited {fc}/{len(cited)} on-page {onpage}/{tested}',pn,full[-80:]))
print(dict(c))
for f in sorted(flagged): print('  ',' | '.join(map(str,f))[:300])
