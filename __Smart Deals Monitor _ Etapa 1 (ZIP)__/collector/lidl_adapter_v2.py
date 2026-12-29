#!/usr/bin/env python3
"""Smart Deals: Lidl Playwright V2 pilot. Read-only, never publishes offers.
Run in collector/: python lidl_adapter_v2.py --max-products 10
Output: console JSON + diagnostics/lidl-v2-report.json.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlparse

HOME='https://www.lidl.pt/'
HOST='www.lidl.pt'
PRODUCT=re.compile(r'^/p/[^/]+/p\d+/?$')
CAMPAIGN=re.compile(r'^/c/store/promocoes-da-semana-[^/]+/a\d+/?$')

def links_from(page, pattern):
    found=[]
    for link in page.locator('a[href]').evaluate_all('(els) => els.map(e => e.href)'):
        u=urlparse(link)
        if u.scheme=='https' and u.hostname==HOST and pattern.match(u.path):
            clean=u._replace(query='',fragment='').geturl()
            if clean not in found:found.append(clean)
    return found

def open_page(page,url):
    if urlparse(url).hostname!=HOST:raise ValueError('Only official Lidl pages permitted')
    response=page.goto(url,wait_until='domcontentloaded',timeout=30000)
    if not response or response.status>=400:raise RuntimeError('Page unavailable: '+str(response.status if response else 'no response'))
    page.locator('body').wait_for(state='visible',timeout=10000)
    return response.status

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--max-products',type=int,default=10)
    parser.add_argument('--campaign',default='auto',help='Official Lidl campaign URL or auto')
    parser.add_argument('--diagnostics',default='diagnostics/lidl-v2-report.json')
    args=parser.parse_args()
    if not 1<=args.max_products<=20:parser.error('max-products must be 1..20')
    report={'observed_at':datetime.now(timezone.utc).isoformat(),'status':'not_started',
            'campaign':None,'product_links':[],'pages':[],'warnings':[],'published':False}
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            context=browser.new_context(locale='pt-PT',timezone_id='Europe/Lisbon',viewport={'width':1280,'height':900})
            page=context.new_page()
            open_page(page,HOME)
            campaigns=links_from(page,CAMPAIGN)
            campaign=campaigns[0] if args.campaign=='auto' and campaigns else args.campaign
            if campaign=='auto':raise RuntimeError('No current campaign link in rendered homepage')
            if urlparse(campaign).hostname!=HOST:raise ValueError('Invalid campaign host')
            report['campaign']=campaign
            open_page(page,campaign)
            try:
                page.locator('a[href*="/p/"]').first.wait_for(state='attached',timeout=12000)
            except Exception:
                report['warnings'].append('No product anchor appeared after rendering; campaign may use another content format.')
            links=links_from(page,PRODUCT)[:args.max_products]
            report['product_links']=links
            for url in links:
                try:
                    open_page(page,url)
                    # Diagnostic only: capture text to help design a source-faithful parser.
                    title=page.locator('h1').first.inner_text(timeout=5000).strip()
                    body=page.locator('body').inner_text(timeout=5000)
                    report['pages'].append({'url':url,'title':title[:180],
                                            'has_lidl_plus':'Lidl Plus' in body,
                                            'has_price_marker':bool(re.search(r'\b\d+[.,]\d{2}\b',body)),
                                            'has_validity_marker':bool(re.search(r'Disponível na loja|válid[oa]',body,re.I)),
                                            'preview':body[:800]})
                except Exception as exc:
                    report['warnings'].append(f'Product failed: {url}: {type(exc).__name__}: {exc}')
            report['status']='links_found' if links else 'no_product_links'
            context.close();browser.close()
    except Exception as exc:
        report['status']='error';report['warnings'].append(f'{type(exc).__name__}: {exc}')
    finally:
        path=Path(args.diagnostics);path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps({'status':report['status'],'campaign':report['campaign'],
                          'product_links':len(report['product_links']),'pages_inspected':len(report['pages']),
                          'warnings':report['warnings'],'diagnostics':str(path),
                          'published':False},ensure_ascii=False,indent=2))
    return 0 if report['status']=='links_found' else 1
if __name__=='__main__':raise SystemExit(main())
