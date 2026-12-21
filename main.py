"""SHERPA alpha.5: closed-candle research and independent paper accounts."""
import json, urllib.request, time, statistics, os, math, datetime
from pathlib import Path
ROOT=Path(__file__).parent
CFG=json.loads((ROOT/'config.json').read_text())
STATE=ROOT/'storage/state.json'
OUT=ROOT/'docs/data.json'
RISK=CFG['risk']
FEE=CFG['fee']; SLIP=CFG['slippage']
VERSION='2.0.0-beta.2'
ACTIVE_CRYPTO=('trend','breakout')
RETIRED_CRYPTO=('mean_reversion',)
FA_LABELS={'trend':'روند','mean_reversion':'بازگشت به میانگین','breakout':'شکست محدوده','BUY':'خرید','EXIT':'خروج','HOLD':'انتظار','ACTIVE':'فعال','HALTED':'متوقف','DAILY LIMIT':'سقف زیان روزانه','OK':'سالم','DEGRADED':'اختلال جزئی','FAILED':'ناموفق','STOP':'حد ضرر','TARGET':'حد سود','STOP_GAP':'شکاف حد ضرر','TARGET_GAP':'شکاف حد سود','DRAWDOWN_HALT':'توقف افت سرمایه','STRATEGY':'قاعده استراتژی','crypto':'کریپتو','research':'بک‌تست','monitor':'فارکس و تتر','signals':'ارزیابی سیگنال'}
def fa(value): return FA_LABELS.get(value,value)
from reliability import read

def utc_day(stamp):
    return datetime.datetime.fromtimestamp(stamp,datetime.timezone.utc).date().isoformat()

def fetch(symbol):
    url=f'https://api.kraken.com/0/public/OHLC?pair={symbol}&interval=60'
    data=read(url)
    if data['error']: raise ValueError(str(data['error']))
    rows=next(v for k,v in data['result'].items() if k!='last')
    now=time.time()
    bars=[(int(r[0]),*[float(x) for x in r[1:5]]) for r in rows if int(r[0])+3600<=now]
    if len(bars)<61 or any(b[0]-a[0]!=3600 for a,b in zip(bars,bars[1:])) or any(not all(math.isfinite(x) and x>0 for x in b[1:]) or b[2]<max(b[1],b[4]) or b[3]>min(b[1],b[4]) for b in bars): raise ValueError('Invalid candles')
    if now-bars[-1][0]>7500: raise ValueError('Stale data')
    return bars

def decisions(closes):
    p=closes[-1]; fast=statistics.mean(closes[-12:]); slow=statistics.mean(closes[-48:]); m=statistics.mean(closes[-20:]); sd=statistics.pstdev(closes[-20:]); z=(p-m)/sd if sd else 0
    return {'trend': 'BUY' if fast>slow else 'EXIT', 'mean_reversion':'BUY' if z<-1.5 else 'EXIT' if z>=0 else 'HOLD','breakout':'BUY' if p>max(closes[-21:-1]) else 'EXIT' if p<min(closes[-11:-1]) else 'HOLD'}

def atr(bars):
    return statistics.mean(max(b[2]-b[3],abs(b[2]-a[4]),abs(b[3]-a[4])) for a,b in zip(bars[-15:-1],bars[-14:]))

def equity(a,p): return a['cash']+a['qty']*p

def levels(fill,vol):
    dist=RISK['atr_stop_multiple']*vol
    if not 0<dist<fill: return None
    return fill-dist,fill+RISK['reward_risk']*dist

def entry_plan(a,price,vol,fee=FEE,slip=SLIP):
    fill=price*(1+slip); lv=levels(fill,vol)
    if not lv: return None
    stop,target=lv; eq=equity(a,price)
    risk_unit=fill*(1+fee)-stop*(1-slip)*(1-fee)
    qty=min(eq*RISK['risk_per_trade']/risk_unit,eq*RISK['max_position_fraction']/(fill*(1+fee)),a['cash']/(fill*(1+fee)))
    if not math.isfinite(qty) or qty<=0: return None
    return dict(price=fill,stop=stop,target=target,qty=qty,estimated_risk=qty*risk_unit)

def execute(account,side,price,stamp,fee,slip,vol=None,reason='STRATEGY'):
    if side=='BUY' and not account['qty']:
        plan=entry_plan(account,price,vol if vol is not None else price*.02,fee,slip)
        if not plan: return None
        fill=plan['price']; qty=plan['qty']; cost=qty*fill*(1+fee)
        account['cash']-=cost; account['qty']=qty; account['basis']=cost; account['stop']=plan['stop']; account['target']=plan['target']
        return dict(side=side,price=fill,qty=qty,time=stamp,fee=qty*fill*fee,reason=reason,stop=plan['stop'],target=plan['target'],estimated_risk=plan['estimated_risk'])
    if side=='EXIT' and account['qty']:
        fill=price*(1-slip); qty=account['qty']; proceeds=qty*fill*(1-fee)
        pnl=proceeds-account['basis'] if account.get('basis') is not None else None
        account['cash']+=proceeds; account['qty']=0
        for k in ('basis','stop','target'): account.pop(k,None)
        return dict(side=side,price=fill,qty=qty,time=stamp,fee=qty*fill*fee,reason=reason,pnl=pnl)
    return None

def migrate(a,ledger,symbol,strategy):
    if a['qty'] and a.get('basis') is None:
        # Alpha.2 permits only one full entry per open position.
        for t in reversed(ledger):
            if t.get('symbol')==symbol and t.get('strategy')==strategy:
                if t['side']=='BUY' and math.isclose(t['qty'],a['qty'],rel_tol=1e-8):
                    a['basis']=t['price']*t['qty']+t['fee']
                break
    a.setdefault('history',[])

def update_risk(a,mark,stamp,record=True):
    eq=equity(a,mark); a['peak']=max(a.get('peak',eq),eq); a['drawdown']=max(0,1-eq/a['peak']) if a['peak']>0 else 1
    a['max_drawdown']=max(a.get('max_drawdown',0),a['drawdown'])
    if a['drawdown']>=RISK['max_drawdown']: a['halted']=True
    day=utc_day(stamp)
    if a.get('risk_day')!=day: a['risk_day']=day; a['day_base']=eq
    a['daily_return']=eq/a['day_base']-1 if a['day_base']>0 else -1
    if a['daily_return']<=-RISK['daily_loss_limit']: a['day_halted']=day
    if record:
        h=a.setdefault('history',[])
        if not h or h[-1]['time']<stamp: h.append(dict(time=stamp,equity=round(eq,6),drawdown=round(a['drawdown'],8)))
        a['history']=h[-2160:]

def blocked(a): return bool(a.get('halted') or (a.get('risk_day') and a.get('day_halted')==a['risk_day']))

def process(bars,account,strategy,decision_fn=None,allow_entry=True):
    trades=[]
    for i in range(60,len(bars)):
        stamp,op,hi,lo,close=bars[i]
        if stamp<=account['last']: continue
        prior=bars[i-60:i]; vol=atr(prior); side=(decision_fn or decisions)([b[4] for b in prior])[strategy]
        update_risk(account,op,stamp,False)
        # Migration: protect existing exposure from the first newly processed bar.
        if account['qty'] and ('stop' not in account or 'target' not in account):
            lv=levels(op,vol)
            if not lv: raise ValueError('Cannot establish legacy position protection')
            account['stop'],account['target']=lv
        trade=None
        if account['qty']:
            stop,target=account['stop'],account['target']
            if op<=stop: trade=execute(account,'EXIT',op,stamp,FEE,SLIP,reason='STOP_GAP')
            elif op>=target: trade=execute(account,'EXIT',target,stamp,FEE,SLIP,reason='TARGET_GAP')
            elif account.get('halted'): trade=execute(account,'EXIT',op,stamp,FEE,SLIP,reason='DRAWDOWN_HALT')
            elif side=='EXIT': trade=execute(account,'EXIT',op,stamp,FEE,SLIP)
            elif lo<=stop: trade=execute(account,'EXIT',stop,stamp,FEE,SLIP,reason='STOP')
            elif hi>=target: trade=execute(account,'EXIT',target,stamp,FEE,SLIP,reason='TARGET')
            if trade: trades.append(trade)
        elif side=='BUY' and allow_entry and not blocked(account):
            trade=execute(account,'BUY',op,stamp,FEE,SLIP,vol)
            if trade:
                trades.append(trade)
                # Entry is simulated at open; assume stop first if both touched.
                if lo<=account['stop']: trades.append(execute(account,'EXIT',account['stop'],stamp,FEE,SLIP,reason='STOP'))
                elif hi>=account['target']: trades.append(execute(account,'EXIT',account['target'],stamp,FEE,SLIP,reason='TARGET'))
        account['last']=stamp
        update_risk(account,close,stamp+3599)
    return trades

def notify(message,subscribers=False):
    token=os.getenv('TELEGRAM_BOT_TOKEN'); chat=os.getenv('TELEGRAM_CHAT_ID')
    if not token or not chat: return False
    queue=os.getenv('SHERPA_NOTIFY_QUEUE')
    if queue:
        # Runner-local queue; never committed. True means queued, not delivered.
        with open(queue,'a',encoding='utf-8') as f:
            f.write(json.dumps({'message':message,'subscribers':subscribers})+'\n')
        return True
    chats=[chat]
    if subscribers: chats+=os.getenv('TELEGRAM_SUBSCRIBER_IDS','').split(',')
    ok=True
    for recipient in dict.fromkeys(x.strip() for x in chats if x.strip()):
        req=urllib.request.Request(f'https://api.telegram.org/bot{token}/sendMessage',data=json.dumps({'chat_id':recipient,'text':message}).encode(),headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,timeout=15) as r:
                if not json.load(r).get('ok'): ok=False
        except Exception: print('Telegram delivery failed'); ok=False
    return ok

def save(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(obj,indent=2,allow_nan=False)); tmp.replace(path)

def main():
    state=json.loads(STATE.read_text()) if STATE.exists() else {'accounts':{},'trades':[]}; markets=[]; errors=[]; new=[]; alerts=[]
    for symbol in CFG['crypto']:
        try: bars=fetch(symbol)
        except Exception as e: errors.append({'symbol':symbol,'error':'Kraken unavailable / invalid: '+type(e).__name__}); continue
        close=bars[-1][4]; stamp=bars[-1][0]; signals=decisions([b[4] for b in bars]); accounts=[]
        for strategy,signal in signals.items():
            key=symbol+':'+strategy
            retired=strategy not in ACTIVE_CRYPTO
            if retired and key not in state['accounts']: continue
            a=state['accounts'].setdefault(key,{'cash':CFG['initial_cash'],'qty':0,'last':stamp-3600})
            migrate(a,state['trades'],symbol,strategy)
            if a['last']<bars[60][0]-3600: errors.append({'symbol':key,'error':'History gap; account frozen'}); continue
            import copy
            candidate=copy.deepcopy(a)
            try: trades=process(bars,candidate,strategy,allow_entry=not retired)
            except ValueError as e: errors.append({'symbol':key,'error':str(e)}); continue
            a=state['accounts'][key]=candidate
            for t in trades: new.append(dict(t,symbol=symbol,strategy=strategy))
            if not a.get('history'): update_risk(a,close,stamp+3599)
            effective='HOLD'
            if a['qty'] and (signal=='EXIT' or a.get('halted')): effective='EXIT'
            elif not retired and not a['qty'] and signal=='BUY' and not blocked(a) and 0<=time.time()-(stamp+3600)<3600: effective='BUY'
            plan=entry_plan(a,close,atr(bars)) if effective=='BUY' else None
            if effective=='BUY' and not plan: effective='HOLD'
            if effective=='BUY' and a.get('alert_candle')!=stamp and a.get('last_signal')!='BUY':
                alerts.append(f"{symbol} | {fa(strategy)}\nقیمت مرجع: {close:,.6g} دلار\nحد ضرر فرضی: {plan['stop']:,.6g} | هدف فرضی: {plan['target']:,.6g}\nاعتبار تا: {datetime.datetime.fromtimestamp(stamp+7200,datetime.timezone.utc):%H:%M} UTC")
                a['alert_candle']=stamp
            a['last_signal']=effective
            accounts.append(dict(strategy=strategy,policy='EXIT_ONLY' if retired and a['qty'] else 'RETIRED' if retired else 'ACTIVE',signal=effective,equity=equity(a,close),cash=a['cash'],qty=a['qty'],stop=a.get('stop'),target=a.get('target'),plan=plan,drawdown=a.get('drawdown',0),max_drawdown=a.get('max_drawdown',0),risk_status='HALTED' if a.get('halted') else 'DAILY LIMIT' if blocked(a) else 'ACTIVE',history=a.get('history',[])[-720:]))
        markets.append(dict(symbol=symbol,price=close,candle=stamp,accounts=accounts))
    state['trades'].extend(new); state['version']=VERSION
    save(STATE,state); save(OUT,{'version':VERSION,'updated':int(time.time()),'markets':markets,'errors':errors,'trades':state['trades'][-100:],'mode':'PAPER','initial_cash':CFG['initial_cash'],'expected_accounts':len(CFG['crypto'])*len(ACTIVE_CRYPTO)+sum(1 for symbol in CFG['crypto'] for strategy in RETIRED_CRYPTO if symbol+':'+strategy in state['accounts']), 'expected_active_accounts':len(CFG['crypto'])*len(ACTIVE_CRYPTO), 'active_strategies':list(ACTIVE_CRYPTO),'risk':RISK})
    if new: notify('SHERPA | گزارش معاملات مجازی (معامله واقعی نیست)\n'+'\n'.join(f"{t['symbol']} | {fa(t['strategy'])} | {fa(t['side'])} @ {t['price']:.5g} دلار | {fa(t['reason'])}"+(f" | سود/زیان: {t['pnl']:+.2f} دلار" if t.get('pnl') is not None else '') for t in new)[-3500:],True)
    if alerts: notify('SHERPA | فرصت خرید آزمایشی\nصرفاً تحقیقاتی؛ سفارش واقعی نیست. قیمت ورود تضمین نشده است.\n'+'\n'.join(alerts)[:3500],True)
    if errors: notify('SHERPA | هشدار داده: '+', '.join(e['symbol'] for e in errors)[:3500])
    day=utc_day(time.time())
    if state.get('report_day')!=day and markets:
        active=[a for m in markets for a in m['accounts'] if a['policy']=='ACTIVE']
        legacy=[a for m in markets for a in m['accounts'] if a['policy']!='ACTIVE']
        total=sum(a['equity'] for a in active)
        lines=['SHERPA | خلاصه روزانه (مجازی)',day+' UTC',f"حساب‌های فعال: {len(active)}/{len(CFG['crypto'])*len(ACTIVE_CRYPTO)} | ارزش گزارش‌شده: {total:,.2f} دلار",f"موقعیت باز فعال: {sum(a['qty']>0 for a in active)} | فرصت خرید: {sum(a['signal']=='BUY' for a in active)}",f"حساب‌های قدیمی بازگشت به میانگین: {len(legacy)} (بدون ورود جدید) | موقعیت باز: {sum(a['qty']>0 for a in legacy)}"]
        for m in markets:
            aa=[a for a in m['accounts'] if a['policy']=='ACTIVE']
            lines.append(m['symbol']+' | '+ '، '.join(f"{fa(a['strategy'])}: {'موقعیت باز' if a['qty'] and a['signal']!='EXIT' else fa(a['signal'])}" for a in aa))
        lines.append(f'خطاهای داده: {len(errors)} | جزئیات در داشبورد')
        if notify('\n'.join(lines),True): state['report_day']=day; save(STATE,state)
if __name__=='__main__':main()
