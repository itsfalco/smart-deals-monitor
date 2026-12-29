#!/usr/bin/env python3
"""Conservative Lidl Portugal pilot adapter for Smart Deals Monitor.

Python 3.12, standard library only. By default, prints candidates and does NOT
modify the JSON. Only publish with --write after reviewing the results.

Reads a Lidl campaign URL, discovers product links, and parses individual product
pages. Dynamic JS campaigns may expose no links; in that case fail safely.
No OCR, no Lidl Plus authentication, no guessed expiry or price.
"""
from __future__ import annotations
import argparse
from datetime import date
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

HOST = 'www.lidl.pt'
DEFAULT_CAMPAIGN = 'auto'
PRICE = re.compile(r'^\d{1,4}[.,]\d{2}$')
DATES = re.compile(r'(\d{2})\.(\d{2})\.\s*(?:-|a|até)\s*(\d{2})\.(\d{2})\.?', re.I)
YEAR_DATES = re.compile(r'(\d{2})\.(\d{2})\.(\d{4})\s*(?:-|a|até)\s*(\d{2})\.(\d{2})\.(\d{4})', re.I)

class Page(HTMLParser):
    def __init__(self):
        super().__init__(); self.text=[]; self.links=[]; self.title=[]; self.in_h1=False
    def handle_starttag(self, tag, attrs):
        d=dict(attrs)
        if tag=='a' and d.get('href'): self.links.append(d['href'])
        if tag=='h1': self.in_h1=True
        if tag in ('p','div','h1','h2','span','li','br'): self.text.append('\n')
    def handle_endtag(self,tag):
        if tag=='h1':self.in_h1=False
    def handle_data(self,data):
        value=data.strip()
        if value:
            self.text.append(value)
            if self.in_h1:self.title.append(value)

def fetch(url):
    u=urlparse(url)
    if u.scheme!='https' or u.hostname!=HOST: raise ValueError('Only official www.lidl.pt HTTPS URLs allowed')
    req=Request(url,headers={'User-Agent':'SmartDealsResearch/0.1 (+personal non-commercial pilot)','Accept':'text/html'})
    with urlopen(req,timeout=18) as response:
        if response.status!=200:raise ValueError('HTTP '+str(response.status))
        content=response.read(2_000_001)
        if len(content)>2_000_000:raise ValueError('HTML too large')
        if 'html' not in response.headers.get('Content-Type',''):raise ValueError('Not HTML')
        return content.decode('utf-8','replace')

def page(html):
    p=Page();p.feed(html);return p

def discover(html,base,limit):
    p=page(html); links=[]
    for href in p.links:
        url=urljoin(base,href)
        u=urlparse(url)
        if u.hostname==HOST and re.search(r'/p/[^/]+/p\d+',u.path) and url not in links:
            links.append(url)
    return links[:limit]

def expiry(lines,year):
    text=' '.join(lines)
    match=YEAR_DATES.search(text)
    if match:
        _,_,_,d,m,y=map(int,match.groups());return date(y,m,d).isoformat()
    match=DATES.search(text)
    if not match:return None
    d1,m1,d2,m2=map(int,match.groups())
    # Without explicit year, do not guess across the year boundary.
    if m2<m1:return None
    return date(year,m2,d2).isoformat()

def parse_product(html,url,year):
    p=page(html)
    lines=[x.strip() for x in p.text if x.strip()]
    title=' '.join(p.title).strip()
    if not title or len(title)>160:return None,'missing product title'
    end=expiry(lines,year)
    if not end:return None,'expiry not explicit or crosses year boundary'
    if end<date.today().isoformat():return None,'expired'
    # Prices must be adjacent to a known offer marker; never take the first number on page.
    price=None; plus=False
    for i,line in enumerate(lines):
        if line.lower() in ('com lidl plus','pvp recomendado','pvp recomendado:'):
            candidates=[x for x in lines[i+1:i+7] if PRICE.fullmatch(x)]
            if candidates:
                price=float(candidates[-1].replace(',','.'))
                plus=(line.lower()=='com lidl plus')
                break
    if price is None:return None,'no unambiguous promotional price'
    # Store the actual package price as a per-item price; do not mislabel as EUR/kg.
    return {'store':'Lidl','product':title,'price':price,'unit':'unidade',
            'expires':end,'source_url':url,'observed_at':date.today().isoformat(),
            'area':'PT','lidl_plus':plus},None

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--campaign',default=DEFAULT_CAMPAIGN)
    ap.add_argument('--year',type=int,default=date.today().year,help='Year for explicit DD.MM ranges; verify before use')
    ap.add_argument('--max-products',type=int,default=10)
    ap.add_argument('--write',action='store_true',help='Overwrite config/verified_offers.json with validated current offers')
    ap.add_argument('--output',default='config/verified_offers.json')
    args=ap.parse_args(argv)
    if not 1<=args.max_products<=30:ap.error('--max-products must be 1..30')
    try:
        campaign=args.campaign
        if campaign=='auto':
            home=page(fetch('https://www.lidl.pt/'))
            candidates=[urljoin('https://www.lidl.pt/',x) for x in home.links if '/c/store/promocoes-da-semana-' in x]
            if not candidates:raise ValueError('Could not discover current Lidl campaign from homepage')
            campaign=candidates[0]
        print('Campaign:',campaign,file=sys.stderr)
        links=discover(fetch(campaign),campaign,args.max_products)
        if not links:raise ValueError('No product links in campaign HTML. Dynamic page: requires a different, reviewed adapter.')
        offers=[]; rejected=[]
        for url in links:
            try:
                record,reason=parse_product(fetch(url),url,args.year)
                if record:offers.append(record)
                else:rejected.append({'url':url,'reason':reason})
            except Exception as exc:rejected.append({'url':url,'reason':str(exc)})
            time.sleep(.4)
        print(json.dumps({'discovered':len(links),'accepted':len(offers),'rejected':rejected,'offers':offers},ensure_ascii=False,indent=2))
        if not offers:raise ValueError('No validated offers. Existing JSON preserved.')
        if args.write:
            out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True)
            # Build script accepts extra metadata and removes it in public JSON.
            out.write_text(json.dumps(offers,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            print('Saved',out)
    except Exception as exc:
        print('Collector stopped safely:',exc,file=sys.stderr)
        return 1
    return 0
if __name__=='__main__':raise SystemExit(main())
