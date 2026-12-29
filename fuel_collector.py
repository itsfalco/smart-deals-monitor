#!/usr/bin/env python3
"""DGEG nationwide snapshot, preserving last good file on failure."""
import argparse,datetime,json,re,time
from pathlib import Path
import requests
URL='https://precoscombustiveis.dgeg.gov.pt/api/PrecoComb/PesquisarPostos'
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--output',default='site/data/fuel.json');args=ap.parse_args()
 s=requests.Session();allrows=[];seen=set()
 for page in range(1,351):
  response=s.get(URL,params={'qtdPorPagina':50,'pagina':page},timeout=30);response.raise_for_status();obj=response.json()
  if not obj.get('status'):raise RuntimeError('DGEG did not return success')
  rows=obj.get('resultado',[])
  if not rows:break
  for x in rows:
   if x.get('Combustivel') not in ('Gasóleo simples','Gasolina simples 95'):continue
   try:price=float(re.search(r'\d+[,.]\d+',x['Preco']).group().replace(',','.'))
   except (AttributeError,KeyError,TypeError):continue
   key=(x.get('Id'),x.get('Combustivel'))
   if key in seen:continue
   seen.add(key)
   allrows.append({k:x.get(k) for k in ('Id','Nome','Municipio','Combustivel','Marca','Morada','DataAtualizacao','Latitude','Longitude')}|{'valor':price})
  if len(rows)<50:break
  time.sleep(.1)
 if not allrows:raise RuntimeError('No valid rows; existing snapshot preserved')
 out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True)
 out.write_text(json.dumps({'updated_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source':URL,'stations':allrows},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps({'status':'ok','stations':len(allrows),'municipalities':len(set(x['Municipio'] for x in allrows)),'output':str(out)}))
if __name__=='__main__':main()
