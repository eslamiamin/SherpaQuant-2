"""Bounded retries for read-only requests. No retries on permanent HTTP errors."""
import time, urllib.error, urllib.request, json

def retry(fn, delays=(10,60), sleep=None):
    sleep=sleep or time.sleep
    for i in range(len(delays)+1):
        try: return fn()
        except urllib.error.HTTPError as e:
            if e.code not in (408,429,500,502,503,504) or i==len(delays): raise
            try: wait=max(delays[i],int(e.headers.get('Retry-After','0')))
            except (ValueError,AttributeError,TypeError): wait=delays[i]
            if wait>120: raise
        except (OSError,TimeoutError,ValueError) as e:
            if i==len(delays): raise
            wait=delays[i]
        sleep(wait)

def read(url,as_json=True,delays=(10,60)):
    def once():
        req=urllib.request.Request(url,headers={'User-Agent':'SHERPA research/2.0'})
        with urllib.request.urlopen(req,timeout=15) as r: raw=r.read(4_000_001)
        if len(raw)>4_000_000: raise ValueError('Oversize response')
        return json.loads(raw) if as_json else raw
    return retry(once,delays)
