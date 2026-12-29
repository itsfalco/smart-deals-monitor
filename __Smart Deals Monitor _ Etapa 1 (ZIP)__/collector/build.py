"""Step 1: validated curated input -> stable public JSON. No scraping is claimed."""
import json, hashlib
from datetime import date, datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
INPUT=ROOT/'config'/'verified_offers.json'
OUTPUT=ROOT/'site'/'data'/'offers.json'
VALID_UNITS={'unidade','kg','L'}

def build():
    raw=json.loads(INPUT.read_text(encoding='utf-8'))
    if not isinstance(raw,list): raise ValueError('Expected list of verified offers')
    rows=[]; seen=set()
    for i,r in enumerate(raw,1):
        try:
            store=str(r['store']).strip(); product=str(r['product']).strip()
            price=float(r['price']); unit=str(r['unit']); expires=str(r['expires'])
            source=str(r['source_url']).strip(); observed=str(r['observed_at'])
            if not store or not product or not (0<price<100000) or unit not in VALID_UNITS: raise ValueError('invalid offer')
            date.fromisoformat(expires);date.fromisoformat(observed)
            if not source.startswith('https://'): raise ValueError('source must be HTTPS')
            if expires<date.today().isoformat():continue
            area=str(r.get('area','PT')).strip() or 'PT'
            key='|'.join([store.casefold(),product.casefold(),unit,expires,area])
            if key in seen:raise ValueError('duplicate product/store/period')
            seen.add(key)
            rows.append(dict(id=hashlib.sha256(key.encode()).hexdigest()[:16],store=store,product=product,price=round(price,2),unit=unit,expires=expires,source_url=source,observed_at=observed,area=area))
        except (KeyError,ValueError,TypeError) as exc:raise ValueError(f'Invalid record #{i}: {exc}') from exc
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    payload={'schema_version':1,'generated_at':datetime.now(timezone.utc).isoformat(),'status':'ok' if rows else 'no_verified_offers','count':len(rows),'offers':sorted(rows,key=lambda x:(x['store'],x['product']))}
    OUTPUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'Published {len(rows)} verified offers')
if __name__=='__main__':build()
