#!/usr/bin/env python3
"""Blog 200% weekly factual highlights. No images/articles copied; no invented prices."""
import argparse, hashlib, json, re, time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

ROOT='https://blog200porcento.com/'
STORES={'continente':'Continente','lidl':'Lidl','aldi':'ALDI','pingo doce':'Pingo Doce'}
MONTHS={'janeiro':1,'fevereiro':2,'março':3,'marco':3,'abril':4,'maio':5,'junho':6,'julho':7,'agosto':8,'setembro':9,'outubro':10,'novembro':11,'dezembro':12}
RANGE=re.compile(r'(\d{1,2})\s+(?:de\s+)?([a-zç]+)(?:\s+de\s+(20\d{2}))?\s+(?:a|até|ao|[-–])\s+(\d{1,2})\s+(?:de\s+)?([a-zç]+)(?:\s+de\s+(20\d{2}))?',re.I)
EURO=re.compile(r'(?<!\d)(\d{1,4}[,.]\d{2})\s*€')

def safe(u):
 p=urlparse(u);return p.scheme=='https' and p.hostname in ('blog200porcento.com','www.blog200porcento.com') and not p.username and not p.password

def get(s,u):
 if not safe(u):raise ValueError('URL outside source')
 r=s.get(u,timeout=22,headers={'User-Agent':'Mozilla/5.0 (compatible; SmartDealsMonitor/2.0; metadata-only)'})
 r.raise_for_status();return BeautifulSoup(r.text,'html.parser')

def store(t):
 t=t.casefold()
 for k,v in STORES.items():
  if re.search(r'(?<!\w)'+re.escape(k)+r'(?!\w)',t):return v
 return None

def period(t,year):
 for m in RANGE.finditer(t.casefold()):
  a,ma,ya,b,mb,yb=m.groups()
  if ma not in MONTHS or mb not in MONTHS:continue
  try:
   sy=int(ya or year);ey=int(yb or sy+(MONTHS[mb]<MONTHS[ma]));x=date(sy,MONTHS[ma],int(a));y=date(ey,MONTHS[mb],int(b))
   if x<=y and (y-x).days<=65:return x.isoformat(),y.isoformat()
  except ValueError:pass
 return None,None

def region(t):
 t=t.casefold()
 for key,value in [('madeira','Madeira'),('açores','Açores'),('acores','Açores'),('lojas pequenas','Lojas pequenas'),('lojas médias','Lojas médias'),('lojas grandes','Lojas grandes'),('bom dia','Continente Bom Dia')]:
  if key in t:return value
 return 'Não especificado'

def links(soup):
 out=[]
 for a in soup.select('article a[href],h2 a[href],h3 a[href],.post a[href]'):
  u=urljoin(ROOT,a.get('href','')).split('#')[0]
  if safe(u) and re.search(r'-\d{5,}/?$',urlparse(u).path) and u not in out:out.append(u)
 return out

def highlights(root,url):
 out=[];seen=set()
 # Only self-contained, short text blocks. Never pair prices across unrelated elements.
 for node in root.select('li,p,tr'):
  if node.find(['li','p','tr']):continue
  text=' '.join(node.stripped_strings)
  if not 7<=len(text)<=185:continue
  prices=list(EURO.finditer(text))
  if len(prices)!=1:continue
  match=prices[0];label=text[:match.start()].strip(' :;•–-\t')
  label=re.sub(r'^[^\wÀ-ÿ]+','',label).strip()
  label=re.sub(r'(?i)^destaques?\s*:?\s*','',label).strip()
  if not 4<=len(label)<=115:continue
  if re.search(r'(?i)^(desconto|poupança|até|desde|preço|valor|folheto|promoções|campanha|válido)',label):continue
  if re.search(r'(?i)\b(\d+%|cartão|cupão)\b',text):continue
  value=float(match.group(1).replace(',','.'))
  if not 0<value<10000:continue
  key=(re.sub(r'\W+',' ',label.casefold()).strip(),value)
  if key in seen:continue
  seen.add(key);out.append({'product':label,'price':value,'currency':'EUR','price_type':'reported_highlight','source_url':url,'verified_by_retailer':False})
 return out[:35]

def extract(soup,url,today):
 h=soup.find('h1') or soup.find('h2') or soup.find('h3')
 if not h:return None
 title=h.get_text(' ',strip=True);brand=store(title)
 if not brand:return None
 body=soup.find('article') or soup.find('main') or soup
 lead=' '.join(p.get_text(' ',strip=True) for p in body.select('p')[:6])
 start,end=period(title+' '+lead,today.year)
 if not end:
  m=re.search(r'(\d{1,2})\s*(?:a|até|[-–])\s*(\d{1,2})\s+(?:de\s+)?([a-zç]+)(?:\s+de\s+(20\d{2}))?',title.casefold())
  if m and m.group(3) in MONTHS:
   try:
    a,b,month,year=m.groups();year=int(year or today.year+(MONTHS[month]<today.month));start=date(year,MONTHS[month],int(a)).isoformat();end=date(year,MONTHS[month],int(b)).isoformat()
   except ValueError:pass
 if not end or end<today.isoformat():return None
 offers=highlights(body,url)
 return {'id':hashlib.sha256(url.encode()).hexdigest()[:14],'store':brand,'title':title[:180],'source_url':url,'valid_from':start,'valid_until':end,'region':region(title),'offers':offers,'source':'Blog 200%','verification':'Fonte independente; confirmar na loja'}

def collect(max_posts=80,delay=.4):
 today=datetime.now(timezone.utc).date();s=requests.Session();urls=[];errors=[];previews={}
 # Broad discovery plus targeted supermarket categories; deduplicate before fetching.
 listing=[ROOT,'https://blog200porcento.com/tag/folhetos+da+semana']+[ROOT+'tag/'+t for t in ['continente','lidl','aldi','pingo+doce']]
 for u in listing:
  try:
   soup=get(s,u)
   for link in links(soup):
    if link not in urls:urls.append(link)
   for article in soup.select('article'):
    a=article.select_one('h2 a[href],h3 a[href],h1 a[href]')
    if not a:continue
    link=urljoin(ROOT,a.get('href','')).split('#')[0]
    if not safe(link):continue
    extracted=extract(article,link,today)
    if extracted and extracted['offers']:
     old=previews.get(link)
     if not old or len(extracted['offers'])>len(old['offers']):previews[link]=extracted
  except Exception as e:errors.append({'url':u,'error':str(e)[:160]})
  time.sleep(delay)
 campaigns=[];seen=set()
 for u in urls[:max_posts]:
  try:
   c=extract(get(s,u),u,today)
   if c and u in previews:
    known={(o['product'].casefold(),o['price']) for o in c['offers']}
    c['offers'] += [o for o in previews[u]['offers'] if (o['product'].casefold(),o['price']) not in known]
   if not c:c=previews.get(u)
   if c and c['id'] not in seen:campaigns.append(c);seen.add(c['id'])
  except Exception as e:errors.append({'url':u,'error':str(e)[:160]})
  time.sleep(delay)
 for u,c in previews.items():
  if c['id'] not in seen:campaigns.append(c);seen.add(c['id'])
 campaigns.sort(key=lambda c:(bool(c['offers']),c['valid_from']),reverse=True)
 return {'updated_at':datetime.now(timezone.utc).isoformat(),'source':'Blog 200%','campaigns':campaigns,'checked_posts':min(len(urls),max_posts),'errors':errors}

def main():
 p=argparse.ArgumentParser();p.add_argument('--max-posts',type=int,default=80);p.add_argument('--output',default='site/data/weekly.json');a=p.parse_args()
 if not 1<=a.max_posts<=150:p.error('max-posts must be 1..150')
 data=collect(a.max_posts);out=Path(a.output);out.parent.mkdir(parents=True,exist_ok=True)
 if not data['campaigns']:
  print(json.dumps({'status':'no_campaigns','checked_posts':data['checked_posts'],'errors':data['errors'][:4]}));raise SystemExit(2)
 # Preserve earlier verified candidates when a source changes layout and extraction regresses.
 if out.exists():
  try:
   previous=json.loads(out.read_text(encoding='utf-8'))
   by_url={c['source_url']:c for c in data['campaigns']}
   today=date.today().isoformat()
   for c in previous.get('campaigns',[]):
    if c.get('valid_until','')<today:continue
    if c.get('source_url') not in by_url:data['campaigns'].append(c)
    elif not by_url[c['source_url']]['offers'] and c.get('offers'):by_url[c['source_url']]['offers']=c['offers']
  except (ValueError,KeyError,TypeError):pass
 out.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 n=sum(len(c['offers']) for c in data['campaigns'])
 print(json.dumps({'status':'ok','campaigns':len(data['campaigns']),'highlights':n,'target_15_met':n>=15,'checked_posts':data['checked_posts'],'errors':len(data['errors']),'output':str(out)}))
if __name__=='__main__':main()
