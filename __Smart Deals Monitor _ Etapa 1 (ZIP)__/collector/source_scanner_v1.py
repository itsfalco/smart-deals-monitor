#!/usr/bin/env python3
"""Read-only diagnostics for supermarket flyer pages. No scraping of products, no publishing."""
import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

SOURCES = {
    'Lidl': 'https://www.lidl.pt/c/folhetos/s10020672',
    'Continente': 'https://folhetos.continente.pt/',
    'Pingo Doce': 'https://www.pingodoce.pt/folhetos/',
    'ALDI': 'https://www.aldi.pt/folheto/esta-semana.html',
    'Auchan': 'https://www.auchan.pt/',
    'Intermarche': 'https://www.intermarche.pt/',
}
PRICE = re.compile(r'(?<!\d)\d{1,4}[,.]\d{2}\s*(?:€|EUR)|€\s*\d{1,4}[,.]\d{2}', re.I)
DATES = re.compile(r'\b\d{1,2}[./-]\d{1,2}(?:[./-]20\d{2})?\b')

def allowed(url, source):
    u, root = urlparse(url), urlparse(source)
    host, base = (u.hostname or '').lower(), (root.hostname or '').lower()
    return u.scheme == 'https' and not u.username and not u.password and (host == base or host.endswith('.' + base))

def scan(page, store, url):
    result = {'store':store, 'url':url, 'status':'unknown', 'http_status':None,
              'title':None, 'html_price_markers':0, 'rendered_price_markers':0,
              'date_markers':0, 'pdf_links':[], 'candidate_flyer_links':[],
              'rendered_text_length':0, 'javascript_difference':False, 'warnings':[]}
    if not allowed(url,url):
        result['status']='invalid_source'; return result
    try:
        response = page.goto(url,wait_until='domcontentloaded',timeout=30000)
        result['http_status'] = response.status if response else None
        if not response or response.status >= 400:
            result['status']='http_error'; return result
        html = page.content()
        result['html_price_markers']=len(PRICE.findall(html))
        page.wait_for_timeout(1500)
        text=page.locator('body').inner_text(timeout=12000)
        result['title']=page.title()[:180]
        result['rendered_text_length']=len(text)
        result['rendered_price_markers']=len(PRICE.findall(text))
        result['date_markers']=len(DATES.findall(text))
        result['javascript_difference']=abs(result['rendered_price_markers']-result['html_price_markers'])>5
        links=page.locator('a[href]').evaluate_all('(a)=>a.map(x=>({href:x.href,text:(x.innerText||"").trim().slice(0,80)}))')
        for link in links:
            href=link['href']; label=link['text']
            if not allowed(href,url): continue
            clean=href.split('#')[0].split('?')[0]
            if re.search(r'\.pdf$',clean,re.I):
                if clean not in result['pdf_links']: result['pdf_links'].append(clean)
            if re.search(r'folhet|catalog|promo|campanha|revista',clean+' '+label,re.I):
                if clean not in result['candidate_flyer_links']:result['candidate_flyer_links'].append(clean)
        result['pdf_links']=result['pdf_links'][:20]
        result['candidate_flyer_links']=result['candidate_flyer_links'][:30]
        result['status']='inspected'
    except Exception as exc:
        result['status']='error'; result['warnings'].append(f'{type(exc).__name__}: {str(exc)[:250]}')
    return result

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--output',default='diagnostics/source-scan-v1.json')
    ap.add_argument('--config',help='Optional JSON object of supermarket name to official starting URL')
    args=ap.parse_args()
    sources=json.loads(Path(args.config).read_text(encoding='utf-8')) if args.config else SOURCES
    if not isinstance(sources,dict):ap.error('config must be a JSON object')
    from playwright.sync_api import sync_playwright
    report={'scanned_at':datetime.now(timezone.utc).isoformat(),'purpose':'source discovery only',
            'published':False,'notes':['Price/date marker counts do not verify offers or validity.',
            'No PDFs downloaded and no offers exported.'],'sources':[]}
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        context=browser.new_context(locale='pt-PT',timezone_id='Europe/Lisbon',user_agent='SmartDealsSourceScanner/1.0 (research; no bulk extraction)')
        page=context.new_page()
        for store,url in sources.items():
            report['sources'].append(scan(page,store,url))
        browser.close()
    out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'inspected':sum(s['status']=='inspected' for s in report['sources']),
                      'total':len(report['sources']),'errors':[s['store'] for s in report['sources'] if s['status']!='inspected'],
                      'output':str(out),'published':False},ensure_ascii=False))

if __name__=='__main__':main()
