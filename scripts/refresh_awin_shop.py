import csv, io, json, os, pathlib, urllib.request, zipfile, gzip, re, html, datetime
from urllib.parse import urlsplit, parse_qs
from decimal import Decimal
ROOT=pathlib.Path('affiliate-offers')
def clean_description(value):
 desc=html.unescape(value)
 desc=re.sub(r'<(style|script)\b[^>]*>.*?(?:</\1\s*>|$)',' ',desc,flags=re.I|re.S)
 desc=re.sub(r'<!--.*?-->',' ',desc,flags=re.S)
 desc=re.sub(r'/\*\s*RIT_DINING_PRODUCT_OPTIMISATION_START\s*\*/.*?/\*\s*RIT_DINING_PRODUCT_OPTIMISATION_END\s*\*/',' ',desc,flags=re.I|re.S)
 desc=re.sub(r'/\*.*?\*/',' ',desc,flags=re.S)
 # Strip leading raw CSS rules, retaining the following product prose.
 while True:
  cleaned=re.sub(r'^\s*(?:[.#@][^{}]*|[a-zA-Z][\w .#,:>+~\[\]="\-]*)\{[^{}]*\}\s*','',desc,count=1)
  if cleaned==desc: break
  desc=cleaned
 desc=' '.join(re.sub(r'<[^>]+>',' ',desc).split())
 # Avoid publishing residual stylesheet fragments as descriptions.
 if re.search(r'!important|\{\s*[\w-]+\s*:|RIT_DINING_PRODUCT_OPTIMISATION',desc,re.I): return ''
 return desc[:350]
def convert(raw, advertiser):
 if raw.startswith(b'PK'):
  with zipfile.ZipFile(io.BytesIO(raw)) as z:
   names=[n for n in z.namelist() if n.lower().endswith('.csv')]
   if len(names)!=1 or z.getinfo(names[0]).file_size>100_000_000: raise ValueError('Invalid ZIP')
   raw=z.read(names[0])
 elif raw.startswith(b'\x1f\x8b'):
  with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f: raw=f.read(100_000_001)
 if len(raw)>100_000_000: raise ValueError('Feed too large')
 csv.field_size_limit(10_000_000)
 rows=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
 if not {'advertiser_id','id','title','price','aw_deep_link','image_link','availability'}.issubset(rows.fieldnames or []): raise ValueError('Invalid headers')
 out=[]; seen=set()
 for x in rows:
  if x['advertiser_id']!=str(advertiser): raise ValueError('Unexpected advertiser')
  if x['availability']!='in_stock': continue
  u=urlsplit(x['aw_deep_link']); q=parse_qs(u.query)
  if u.scheme!='https' or u.hostname not in ('awin1.com','www.awin1.com') or q.get('awinmid')!=[str(advertiser)] or q.get('awinaffid')!=['3147333']: raise ValueError('Invalid tracking link')
  if not x['id'] or not x['title'] or x['id'] in seen: continue
  m=re.fullmatch(r'(\d+(?:\.\d+)?) GBP',x['price'].strip())
  if not m: continue
  seen.add(x['id'])
  desc=clean_description(x.get('description','') or '')
  out.append(dict(id=x['id'],name=html.unescape(x['title']),price=m.group(1),description=desc,category=x.get('product_type') or x.get('google_product_category',''),url=x['aw_deep_link'],image=x['image_link'] if urlsplit(x['image_link']).scheme=='https' else ''))
 if not out: raise ValueError('Empty catalogue')
 return out
def save(sid, products):
 target=ROOT/(sid+'-products.json'); tmp=target.with_suffix('.tmp'); tmp.write_text(json.dumps({'updated':datetime.datetime.now(datetime.timezone.utc).isoformat(),'products':products},ensure_ascii=False),encoding='utf-8'); tmp.replace(target)
if __name__=='__main__':
 secrets=json.loads(os.environ['SHOP_SECRETS']); config=json.loads(pathlib.Path('awin-data/awin-shops-config.json').read_text()); failed=False
 for shop in config['shops']:
  if not shop.get('enabled'): continue
  sid=shop['id']
  try:
   if not re.fullmatch(r'awin-[a-z0-9-]+',sid): raise ValueError('Invalid ID')
   url=secrets[shop['secret']]; u=urlsplit(url)
   if u.scheme!='https' or not (u.hostname in ('productdata.awin.com','productdata.awin1.com') or (u.hostname=='ui.awin.com' and u.path.startswith('/productdata-darwin-download/publisher/'))): raise ValueError('Invalid feed host')
   with urllib.request.urlopen(url,timeout=120) as f: raw=f.read(100_000_001)
   if len(raw)>100_000_000: raise ValueError('Feed too large')
   advertiser=shop.get('advertiserId') or (131305 if sid=='awin-rit-concept' else None)
   if not advertiser: raise ValueError('Missing advertiser ID')
   products=convert(raw,advertiser); save(sid,products); print(sid,len(products),'products')
  except Exception as e:
   failed=True
   safe_reasons={'Invalid ZIP','Feed too large','Invalid headers','Unexpected advertiser','Invalid tracking link','Empty catalogue','Invalid ID','Invalid feed host','Missing advertiser ID'}
   reason=str(e) if type(e) is ValueError and str(e) in safe_reasons else type(e).__name__
   if isinstance(e, KeyError): reason='Missing required secret or feed field'
   print(sid,'failed; previous catalogue retained:',reason)
 pathlib.Path('/tmp/awin-failures').write_text('failed' if failed else '')
