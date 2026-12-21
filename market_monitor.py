"""Separated observation feeds; no orders or new paper accounts. Standard library only."""
import datetime as dt
import json, math, os, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from main import ROOT, save, decisions, notify, VERSION
from reliability import read
UTC=dt.timezone.utc
FX=('EUR/USD','GBP/USD','USD/JPY')
ECB='https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml'
WALLEX='https://api.wallex.ir/v1/udf/history'
TWELVE='https://api.twelvedata.com/time_series'
REPORT=ROOT/'docs/market_monitor.json'

class FeedError(ValueError): pass

def request(url, params=None, as_json=True):
    if params: url+='?'+urllib.parse.urlencode(params)
    try:
        return read(url,as_json,delays=(10,60))
    except Exception as e:
        # Never echo URLs, provider bodies or credentials into public output/logs.
        raise FeedError('Request failed: '+type(e).__name__) from None

def positive(x):
    v=float(x)
    if not math.isfinite(v) or v<=0: raise FeedError('Invalid numeric value')
    return v

def ecb_rates(raw, today):
    root=ET.fromstring(raw); rows={}
    for node in root.iter():
        if 'time' not in node.attrib: continue
        day=dt.date.fromisoformat(node.attrib['time'])
        if day>today: raise FeedError('Future reference date')
        r={x.attrib['currency']:positive(x.attrib['rate']) for x in node if 'currency' in x.attrib and 'rate' in x.attrib}
        if not all(k in r for k in ('USD','GBP','JPY')): continue
        if day in rows: raise FeedError('Duplicate reference date')
        rows[day]=(r['USD'],r['USD']/r['GBP'],r['JPY']/r['USD'])
    days=sorted(rows)
    if len(days)<2: raise FeedError('Insufficient ECB history')
    out=[]
    for i,s in enumerate(FX):
        last=rows[days[-1]][i]; prev=rows[days[-2]][i]
        out.append({'symbol':s,'date':days[-1].isoformat(),'price':last,'change':last/prev-1,'history':[{'date':d.isoformat(),'price':rows[d][i]} for d in days[-60:]],'status':'STALE' if (today-days[-1]).days>4 else 'REFERENCE','source':'ECB','interval':'1D'})
    return out

def validate_bars(rows, now, continuous=True):
    seen=set(); bars=[]
    for r in rows:
        t=int(r[0]); o,h,l,c=map(positive,r[1:5])
        if t%3600 or t in seen or t>now+3600 or h<max(o,c) or l>min(o,c): raise FeedError('Invalid hourly candle')
        seen.add(t)
        if t+3600<=now: bars.append((t,o,h,l,c))
    bars.sort()
    if len(bars)<61: raise FeedError('Need 61 closed candles')
    if continuous and any(b[0]-a[0]!=3600 for a,b in zip(bars[-61:],bars[-60:])): raise FeedError('Gap in recent candles')
    return bars

def wallex_bars(data,now):
    if data.get('s')!='ok': raise FeedError('No Wallex candles')
    cols=[data[k] for k in ('t','o','h','l','c')]
    if len({len(c) for c in cols})!=1: raise FeedError('Unequal candle arrays')
    return validate_bars(zip(*cols),now)

def twelve_bars(data,now,symbol):
    if data.get('status')=='error' or not data.get('values'): raise FeedError('Hourly FX unavailable; check plan/key')
    meta=data.get('meta',{})
    if meta.get('symbol')!=symbol or meta.get('interval')!='1h': raise FeedError('FX symbol/interval mismatch')
    # The requested timezone is UTC; reject explicit conflicting output timezone if present.
    if meta.get('timezone') not in (None,'UTC','Etc/UTC'): raise FeedError('Unexpected output timezone')
    rows=[]
    for v in data['values']:
        t=dt.datetime.fromisoformat(v['datetime'])
        if t.tzinfo and t.utcoffset()!=dt.timedelta(0): raise FeedError('Non-UTC candle')
        rows.append((int(t.replace(tzinfo=UTC).timestamp()),*[v[k] for k in ('open','high','low','close')]))
    return validate_bars(rows,now,False)

def observation(symbol,bars,now,source,unit):
    t=bars[-1][0]; closes=[r[4] for r in bars]; age=now-(t+3600)
    fresh=age<=4500
    # Across a missing hour, suppress hourly change; FX weekends are not filled synthetically.
    change=closes[-1]/closes[-2]-1 if bars[-2][0]==t-3600 else None
    status='OBSERVATION' if fresh else 'STALE / SESSION CLOSED'
    # FX weekend gaps: no strategy interpretation in this read-only pilot.
    return dict(symbol=symbol,source=source,interval='1H',unit=unit,candle=t,price=closes[-1],change=change,status=status,history=[{'time':r[0],'price':r[4]} for r in bars[-72:]],research=decisions(closes) if fresh and all(b[0]-a[0]==3600 for a,b in zip(bars[-61:],bars[-60:])) else None)

def private_summary(m):
    label={'OBSERVATION':'رصد','STALE / SESSION CLOSED':'داده قدیمی / احتمال تعطیلی','RECENT CLOSE / SESSION UNVERIFIED':'کندل اخیر / باز بودن بازار تأیید نشده','STALE / POSSIBLE SESSION CLOSED':'داده قدیمی / احتمال تعطیلی بازار'}.get(m['status'],m['status'])
    return f"{m['symbol']} | {m['price']:.7g} {m['unit']} | {dt.datetime.fromtimestamp(m['candle']+3600,UTC):%Y-%m-%d %H:%M} UTC | زمان بسته شدن کندل | {label}"

def bitpin_bars(now):
    # Optional isolated dependency; no authentication needed for market data.
    from bitpin_sdk import Bitpin, Config
    last=None
    for domain in ('org','ir','market'):
        try:
            with Bitpin(Config(domain=domain,timeout=12,max_retries=0)) as client:
                raw=client.fetch_ohlcv('USDT/IRT','1h',limit=168)
            rows=[]
            for r in raw:
                t=int(r[0]);
                if t%1000: raise FeedError('Unexpected timestamp precision')
                rows.append((t//1000,*r[1:5]))
            bars=validate_bars(rows,now,False)
            return bars,domain
        except Exception as e: last=type(e).__name__
    raise FeedError('Bitpin unavailable: '+str(last))

def refresh():
    now=int(time.time()); today=dt.datetime.fromtimestamp(now,UTC).date(); report={'version':VERSION,'updated':now,'fx_reference':[],'tether':{'symbol':'USDT/TMN','status':'UNAVAILABLE','source':'Bitpin','interval':'1H'},'fx_hourly':[],'errors':[]}
    private=[]
    try: report['fx_reference']=ecb_rates(request(ECB,as_json=False),today)
    except Exception: report['errors'].append('ECB reference feed unavailable or invalid')
    try:
        bars,domain=bitpin_bars(now); m=observation('USDT/TMN',bars,now,'Bitpin','TMN')
        # Never infer market open from a recent candle; no synthetic candles or alternate exchange prices.
        m['status']='RECENT CLOSE / SESSION UNVERIFIED' if m['status']=='OBSERVATION' else 'STALE / POSSIBLE SESSION CLOSED'
        report['tether'].update(status=m['status']+' / ADMIN ONLY',endpoint=domain)
        private.append(private_summary(m))
    except Exception: report['errors'].append('Bitpin hourly feed unavailable or invalid; session status unknown')
    key=os.getenv('TWELVE_DATA_API_KEY','').strip()
    for symbol in FX:
        item={'symbol':symbol,'source':'Twelve Data','interval':'1H','status':'KEY NOT CONFIGURED'}
        if key:
            try:
                data=request(TWELVE,{'symbol':symbol,'interval':'1h','timezone':'UTC','outputsize':180,'apikey':key}); m=observation(symbol,twelve_bars(data,now,symbol),now,'Twelve Data',symbol.split('/')[1]); item['status']=m['status']+' / ADMIN ONLY'; private.append(private_summary(m))
            except Exception: item['status']='UNAVAILABLE'; report['errors'].append(symbol+' hourly FX unavailable or invalid; ECB reference separate')
        report['fx_hourly'].append(item)
    save(REPORT,report)
    if private or report['errors']:
        notify('SHERPA | رصد خصوصی فارکس و تتر (نه سیگنال معامله)\n'+'\n'.join(private+[e.replace('ECB reference feed unavailable or invalid','داده مرجع ECB در دسترس نیست یا نامعتبر است').replace('Bitpin hourly feed unavailable or invalid; session status unknown','داده ساعتی بیت‌پین در دسترس نیست یا نامعتبر است؛ وضعیت بازار نامشخص').replace('hourly FX unavailable or invalid; ECB reference separate','داده ساعتی فارکس در دسترس نیست یا نامعتبر است؛ نرخ مرجع ECB مستقل است') for e in report['errors']]),False)
    print('Market monitor: '+str(len(report['fx_reference']))+' reference pairs; '+str(len(report['errors']))+' feed warnings')

if __name__=='__main__': refresh()
