#!/usr/bin/env python3
"""Lidl V3: parse product previews with validation. Diagnostic-only, no publication.
Works with V2 diagnostics JSON; optional explicitly verified campaign dates.
Run: python collector/lidl_adapter_v3.py --report lidl-v2-report.json
"""
import argparse
from datetime import date
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re

MONEY=re.compile(r'^\d{1,4}[.,]\d{2}$')
PERCENT=re.compile(r'^-\d{1,2}%$')
ID=re.compile(r'/p(\d+)$')

def parse(item,valid_from=None,valid_to=None):
    lines=[s.strip() for s in item.get('preview','').splitlines() if s.strip()]
    title=item.get('title','').strip()
    url=item.get('url','')
    if not title or not url.startswith('https://www.lidl.pt/p/') or not ID.search(url):
        return None,'missing title or valid official URL'
    try:i=lines.index(title)
    except ValueError:return None,'title not found in page text'
    segment=lines[i+1:i+9]
    prices=[(n,Decimal(s.replace(',','.'))) for n,s in enumerate(segment) if MONEY.fullmatch(s)]
    discounts=[(n,int(s[1:-1])) for n,s in enumerate(segment) if PERCENT.fullmatch(s)]
    if len(prices)!=2 or len(discounts)!=1:return None,'ambiguous prices or discount'
    (a,old),(b,new)=prices;pos,pct=discounts[0]
    if not(a<pos<b and new<old and old>0):return None,'price sequence invalid'
    calculated=(old-new)/old*100
    if abs(calculated-Decimal(pct))>Decimal('1.5'):return None,'discount does not reconcile'
    unitline=next((s for s in segment[b+1:] if s.startswith(('Vendido ao kg','Cada unid.','Emb.'))),None)
    if not unitline:return None,'missing package/unit'
    if unitline=='Vendido ao kg':unit='kg';package='1 kg'
    elif unitline=='Cada unid.':unit='unidade';package='1 unidade'
    else:unit='unidade';package=unitline.replace('Emb.','').strip()
    record={'store':'Lidl','product':title,'product_id':ID.search(url).group(1),
            'price':float(new),'previous_price':float(old),'discount_pct':pct,
            'unit':unit,'package':package,'source_url':url,
            'lidl_plus_required':None,'valid_from':valid_from,'expires':valid_to,
            'status':'pending_validity' if not(valid_from and valid_to) else 'candidate_for_review'}
    return record,None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report',required=True)
    p.add_argument('--valid-from',help='YYYY-MM-DD; only if verified from official campaign')
    p.add_argument('--valid-to',help='YYYY-MM-DD; only if verified from official campaign')
    p.add_argument('--output',default='diagnostics/lidl-v3-candidates.json')
    args=p.parse_args()
    if bool(args.valid_from)!=bool(args.valid_to):p.error('provide both dates or neither')
    if args.valid_from:
        start,end=date.fromisoformat(args.valid_from),date.fromisoformat(args.valid_to)
        if end<start:p.error('end before start')
    data=json.loads(Path(args.report).read_text(encoding='utf-8'))
    accepted=[];rejected=[]
    for item in data.get('pages',[]):
        result,reason=parse(item,args.valid_from,args.valid_to)
        if result:accepted.append(result)
        else:rejected.append({'url':item.get('url'),'reason':reason})
    out={'campaign':data.get('campaign'),'offers':accepted,'rejected':rejected,
         'published':False,'note':'Dates must be independently verified; Lidl Plus presence in footer is not proof of a condition.'}
    path=Path(args.output);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'candidates':len(accepted),'rejected':len(rejected),'published':False,'output':str(path)},ensure_ascii=False))
    return 0 if accepted else 1
if __name__=='__main__':raise SystemExit(main())
