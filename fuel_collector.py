#!/usr/bin/env python3
"""Read-only DGEG snapshot for family comparison; no credentials."""
import json,datetime,re,argparse
from pathlib import Path
import requests
URL='https://precoscombustiveis.dgeg.gov.pt/api/PrecoComb/PesquisarPostos'
def main():
 p=argparse.ArgumentParser();p.add_argument('--output',default='site/data/fuel.json');a=p.parse_args()
 s=requests.Session();all_rows=[];page=1
 while page<=350:
  r=s.get(URL,params={'qtdPorPagina':50,'pagina':page},timeout=30);r.raise_for_status();j=r.json()
  if not j.get('status'):raise RuntimeError('DGEG status not successful')
  rows=j.get('resultado',[])
  if not rows:break
  all_rows.extend(rows)
  if len(rows)<50:break
  page+=1
 stations=[];seen=set()
 for x in all_rows:
  if x.get('Combustivel') not in ('Gasóleo simples','Gasolina simples 95'):continue
  if x.get('Municipio') not in ('Grândola','Santiago do Cacém','Alcácer do Sal','Sines','Setúbal','Portimão','Faro'):continue
  try:v=float(re.search(r'\d+[,.]\d+',x['Preco']).group().replace(',','.'))
  except (AttributeError,KeyError,TypeError):continue
  key=(x.get('Id'),x.get('Combustivel'))
  if key in seen:continue
  seen.add(key)
  stations.append({k:x.get(k) for k in ('Id','Nome','Municipio','Combustivel','Marca','Morada','DataAtualizacao','Latitude','Longitude')}|{'valor':v})
 if not stations:raise RuntimeError('No valid fuel rows; preserve existing snapshot')
 out=Path(a.output);out.parent.mkdir(parents=True,exist_ok=True)
 out.write_text(json.dumps({'updated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source':URL,'stations':stations},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps({'status':'ok','stations':len(stations),'output':str(out)}))
if __name__=='__main__':main()
