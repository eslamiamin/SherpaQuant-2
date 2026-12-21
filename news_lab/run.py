"""Independent official macro headline digest; never changes trade decisions."""
import datetime, email.utils, json, os, sys, time, urllib.parse, xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from reliability import read
from main import notify
SOURCES={'Federal Reserve':('https://www.federalreserve.gov/feeds/press_monetary.xml','federalreserve.gov'),'ECB':('https://www.ecb.europa.eu/rss/press.html','ecb.europa.eu')}

def parse(raw,domain,now):
    root=ET.fromstring(raw)
    channel=root.find('channel')
    if channel is None: raise ValueError('Unsupported RSS')
    out={}
    for item in channel.findall('item'):
        title=' '.join((item.findtext('title') or '').split())[:240]; link=(item.findtext('link') or '').strip()
        u=urllib.parse.urlsplit(link); host=u.hostname or ''
        if not title or u.scheme!='https' or not (host==domain or host.endswith('.'+domain)): continue
        try:
            dt=email.utils.parsedate_to_datetime(item.findtext('pubDate') or '')
            if dt.tzinfo is None: continue
            stamp=int(dt.timestamp())
        except (ValueError,TypeError,OverflowError): continue
        if now-86400<stamp<=now: out[link]={'title':title,'url':link,'published':stamp}
    return sorted(out.values(),key=lambda x:x['published'],reverse=True)

def run():
    now=int(time.time()); results={}; lines=['SHERPA | Official macro headlines','Rolling last 24h | UTC | Informational only']
    for name,(url,domain) in SOURCES.items():
        try:
            items=parse(read(url,as_json=False,delays=(10,)),domain,now)
            results[name]={'status':'OK','items':items}; lines.append(name+': '+str(len(items))+' releases')
            for i in items[:2]: lines.append(i['title']+'\n'+i['url'])
        except Exception as e:
            results[name]={'status':'UNAVAILABLE','error':type(e).__name__};lines.append(name+': unavailable (no inference)')
    path=Path('news-output');path.mkdir(exist_ok=True);(path/'report.json').write_text(json.dumps({'updated':now,'sources':results},indent=2))
    if not notify('\n\n'.join(lines)[:3900],False): raise SystemExit('Admin digest delivery failed')
if __name__=='__main__':run()
