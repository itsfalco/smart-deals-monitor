import json, re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse

STORES = {'Lidl':'lidl.pt','Continente':'continente.pt','Pingo Doce':'pingodoce.pt','ALDI':'aldi.pt','Auchan':'auchan.pt','Intermarche':'intermarche.pt'}
REQUIRED = ('supermarket','product','price','unit','valid_from','valid_until','source_url','location')

def normalize(row):
    if not isinstance(row,dict): raise ValueError('record is not object')
    missing=[k for k in REQUIRED if row.get(k) in (None,'')]
    if missing: raise ValueError('missing: '+', '.join(missing))
    store=row['supermarket']
    if store not in STORES: raise ValueError('unknown supermarket')
    product=str(row['product']).strip()
    if len(product)<3 or len(product)>180: raise ValueError('invalid product')
    try: price=Decimal(str(row['price']))
    except InvalidOperation: raise ValueError('invalid price')
    if not price.is_finite() or not Decimal('0.01')<=price<=Decimal('10000'): raise ValueError('price out of bounds')
    if price.as_tuple().exponent < -2: raise ValueError('more than two decimal places')
    start=date.fromisoformat(str(row['valid_from'])); end=date.fromisoformat(str(row['valid_until']))
    if end<start or (end-start).days>45: raise ValueError('invalid campaign period')
    u=urlparse(str(row['source_url']))
    host=(u.hostname or '').lower(); allowed=STORES[store]
    if u.scheme!='https' or not (host==allowed or host.endswith('.'+allowed)) or u.username or u.password: raise ValueError('source domain mismatch')
    unit=str(row['unit']).strip().lower()
    if unit not in ('kg','l','unidade','embalagem'): raise ValueError('unsupported unit')
    loc=str(row['location']).strip()
    if not 2<=len(loc)<=100: raise ValueError('invalid location')
    plus=row.get('loyalty_required')
    if plus not in (True,False,None): raise ValueError('loyalty_required must be true, false or null')
    if row.get('verified') is not True: raise ValueError('not verified')
    evidence=row.get('evidence')
    if not isinstance(evidence,dict) or not evidence.get('validity') or not evidence.get('price'):
        raise ValueError('missing price/validity evidence')
    return {'id':f'{store.lower().replace(" ","-")}:{row.get("product_id") or product.casefold()}:{start}:{loc.casefold()}',
            'supermarket':store,'product':product,'price':float(price),'unit':unit,
            'package':str(row.get('package','')).strip(),'valid_from':start.isoformat(),'valid_until':end.isoformat(),
            'location':loc,'source_url':str(row['source_url']),'loyalty_required':plus,
            'verified':True,'evidence':{'price':str(evidence['price'])[:400],'validity':str(evidence['validity'])[:400]},
            'product_id':str(row.get('product_id',''))}

def build(inputs,output,report):
    today=date.today(); valid=[]; rejected=[]; stats={s:{'input':0,'published':0,'rejected':0,'expired':0} for s in STORES}
    for filename in inputs:
        payload=json.loads(Path(filename).read_text(encoding='utf-8'))
        if not isinstance(payload,list): raise ValueError(f'{filename}: expected JSON array')
        for index,row in enumerate(payload):
            store=row.get('supermarket') if isinstance(row,dict) else None
            if store in stats: stats[store]['input']+=1
            try:
                item=normalize(row)
                if item['valid_until']<today or item['valid_from']>today:
                    stats[item['supermarket']]['expired']+=1; continue
                valid.append(item)
            except (ValueError,TypeError,KeyError) as exc:
                rejected.append({'file':str(filename),'index':index,'store':store,'reason':str(exc)})
                if store in stats:stats[store]['rejected']+=1
    dedup={x['id']:x for x in valid}
    offers=sorted(dedup.values(),key=lambda x:(x['supermarket'],x['product'].casefold()))
    for x in offers:stats[x['supermarket']]['published']+=1
    output=Path(output);report=Path(report)
    output.parent.mkdir(parents=True,exist_ok=True);report.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps({'updated_at':datetime.now(timezone.utc).isoformat(),'offers':offers},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    report.write_text(json.dumps({'stores':stats,'rejected':rejected,'published':len(offers)},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return len(offers)
