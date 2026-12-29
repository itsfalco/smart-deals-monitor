#!/usr/bin/env python3
"""Smart Deals Collector V2: four-store bounded discovery + candidate extraction.
Read-only. Never publishes unverified offers. Python 3.12 + Playwright.
"""
import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

SOURCES = {
 'Continente': {'home':'https://folhetos.continente.pt/','host':'folhetos.continente.pt','hint':r'/20\d\d/\d\d/'},
 'Lidl': {'home':'https://www.lidl.pt/c/folhetos/s10020672','host':'www.lidl.pt','hint':r'/l/pt/folhetos/'},
 'ALDI': {'home':'https://www.aldi.pt/folheto/esta-semana.html','host':'www.aldi.pt','hint':r'folheto|oferta|promo'},
 'Pingo Doce': {'home':'https://www.pingodoce.pt/folhetos/','host':'www.pingodoce.pt','hint':r'folhet|promocoes|promoções'},
}
PRICE = re.compile(r'(?<!\d)\d{1,4}[.,]\d{2}\s*(?:€|EUR)',re.I)
DATE = re.compile(r'\b\d{1,2}[./-]\d{1,2}(?:[./-]20\d{2})?\b')

def same_host(url,host):
 p=urlparse(url)
 return p.scheme=='https' and p.hostname==host and not p.username and not p.password

def product_nodes(data):
 if isinstance(data,list):
  for x in data:yield from product_nodes(x)
 elif isinstance(data,dict):
  if '@graph' in data:yield from product_nodes(data['@graph'])
  types=data.get('@type',[])
  if isinstance(types,str):types=[types]
  if 'Product' in types:yield data

def extract_products(page,store,host,source):
 candidates=[]
 for script in page.locator('script[type="application/ld+json"]').all_text_contents():
  try: data=json.loads(script)
  except (json.JSONDecodeError,TypeError):continue
  for node in product_nodes(data):
   offers=node.get('offers',{})
   if isinstance(offers,list):offers=offers[0] if offers else {}
   if not isinstance(offers,dict):continue
   name=node.get('name'); price=offers.get('price'); url=node.get('url') or offers.get('url') or source
   if not name or price is None or not same_host(str(url),host):continue
   try:
    amount=float(str(price).replace(',','.'))
    if not 0<amount<10000:continue
   except (ValueError,TypeError):continue
   candidates.append({'supermarket':store,'product':str(name)[:160],'price':amount,
      'currency':offers.get('priceCurrency'),'source_url':url,'observed_on':source,
      'valid_from':None,'valid_until':None,'loyalty_required':None,
      'verified':False,'status':'pending_evidence','method':'jsonld'})
 return candidates

def visit(page,url):
 r=page.goto(url,wait_until='domcontentloaded',timeout=25000)
 if not r or r.status>=400:raise RuntimeError('HTTP '+str(r.status if r else 'no response'))
 page.wait_for_timeout(900)
 text=page.locator('body').inner_text(timeout=12000)
 return {'title':page.title()[:160], 'price_markers':len(PRICE.findall(text)),
         'date_markers':len(DATE.findall(text)), 'text_length':len(text)}

def scan_store(page,store,cfg,max_pages,max_products):
 out={'supermarket':store,'home':cfg['home'],'status':'not_started','pages':[],
      'candidates':[],'warnings':[],'published':False}
 try:
  stats=visit(page,cfg['home'])
  out['pages'].append({'url':cfg['home'],**stats})
  links=page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)')
  discovered=[]
  for u in links:
   if same_host(u,cfg['host']) and re.search(cfg['hint'],urlparse(u).path,re.I):
    clean=u.split('#')[0].split('?')[0]
    if clean not in discovered and clean!=cfg['home']:discovered.append(clean)
  out['discovered_links']=discovered[:20]
  out['candidates']+=extract_products(page,store,cfg['host'],cfg['home'])
  for u in discovered[:max_pages-1]:
   try:
    stats=visit(page,u)
    out['pages'].append({'url':u,**stats})
    out['candidates']+=extract_products(page,store,cfg['host'],u)
   except Exception as e:out['warnings'].append(f'{u}: {type(e).__name__}: {str(e)[:130]}')
  unique={(x['source_url'],x['product']):x for x in out['candidates']}
  out['candidates']=list(unique.values())[:max_products]
  out['status']='candidates_found' if out['candidates'] else 'pages_inspected_no_verified_pairs'
 except Exception as e:
  out['status']='error';out['warnings'].append(f'{type(e).__name__}: {str(e)[:200]}')
 return out

def main():
 p=argparse.ArgumentParser()
 p.add_argument('--pages-per-store',type=int,default=3)
 p.add_argument('--max-products',type=int,default=10)
 p.add_argument('--output',default='diagnostics/four-store-v2-report.json')
 a=p.parse_args()
 if not 1<=a.pages_per_store<=5 or not 1<=a.max_products<=30:p.error('Limits: pages 1..5, products 1..30')
 report={'generated_at':datetime.now(timezone.utc).isoformat(),'stores':[],
         'offers':[],'published':False,'note':'Candidate discovery only. No price/validity pairing inferred from loose text.'}
 with sync_playwright() as p:
  browser=p.chromium.launch(headless=True)
  context=browser.new_context(locale='pt-PT',timezone_id='Europe/Lisbon')
  page=context.new_page()
  for store,cfg in SOURCES.items():
   report['stores'].append(scan_store(page,store,cfg,a.pages_per_store,a.max_products))
  browser.close()
 for store in report['stores']:
  report['offers'].extend(store['candidates'])
 path=Path(a.output);path.parent.mkdir(parents=True,exist_ok=True)
 path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps({'stores':{x['supermarket']:{'status':x['status'],'pages':len(x['pages']),'candidates':len(x['candidates'])} for x in report['stores']},
                   'total_candidates':len(report['offers']),'published':False,'output':str(path)},ensure_ascii=False))
if __name__=='__main__':main()
