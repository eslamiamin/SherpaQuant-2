import json, urllib.request, time, statistics, os
from pathlib import Path
ROOT=Path(__file__).parent
CFG=json.loads((ROOT/'config.json').read_text())
STATE=ROOT/'storage/state.json'
OUT=ROOT/'docs/data.json'

def fetch(symbol):
    url=f'https://api.kraken.com/0/public/OHLC?pair={symbol}&interval=60'
    with urllib.request.urlopen(url,timeout=25) as r: data=json.load(r)
    if data['error']: raise ValueError(str(data['error']))
    rows=next(v for k,v in data['result'].items() if k!='last')
    bars=[(int(r[0]),*[float(x) for x in r[1:5]]) for r in rows if int(r[0])+3600<=time.time()]
    if len(bars)<60 or any(b[0]-a[0]!=3600 for a,b in zip(bars,bars[1:])) or any(min(b[1:])<=0 or b[2]<max(b[1],b[4]) or b[3]>min(b[1],b[4]) for b in bars): raise ValueError('Invalid candles')
    if time.time()-bars[-1][0]>7200: raise ValueError('Stale data')
    return bars

def decisions(closes):
    p=closes[-1]; fast=statistics.mean(closes[-12:]); slow=statistics.mean(closes[-48:]); m=statistics.mean(closes[-20:]); sd=statistics.pstdev(closes[-20:]); z=(p-m)/sd if sd else 0
    return {'trend': 'BUY' if fast>slow else 'EXIT', 'mean_reversion':'BUY' if z<-1.5 else 'EXIT' if z>=0 else 'HOLD','breakout':'BUY' if p>max(closes[-21:-1]) else 'EXIT' if p<min(closes[-11:-1]) else 'HOLD'}

def execute(account, side, price, stamp, fee, slip):
    if side=='BUY' and not account['qty']:
        fill=price*(1+slip); budget=account['cash']*.25; qty=budget/(fill*(1+fee)); account['cash']-=qty*fill*(1+fee); account['qty']=qty
    elif side=='EXIT' and account['qty']:
        fill=price*(1-slip); qty=account['qty']; account['cash']+=qty*fill*(1-fee); account['qty']=0
    else: return None
    return {'side':side,'price':fill,'qty':qty,'time':stamp,'fee':qty*fill*fee}

def process(bars, account, strategy):
    trades=[]
    for i in range(60,len(bars)):
        stamp,op,hi,lo,close=bars[i]
        if stamp<=account['last']: continue
        side=decisions([b[4] for b in bars[:i]])[strategy]
        trade=execute(account,side,op,stamp,CFG['fee'],CFG['slippage'])
        if trade: trades.append(trade)
        account['last']=stamp
    return trades

def notify(message, subscribers=False):
    token=os.getenv('TELEGRAM_BOT_TOKEN'); chat=os.getenv('TELEGRAM_CHAT_ID')
    if not token or not chat: return False
    chats=[chat]
    if subscribers: chats+=os.getenv('TELEGRAM_SUBSCRIBER_IDS','').split(',')
    ok=True
    for recipient in dict.fromkeys(x.strip() for x in chats if x.strip()):
        req=urllib.request.Request(f'https://api.telegram.org/bot{token}/sendMessage',data=json.dumps({'chat_id':recipient,'text':message}).encode(),headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,timeout=15) as r:
                if not json.load(r).get('ok'): ok=False
        except Exception:
            print('Telegram delivery failed'); ok=False
    return ok

def save(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(obj,indent=2)); tmp.replace(path)

def main():
    state=json.loads(STATE.read_text()) if STATE.exists() else {'accounts':{},'trades':[]}; markets=[]; errors=[]; new=[]
    for symbol in CFG['crypto']:
        try: bars=fetch(symbol)
        except Exception as e: errors.append({'symbol':symbol,'error':str(e)}); continue
        close=bars[-1][4]; stamp=bars[-1][0]; signals=decisions([b[4] for b in bars]); accounts=[]
        for strategy,signal in signals.items():
            key=symbol+':'+strategy; a=state['accounts'].setdefault(key,{'cash':CFG['initial_cash'],'qty':0,'last':stamp-3600})
            if a['last']<bars[60][0]-3600: errors.append({'symbol':key,'error':'History gap; account frozen'}); continue
            for t in process(bars,a,strategy): new.append(dict(t,symbol=symbol,strategy=strategy))
            accounts.append(dict(strategy=strategy,signal=('HOLD' if signal=='EXIT' and not a['qty'] else signal),equity=a['cash']+a['qty']*close,cash=a['cash'],qty=a['qty']))
        markets.append(dict(symbol=symbol,price=close,candle=stamp,accounts=accounts))
    state['trades'].extend(new); save(STATE,state); save(OUT,{'updated':int(time.time()),'markets':markets,'errors':errors,'trades':state['trades'][-100:],'mode':'PAPER','initial_cash':CFG['initial_cash']})
    if new: notify('SHERPA PAPER FILLS\n'+'\n'.join(f"{t['symbol']} {t['strategy']} {t['side']} @ {t['price']:.4f}" for t in new)[:3500], subscribers=True)
    if errors: notify('SHERPA data warning: '+', '.join(e['symbol'] for e in errors))
    day=time.strftime('%Y-%m-%d',time.gmtime())
    if state.get('report_day')!=day and markets:
        lines=['SHERPA | Daily paper report',day+' UTC']
        for m in markets:
            lines.append(m['symbol']+' | '+str(round(m['price'],4)))
            for a in m['accounts']:
                lines.append(f"  {a['strategy']}: {a['signal']} | equity ${a['equity']:.2f}")
        lines.append(f"Data errors: {len(errors)} | Paper only")
        if notify('\n'.join(lines), subscribers=True):
            state['report_day']=day; save(STATE,state)
if __name__=='__main__':main()
