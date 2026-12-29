#!/usr/bin/env python3
"""Daily official quotes and venue-specific security classification; never mix warrants with stock rankings."""
import json, re, urllib.request, time
from pathlib import Path
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data'
DATA.mkdir(exist_ok=True)
SOURCES={
 'TWSE':'https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL',
 'TPEx':'https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes'
}
def fetch(url):
 req=urllib.request.Request(url,headers={'User-Agent':'AIStockOS/0.3','Accept':'application/json'})
 with urllib.request.urlopen(req,timeout=40) as response:return json.load(response)
def num(x):
 try:return float(str(x).strip().replace(',',''))
 except (ValueError,TypeError):return None
def date(x):
 s=re.sub(r'\D','',str(x or ''))
 if len(s)==7:return f'{int(s[:3])+1911:04d}-{s[3:5]}-{s[5:]}'
 if len(s)==8:return f'{s[:4]}-{s[4:6]}-{s[6:]}'
 return None
from html.parser import HTMLParser
from concurrent.futures import ThreadPoolExecutor
CLASS_SOURCES={
 'TWSE_STOCK':'https://openapi.twse.com.tw/v1/opendata/t187ap03_L',
 'TWSE_ETF':'https://www.twse.com.tw/rwd/zh/ETF/list?response=json',
 'TPEx_ISIN':'https://isin.twse.com.tw/isin/C_public.jsp?strMode=4'
}
class Rows(HTMLParser):
 """Read official ISIN rows and category headings."""
 def __init__(self):
  super().__init__();self.rows=[];self.row=None;self.cell=None
 def handle_starttag(self,tag,attrs):
  if tag=='tr':self.row=[]
  elif tag=='td' and self.row is not None:self.cell=[]
 def handle_data(self,data):
  if self.cell is not None:self.cell.append(data)
 def handle_endtag(self,tag):
  if tag=='td' and self.cell is not None:
   self.row.append(''.join(self.cell).strip());self.cell=None
  elif tag=='tr' and self.row is not None:
   self.rows.append(self.row);self.row=None
def twse_master(stocks,etfs):
 out={}
 if not isinstance(stocks,list) or not isinstance(etfs,dict) or etfs.get('stat')!='OK':
  raise ValueError('Unexpected TWSE classification response')
 for r in stocks:
  code=str(r['公司代號']).strip()
  name=str(r['公司簡稱']).strip()
  kind='TDR' if name.upper().endswith('-DR') else 'STOCK'
  out[code]=(kind,date(r.get('上市日期')))
 fields=etfs['fields'];ix=fields.index('證券代號');dx=fields.index('上市日期')
 for r in etfs['data']:
  code=str(r[ix]).strip()
  if code in out:raise ValueError('Conflicting TWSE classifications: '+code)
  out[code]=('ETF',date(r[dx]))
 if sum(v[0]=='STOCK' for v in out.values())<500 or sum(v[0]=='ETF' for v in out.values())<50:
  raise ValueError('Incomplete TWSE classification list')
 return out
def tpex_master(raw):
 if isinstance(raw,bytes):
  try:raw=raw.decode('utf-8')
  except UnicodeDecodeError:raw=raw.decode('cp950',errors='replace')
 p=Rows();p.feed(raw);section='';out={}
 for r in p.rows:
  if len(r)==1:section=r[0].strip();continue
  if len(r)<6 or r[3]!='上櫃':continue
  parts=r[0].split(None,1)
  if not parts or not re.fullmatch(r'[0-9]{4,6}[A-Za-z]?',parts[0]):continue
  code=parts[0];cfi=r[5].strip()
  kind=('STOCK' if section=='股票' and cfi.startswith('ES') else
        'ETF' if section=='ETF' else 'WARRANT' if '權證' in section else
        'PREFERRED' if section=='特別股' else 'ETN' if section=='ETN' else 'OTHER')
  val=(kind,date(r[2]))
  if code in out and out[code]!=val:raise ValueError('Conflicting TPEx classifications: '+code)
  out[code]=val
 if sum(v[0]=='STOCK' for v in out.values())<500 or sum(v[0]=='ETF' for v in out.values())<20:
  raise ValueError('Incomplete TPEx ISIN list')
 return out
def fetch_text(url):
 req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0 (compatible; AIStockOS/0.4)'})
 with urllib.request.urlopen(req,timeout=40) as response:return response.read()
def load_master():
 masters={};errors={}
 def one(market):
  try:
   if market=='TWSE':return market,twse_master(fetch(CLASS_SOURCES['TWSE_STOCK']),fetch(CLASS_SOURCES['TWSE_ETF'])),None
   return market,tpex_master(fetch_text(CLASS_SOURCES['TPEx_ISIN'])),None
  except Exception as e:return market,{},str(e)
 with ThreadPoolExecutor(max_workers=2) as pool:
  for market,master,err in pool.map(one,SOURCES):
   if err:errors[market]=err
   else:masters[market]=master
 if not masters:raise RuntimeError('No verified security classification: '+str(errors))
 return masters,errors
def classify(market,code,day,masters):
 kind,listed=masters.get(market,{}).get(code,('UNCLASSIFIED',None))
 if listed and day and day<listed:return 'UNCLASSIFIED'
 return kind
def heat_for(rows):
 measured=[r for r in rows if r.get('change') is not None]
 adv=sum(r['change']>0 for r in measured)
 dec=sum(r['change']<0 for r in measured)
 flat=sum(r['change']==0 for r in measured)
 active=sorted((r for r in rows if r.get('volume') is not None and r['volume']>0),key=lambda r:r['volume'],reverse=True)
 return {'advancers':adv,'decliners':dec,'unchanged':flat,'measured':len(measured),
 'universe_count':len(rows),'advance_ratio':round(100*adv/(adv+dec),1) if adv+dec else None,
 'top_volume':active[:15],'change_coverage':round(100*len(measured)/len(rows),1) if rows else None}

def parse(market,raw,masters):
 result=[]
 for r in raw:
  if market=='TWSE':
   code=str(r.get('Code','')).strip();name=str(r.get('Name','')).strip()
   close=num(r.get('ClosingPrice'));volume=num(r.get('TradeVolume'))
   day=date(r.get('Date'));change=num(r.get('Change'))
  else:
   code=str(r.get('SecuritiesCompanyCode',r.get('SecuritiesCode',''))).strip()
   name=str(r.get('CompanyName',r.get('SecuritiesCompanyName',r.get('SecuritiesName','')))).strip()
   close=num(r.get('Close'));volume=num(r.get('TradingShares'))
   day=date(r.get('Date'));change=num(r.get('Change',r.get('PriceChange')))
  if re.fullmatch(r'[0-9]{4,6}[A-Za-z]?',code,re.I) and day and close and close>0:
   result.append({'symbol':code,'name':name or code,'asset_type':classify(market,code,day,masters),'market':market,'date':day,'close':close,'volume':volume,'change':change})
 return result
DATED_TWSE='https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={date}&type=ALLBUT0999&response=json'

def parse_twse_dated(raw,requested,masters):
 """MI_INDEX has multiple tables; only the per-security quote table is accepted."""
 if not isinstance(raw,dict) or raw.get('stat')!='OK' or date(raw.get('date'))!=requested:
  raise ValueError('No confirmed TWSE closing quotes for '+requested)
 required={'證券代號','證券名稱','成交股數','收盤價','漲跌(+/-)','漲跌價差'}
 tables=[t for t in raw.get('tables',[]) if required.issubset(t.get('fields') or [])]
 if len(tables)!=1:raise ValueError('Unexpected TWSE dated quote table')
 table=tables[0];records=[]
 for row in table.get('data',[]):
  r=dict(zip(table['fields'],row))
  sign=re.sub(r'<[^>]*>','',str(r.get('漲跌(+/-)',''))).strip()
  magnitude=num(r.get('漲跌價差'))
  # A non-numeric or X sign (ex-rights/dividend) is not a measured change.
  change=(abs(magnitude) if sign=='+' else -abs(magnitude) if sign=='-' else
          0 if sign in ('','0') and magnitude==0 else None) if magnitude is not None else None
  records.append({'Date':raw['date'],'Code':r.get('證券代號'),'Name':r.get('證券名稱'),
                  'ClosingPrice':r.get('收盤價'),'TradeVolume':r.get('成交股數'),'Change':change})
 return checked_quotes(parse('TWSE',records,masters))

def checked_quotes(rows):
 if len(rows)<50:raise ValueError(f'Only {len(rows)} valid rows: schema may have changed')
 if len({r['date'] for r in rows})!=1:raise ValueError('Mixed quote sessions')
 if len({r['symbol'] for r in rows})!=len(rows):raise ValueError('Duplicate quote symbols')
 return rows

def probe_days(now,known):
 """Latest possible Taiwan trading weekdays, then most recent observed/published session.
 A holiday may return no data; never infer a trading day merely from the weekday."""
 day=now.date() if now.hour>=15 else now.date()-timedelta(days=1)
 days=[]
 for _ in range(10):
  ds=day.isoformat()
  if known and ds<known:break
  if day.weekday()<5:days.append(ds)
  day-=timedelta(days=1)
 if known and known not in days:days.append(known)
 return days

def load_quotes(masters,published,now=None):
 fetched={};errors={};origins={};fallback_errors={}
 for market,url in SOURCES.items():
  for attempt in range(2):
   try:
    raw=fetch(url)
    if not isinstance(raw,list):raise ValueError('Unexpected JSON structure')
    fetched[market]=checked_quotes(parse(market,raw,masters))
    origins[market]='official feed';break
   except Exception as exc:
    errors[market]=str(exc)
    if attempt==0 and isinstance(exc,(OSError,TimeoutError)) and getattr(exc,'code',None) not in (401,403,429):
     time.sleep(2);continue
    break
  if market in fetched:errors.pop(market,None)
 known=max([r[0]['date'] for r in fetched.values()]+([published] if published else []),default=None)
 primary_day=fetched['TWSE'][0]['date'] if 'TWSE' in fetched else None
 for target in probe_days(now or datetime.now(ZoneInfo('Asia/Taipei')),known):
  if primary_day and target<=primary_day:break
  try:
   rows=parse_twse_dated(fetch(DATED_TWSE.format(date=target.replace('-',''))),target,masters)
   fetched['TWSE']=rows;origins['TWSE']='official dated backup';errors.pop('TWSE',None);break
  except Exception as exc:
   fallback_errors[target]=str(exc)
   if getattr(exc,'code',None) in (401,403,429):break
 return fetched,errors,origins,fallback_errors

def validate_output(output):
 h=output['market_heat'];catalog=output['catalog']
 current={r['market']+':'+r['symbol']:r for r in catalog}
 if len(current)!=len(catalog):raise ValueError('Duplicate venue/symbol in snapshot')
 if any(r['date']!=h['session'] for r in catalog):raise ValueError('Mixed snapshot dates')
 for rows in output['rankings'].values():
  for r in rows:
   match=current.get(r['market']+':'+r['symbol'])
   if not match or match['asset_type']!='STOCK' or r['asset_type']!='STOCK' or r['date']!=h['session']:
    raise ValueError('Ineligible ordinary-stock ranking entry')
 for stats,kind in ((h,'STOCK'),(h['etf'],'ETF')):
  if stats['measured']!=stats['advancers']+stats['decliners']+stats['unchanged'] or stats['measured']>stats['universe_count']:
   raise ValueError('Inconsistent market breadth')
  if any(r['asset_type']!=kind for r in stats['top_volume']):raise ValueError('Mixed volume ranking')
 if h['universe_count']+h['etf']['universe_count']+h['excluded_count']!=len(catalog):
  raise ValueError('Inconsistent security universe')
def scaled(v,lo,hi):return max(0,min(100,100*(v-lo)/(hi-lo)))
def main():
 masters,class_errors=load_master()
 path=DATA/'history.json'
 history=json.loads(path.read_text('utf-8')) if path.exists() else {}
 previous=DATA/'latest.json'
 published=json.loads(previous.read_text('utf-8')).get('latest_session') if previous.exists() else None
 fetched,errors,origins,fallback_errors=load_quotes(masters,published)
 if not fetched:raise RuntimeError('Both official sources failed: '+str(errors))
 for market,rows in fetched.items():
  for r in rows:
   key=market+':'+r['symbol']
   items=[x for x in history.get(key,[]) if x['date']!=r['date']]
   items.append(r);items.sort(key=lambda x:x['date'])
   history[key]=items[-270:]
 latest=max([r['date'] for rows in fetched.values() for r in rows]+([published] if published else []))
 # If one source is down or stale, reuse only previously collected same-session quotes.
 # Never carry a previous trading day's quotes into a newer day's breadth.
 cached={}
 for market in SOURCES:
  if any(r['date']==latest for r in fetched.get(market,[])):continue
  rows=[dict(r) for key,items in history.items() if key.startswith(market+':') for r in items
        if r.get('date')==latest and r.get('close') and r['close']>0]
  if len(rows)>=50:
   for r in rows:r['asset_type']=classify(market,r['symbol'],latest,masters)
   cached[market]=rows
 # Correct historical labels without removing prices.
 for key,items in history.items():
  market,code=key.split(':',1)
  if market not in masters:continue
  for item in items:item['asset_type']=classify(market,code,item.get('date'),masters)
 catalog=[dict(r) for rows in fetched.values() for r in rows if r['date']==latest]+[r for rows in cached.values() for r in rows]
 venue_status={k:{'ok':k in masters and (k in cached or any(r['date']==latest for r in fetched.get(k,[]))),
  'quote_session':latest if k in cached else max((r['date'] for r in fetched.get(k,[])),default=None),
  'quote_origin':'same-session cache' if k in cached else origins.get(k),
  'classification_ok':k in masters,'classification_error':class_errors.get(k),
  'official_stock_count':sum(v[0]=='STOCK' for v in masters.get(k,{}).values())} for k in SOURCES}
 current_stocks={r['market']+':'+r['symbol'] for r in catalog if r['asset_type']=='STOCK' and venue_status[r['market']]['ok']}
 short_eligible=swing_eligible=0
 ranks={'short':[],'swing':[],'long':[]}
 valuation={};valuation_error=None
 try:
  for v in fetch('https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL'):
   code=str(v.get('Code','')).strip()
   pe=num(v.get('PEratio'));pb=num(v.get('PBratio'));dy=num(v.get('DividendYield'))
   if code and ((pe and pe>0) or (pb and pb>0) or (dy is not None and dy>=0)):
    valuation[code]={'pe':pe,'pb':pb,'dividend_yield':dy}
 except Exception as exc:valuation_error=str(exc)
 for key,all_items in history.items():
  if key not in current_stocks:continue
  # Monthly history can be newer than the official daily snapshot; score as-of the snapshot date.
  items=[x for x in all_items if x.get('date') and x['date']<=latest and x.get('close') and x['close']>0 and x.get('asset_type')=='STOCK']
  if not items:continue
  items.sort(key=lambda x:x['date'])
  r=items[-1]
  if r['date']!=latest:continue
  closes=[x['close'] for x in items];n=len(closes)
  if n>=21 and len(set(x['date'] for x in items))>=21:
   short_eligible+=1
   mom5=closes[-1]/closes[-6]-1;mom20=closes[-1]/closes[-20]-1
   volumes=[x['volume'] for x in items[-20:] if x['volume'] is not None]
   ratio=r['volume']/(sum(volumes)/len(volumes)) if volumes and r['volume'] is not None and sum(volumes)>0 else 1
   s=round(.4*scaled(mom5,-.1,.1)+.25*scaled(mom20,-.2,.2)+.2*scaled(ratio,.5,3)+.15*(100-scaled(abs(mom5),0,.2)))
   ranks['short'].append(dict(r,score=s,observations=n,coverage='價格動能、成交量、波動；尚未納入法人及社群輿情'))
  if n>=60 and len(set(x['date'] for x in items))>=60:
   swing_eligible+=1
   m20=sum(closes[-20:])/20;m60=sum(closes[-60:])/60
   s=round(.5*scaled(closes[-1]/closes[-60]-1,-.25,.35)+.3*scaled(m20/m60-1,-.1,.1)+.2*scaled(closes[-1]/m20-1,-.1,.1))
   ranks['swing'].append(dict(r,score=s,observations=n,coverage='價格趨勢代理指標；尚未納入基本面及法人'))
  v=valuation.get(r['symbol']) if r['market']=='TWSE' else None
  if n>=60 and v and (v.get('pe') or v.get('pb')):
   trend=scaled(closes[-1]/closes[-60]-1,-.3,.45)
   parts=[]
   if v.get('pe'):parts.append(100-scaled(v['pe'],5,55))
   if v.get('pb'):parts.append(100-scaled(v['pb'],.5,8))
   if v.get('dividend_yield') is not None:parts.append(scaled(v['dividend_yield'],0,8))
   score=round(.45*trend+.55*sum(parts)/len(parts))
   ranks['long'].append(dict(r,score=score,observations=n,valuation=v,coverage='官方本益比、股價淨值比、殖利率與60日價格趨勢代理評分；尚未納入完整財報及產業差異'))
 for k in ranks:ranks[k]=sorted(ranks[k],key=lambda x:(-x['score'],x['symbol']))[:10]
 stock_rows=[r for r in catalog if r['asset_type']=='STOCK' and venue_status[r['market']]['ok']]
 etf_rows=[r for r in catalog if r['asset_type']=='ETF' and venue_status[r['market']]['ok']]
 heat=heat_for(stock_rows)
 heat.update({'session':latest,'scope':'Official venue-classified ordinary shares only; ETFs separate; warrants and unclassified securities excluded',
  'classification':'official-v1','partial':not all(v['ok'] for v in venue_status.values()),
  'venues':venue_status,'included_venues':[k for k,v in venue_status.items() if v['ok']],'cached_venues':sorted(cached),'etf':heat_for(etf_rows),
  'excluded_count':len(catalog)-len(stock_rows)-len(etf_rows)})
 count=len(catalog)
 output={'version':'0.5','generated_at':datetime.now(timezone.utc).isoformat(),'latest_session':latest,
 'market_count':count,'catalog':catalog,'market_heat':heat,'coverage':{'history_symbols':len(history),'short_eligible':short_eligible,'swing_eligible':swing_eligible},'source_status':dict({k:{'ok':k in fetched and fetched[k][0]['date']==latest,'count':len(fetched.get(k,[])),'quote_session':fetched[k][0]['date'] if k in fetched else None,'quote_origin':origins.get(k),'cached_count':len(cached.get(k,[])),'error':errors.get(k),'dated_backup_errors':fallback_errors if k=='TWSE' else {}} for k in SOURCES},VALUATION={'ok':bool(valuation),'count':len(valuation),'error':valuation_error}),
 'rankings':ranks,'status':{'short':'價格技術面試行版' if ranks['short'] else '歷史資料不足，尚未評分',
 'swing':'價格技術面試行版' if ranks['swing'] else '歷史資料不足，尚未評分',
 'long':'官方估值與價格趨勢代理研究（非完整基本面）' if ranks['long'] else '估值或歷史資料不足，尚未評分'},
 'buzz_status':'社群資料尚未授權串接，不發布熱門討論排行榜'}
 validate_output(output)
 path.write_text(json.dumps(history,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
 (DATA/'latest.json').write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({'date':latest,'market_count':count,'rank_counts':{k:len(v) for k,v in ranks.items()},'errors':errors},ensure_ascii=False))
if __name__=='__main__':main()
