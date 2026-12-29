#!/usr/bin/env python3
"""Auchan diagnostic collector V1. Read-only; never publishes offers.
Extracts structured Product/Offer JSON-LD and nearby product cards where possible.
Only explicit source data is recorded. Dates and promotional status remain unverified.
"""
import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

START = 'https://www.auchan.pt/pt/promocoes-auchan/'
DOMAIN = 'auchan.pt'

def official(url):
    p=urlparse(url)
    return p.scheme=='https' and (p.hostname==DOMAIN or (p.hostname or '').endswith('.'+DOMAIN)) and not p.username

def flatten(obj):
    if isinstance(obj,list):
        for x in obj:yield from flatten(x)
    elif isinstance(obj,dict):
        if '@graph' in obj:yield from flatten(obj['@graph'])
        typ=obj.get('@type',[])
        if isinstance(typ,str):typ=[typ]
        if 'Product' in typ:yield obj

def get_offers(product):
    offers=product.get('offers',{})
    if isinstance(offers,list):offers=offers[0] if offers else {}
    return offers if isinstance(offers,dict) else {}

def main():
    a=argparse.ArgumentParser()
    a.add_argument('--url',default=START)
    a.add_argument('--limit',type=int,default=10)
    a.add_argument('--output',default='diagnostics/auchan-v1-candidates.json')
    args=a.parse_args()
    if not official(args.url):a.error('Official Auchan HTTPS URL required')
    if not 1<=args.limit<=30:a.error('limit must be 1..30')
    report={'store':'Auchan','source_page':args.url,'observed_at':datetime.now(timezone.utc).isoformat(),
            'status':'not_started','products':[],'signals':{},'warnings':[],'published':False}
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            page=browser.new_page(locale='pt-PT',timezone_id='Europe/Lisbon')
            response=page.goto(args.url,wait_until='domcontentloaded',timeout=30000)
            if not response or response.status>=400:raise RuntimeError(f'HTTP {response.status if response else "no response"}')
            page.wait_for_timeout(2000)
            scripts=page.locator('script[type="application/ld+json"]').all_text_contents()
            report['signals']['jsonld_scripts']=len(scripts)
            found=[]
            for script in scripts:
                try:data=json.loads(script)
                except json.JSONDecodeError:continue
                for product in flatten(data):
                    offers=get_offers(product)
                    name=product.get('name')
                    price=offers.get('price')
                    url=product.get('url') or offers.get('url') or args.url
                    if not name or price is None or not official(url):continue
                    try:
                        price=float(str(price).replace(',','.'))
                        if not 0<price<10000:continue
                    except (TypeError,ValueError):continue
                    found.append({'supermarket':'Auchan','product':str(name)[:180],
                                  'price':price,'currency':offers.get('priceCurrency'),
                                  'source_url':url,'source_type':'product_jsonld',
                                  'valid_from':None,'valid_until':None,
                                  'loyalty_required':None,'promotion_confirmed':False,
                                  'verified':False,'status':'candidate_needs_validation'})
            # No broad regex over page text: avoids mismatching prices and products.
            unique={x['source_url']+'|'+x['product']:x for x in found}
            report['products']=list(unique.values())[:args.limit]
            report['signals']['structured_products']=len(unique)
            report['signals']['page_title']=page.title()[:160]
            report['signals']['visible_price_markers']=len(re.findall(r'\b\d{1,4}[,.]\d{2}\s*€',page.locator('body').inner_text(timeout=10000)))
            report['status']='candidates_found' if report['products'] else 'needs_dom_inspection'
            if not report['products']:
                report['warnings'].append('No structured product/price pairs; inspect actual product-card DOM before designing fallback.')
            browser.close()
    except Exception as exc:
        report['status']='error';report['warnings'].append(f'{type(exc).__name__}: {exc}')
    out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'status':report['status'],'candidates':len(report['products']),
                      'warnings':report['warnings'],'published':False,'output':str(out)},ensure_ascii=False))
    return 1 if report['status']=='error' else 0
if __name__=='__main__':raise SystemExit(main())
