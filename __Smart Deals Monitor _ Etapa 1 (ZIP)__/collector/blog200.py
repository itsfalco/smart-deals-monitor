#!/usr/bin/env python3
"""Recolhe factos resumidos de publicações recentes do Blog 200%, sem copiar artigos ou imagens.
Os preços são informações reportadas por fonte independente, NÃO preços confirmados pela cadeia.
"""
import argparse
import hashlib
import json
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

ROOT='https://blog200porcento.com/'
STORES={'continente':'Continente','lidl':'Lidl','aldi':'ALDI','pingo doce':'Pingo Doce'}
MONTHS={'janeiro':1,'fevereiro':2,'março':3,'marco':3,'abril':4,'maio':5,'junho':6,'julho':7,'agosto':8,'setembro':9,'outubro':10,'novembro':11,'dezembro':12}
DATE_RANGE=re.compile(r'(\d{1,2})\s+(?:de\s+)?([a-zç]+)(?:\s+de\s+(20\d{2}))?\s+(?:a|até|ao|[-–])\s+(\d{1,2})\s+(?:de\s+)?([a-zç]+)(?:\s+de\s+(20\d{2}))?',re.I)
EURO=re.compile(r'(?<!\d)(\d{1,4}[,.]\d{2})\s*€')

def local_url(url):
 p=urlparse(url)
 return p.scheme=='https' and p.hostname=='blog200porcento.com' and not p.username and not p.password

def dates(text,year):
 for m in DATE_RANGE.finditer(text.lower()):
  a,ma,ya,b,mb,yb=m.groups()
  if ma not in MONTHS or mb not in MONTHS:continue
  try:
   sy=int(ya or year);ey=int(yb or sy+(MONTHS[mb]<MONTHS[ma]))
   start=date(sy,MONTHS[ma],int(a));end=date(ey,MONTHS[mb],int(b))
   if start<=end and (end-start).days<=65:return start.isoformat(),end.isoformat()
  except ValueError:pass
 return None,None

def store_from(text):
 t=text.casefold()
 for key,name in STORES.items():
  if re.search(r'(?<!\w)'+re.escape(key)+r'(?!\w)',t):return name
 return None

def region(text):
 t=text.casefold()
 for term,label in [('madeira','Madeira'),('açores','Açores'),('acores','Açores'),('lojas pequenas','Lojas pequenas'),('lojas médias','Lojas médias'),('lojas medias','Lojas médias'),('lojas grandes','Lojas grandes'),('bom dia','Continente Bom Dia')]:
  if term in t:return label
 return 'Não especificado'

def get(session,url):
 if not local_url(url):raise ValueError('external URL blocked')
 r=session.get(url,timeout=18,headers={'User-Agent':'SmartDealsMonitor/1.0 (small factual metadata fetch; contact site for reuse)'})
 r.raise_for_status()
 return BeautifulSoup(r.text,'html.parser')

def article_links(soup):
 links=[]
 for a in soup.select('h2 a[href], h3 a[href], article h1 a[href], article h2 a[href]'):
  url=urljoin(ROOT,a.get('href','')).split('#')[0]
  if local_url(url) and re.search(r'-\d{5,}$',urlparse(url).path) and url not in links:links.append(url)
 return links

def extract(soup,url,today):
 heading=soup.find('h1')
 if not heading:return None
 title=heading.get_text(' ',strip=True)
 store=store_from(title)
 if not store:return None
 main=soup.find('article') or soup.find('main') or soup
 # Restrict to lead paragraphs and explicit highlights. Avoid copying article body.
 paragraphs=[x.get_text(' ',strip=True) for x in main.select('p')][:12]
 bullets=[x.get_text(' ',strip=True) for x in main.select('li')][:30]
 source_text=' '.join([title]+paragraphs[:5])
 starts,ends=dates(source_text,today.year)
 if not ends:return None
 if date.fromisoformat(ends)<today:return None
 # Highlight bullet lines are most likely to pair one product with one price.
 # Accept only one explicit euro price and a short product label; no discount-only lines.
 candidates=[]
 for line in bullets:
  matches=EURO.findall(line)
  if len(matches)!=1 or len(line)>170:continue
  left=line[:EURO.search(line).start()].strip(' •:-–\t')
  left=re.sub(r'^[^\wÀ-ÿ]+','',left)
  if len(left)<4 or len(left)>110:continue
  price=float(matches[0].replace(',','.'))
  if price<=0:continue
  candidates.append({'product':left,'price':price,'currency':'EUR','price_type':'reported_highlight',
                     'source_url':url,'verified_by_retailer':False})
 unique={(c['product'].casefold(),c['price']):c for c in candidates}
 ident=hashlib.sha256(url.encode()).hexdigest()[:14]
 return {'id':ident,'store':store,'title':title[:180],'source_url':url,
         'valid_from':starts,'valid_until':ends,'region':region(title),
         'offers':list(unique.values())[:12], 'source':'Blog 200%',
         'verification':'Fonte independente; confirmar condições e preço na loja'}

def collect(max_posts=24,delay=.5):
 today=datetime.now(timezone.utc).date();session=requests.Session()
 listing=[ROOT,'https://blog200porcento.com/tag/folhetos+da+semana']
 for tag in ['continente','lidl','aldi','pingo+doce']:
  listing.append('https://blog200porcento.com/tag/'+tag)
 links=[];errors=[]
 for url in listing:
  try:
   soup=get(session,url)
   for link in article_links(soup):
    if link not in links:links.append(link)
  except Exception as e:errors.append({'url':url,'error':str(e)[:160]})
  time.sleep(delay)
 campaigns=[]
 for url in links[:max_posts]:
  try:
   campaign=extract(get(session,url),url,today)
   if campaign:campaigns.append(campaign)
  except Exception as e:errors.append({'url':url,'error':str(e)[:160]})
  time.sleep(delay)
 campaigns.sort(key=lambda x:(x['valid_until'],x['store']),reverse=True)
 return {'updated_at':datetime.now(timezone.utc).isoformat(),'source':'Blog 200%',
         'campaigns':campaigns,'errors':errors,'checked_posts':min(len(links),max_posts)}

def main():
 p=argparse.ArgumentParser()
 p.add_argument('--output',default='site/data/weekly.json')
 p.add_argument('--max-posts',type=int,default=24)
 args=p.parse_args()
 if not 1<=args.max_posts<=60:p.error('max-posts must be 1..60')
 data=collect(args.max_posts)
 path=Path(args.output);path.parent.mkdir(parents=True,exist_ok=True)
 # Fail closed: avoid wiping existing successful snapshot when no usable campaign is found.
 if not data['campaigns']:
  print(json.dumps({'status':'no_campaigns','checked_posts':data['checked_posts'],'errors':data['errors'][:4]}))
  raise SystemExit(2)
 path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps({'status':'ok','campaigns':len(data['campaigns']),'highlights':sum(len(c['offers']) for c in data['campaigns']), 'output':str(path)}))
if __name__=='__main__':main()
