import pickle,json,csv,random,collections,re
out=pickle.load(open('/tmp/proto.pkl','rb')); D={}
for l in open('taxonworks_sync/sync-20261221/completeness_20261221_20261221182013.jsonl'):
    d=json.loads(l)
    if d['group']=='species_group': D[str(d['protonym_id'])]=d
L={r['protonym_id']:r for r in csv.DictReader(open('literature/name_ledger/ledger_20261224_v7.tsv'),delimiter='\t')}
rows=[]
for pid,ref,found,s,ety,how,tt in out:
    d=D[pid]
    if d.get('etymology_taxt') or how!='heading': continue
    e=' '.join(ety.split()); w=(d['epithet'] or '').lower()
    rows.append((pid,d['name'],d['year'],ref,L[pid]['pdf_page'],'yes' if w[:5] in e.lower() else 'no','yes' if d.get('etymology_derivation') else 'no',e[:900]))
with open('literature/tagger_20261226/etymologies_found_field_empty.tsv','w',newline='') as f:
    w=csv.writer(f,delimiter='\t'); w.writerow('protonym_id name year pdf_ref_id description_pdf_page epithet_in_text antcat_derivation_present etymology_text'.split()); w.writerows(rows)
print(len(rows),collections.Counter(r[5] for r in rows),collections.Counter(r[6] for r in rows),'short',sum(len(r[7])<25 for r in rows),'over 700',sum(len(r[7])>700 for r in rows))
random.seed(11)
for r in random.sample(rows,30): print(r[0],r[1],r[2],'|',r[7][:230])
