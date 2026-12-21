"""Read-only operational review. No trading, state writes or provider calls."""
import json, time, math, os, urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ACTIVE=('trend','breakout')
DAY=86400

def read(root,path,issues):
    try:
        obj=json.loads((root/path).read_text())
        if not isinstance(obj,dict): raise ValueError()
        return obj
    except (OSError,ValueError):
        issues.append('Missing or invalid '+path); return {}

def number(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def fresh(t,now,limit=10800):
    return number(t) and 0<=now-t<=limit

def review(root=ROOT,now=None):
    now=int(time.time()) if now is None else now; start=now-7*DAY; issues=[]
    cfg=read(root,'config.json',issues); data=read(root,'docs/data.json',issues); health=read(root,'docs/health.json',issues)
    state=read(root,'storage/state.json',issues); monitor=read(root,'docs/market_monitor.json',issues)
    sig=read(root,'storage/signal_observations.json',issues); archive=read(root,'storage/research_history.json',issues)
    expected=set(cfg.get('crypto',[])); initial=cfg.get('initial_cash'); expected_n=len(expected)
    if not expected_n or not number(initial) or initial<=0: issues.append('Invalid configuration'); initial=None
    if data.get('mode')!='PAPER': issues.append('Paper mode not verified')
    if not fresh(data.get('updated'),now,7500): issues.append('Crypto snapshot stale or missing')
    if not fresh(health.get('updated'),now): issues.append('Heartbeat stale or missing')
    stage={s['name']:s.get('status') for s in health.get('stages',[])}
    for n in ('crypto','research','monitor','signals'):
        if stage.get(n)!='OK': issues.append(n+' status: '+str(stage.get(n,'UNKNOWN')))
    rows={}; seen=set()
    for m in data.get('markets',[]):
        sym=m.get('symbol'); candle=m.get('candle')
        for a in m.get('accounts',[]):
            key=(sym,a.get('strategy'))
            if a.get('strategy') not in ACTIVE:
                if a.get('signal')=='BUY': issues.append('Retired strategy BUY: '+str(sym))
                continue
            if sym not in expected or key in seen or a.get('policy')!='ACTIVE': issues.append('Unexpected active account: '+str(key)); continue
            seen.add(key)
            if not number(candle) or not fresh(candle+3600,now,3900) or not number(a.get('equity')): continue
            rows[key]=a
    if len(rows)!=2*expected_n: issues.append('Incomplete fresh active account coverage')
    if not all(s+':'+k in state.get('accounts',{}) for s in expected for k in ACTIVE): issues.append('Incomplete saved account state')
    if not expected or any(not archive.get(s) for s in expected): issues.append('Incomplete candle archive')
    if monitor.get('forex_enabled') is not False: issues.append('Forex pause not verified')
    tether=monitor.get('tether',{}).get('status','UNKNOWN') if fresh(monitor.get('updated'),now) else 'STALE REPORT'
    if not tether.startswith('RECENT CLOSE'): issues.append('Tether feed not confirmed recent')
    hist=[r for r in health.get('history',[]) if number(r.get('time')) and start<=r['time']<=now]
    slots={int(r['time'])//3600 for r in hist}; crypto_ok={int(r['time'])//3600 for r in hist if r.get('stages',{}).get('crypto')=='OK'}
    strategies={}
    for k in ACTIVE:
        accounts=[a for (s,j),a in rows.items() if j==k]
        complete=bool(expected_n and len(accounts)==expected_n and initial)
        exits=[t for t in state.get('trades',[]) if t.get('strategy')==k and t.get('symbol') in expected and t.get('side')=='EXIT' and number(t.get('time')) and start<=t['time']<=now]
        pnls=[t['pnl'] for t in exits if number(t.get('pnl'))]
        strategies[k]={'fresh_accounts':len(accounts),'expected_accounts':expected_n,'cumulative_return':sum(a['equity'] for a in accounts)/(initial*expected_n)-1 if complete else None,'open_positions':sum(a.get('qty',0)>0 for a in accounts),'weekly_exits':len(exits),'weekly_realized_pnl_known':sum(pnls) if pnls else None,'weekly_exits_with_pnl':len(pnls),'max_account_drawdown':max((a.get('max_drawdown',0) for a in accounts),default=None)}
    signals={}
    for h in ('4','24'):
        rec=[r for r in sig.get('records',{}).values() if r.get('strategy') in ACTIVE and r.get('symbol') in expected and number(r.get('observed')) and start<=r['observed']<=now]
        outcomes=[r.get('outcomes',{}).get(h,{}) for r in rec]; vals=[o['net_return'] for o in outcomes if o.get('status')=='EVALUATED' and number(o.get('net_return'))]
        signals[h]={'observations':len(rec),'evaluated':len(vals),'positive_rate':sum(v>0 for v in vals)/len(vals) if vals else None,'mean_return':sum(vals)/len(vals) if vals else None,'missing':sum(o.get('status')=='MISSING_DATA' for o in outcomes)}
    return {'as_of':now,'window_days':7,'mode':'PAPER REVIEW','fresh_accounts':len(rows),'expected_accounts':2*expected_n,'observed_hour_slots':len(slots),'crypto_ok_hour_slots':len(crypto_ok),'stages':stage,'tether':tether,'strategies':strategies,'signals':signals,'issues':list(dict.fromkeys(issues))}

def pct(v): return 'داده کافی نیست' if v is None else f'{v:+.2%}'
def message(r):
    lines=['SHERPA | گزارش هفتگی آزمایشی (خصوصی)',f"حساب‌های تازه: {r['fresh_accounts']}/{r['expected_accounts']}",f"ساعت‌های ثبت‌شده در ۷ روز: {r['observed_hour_slots']} | کریپتوی سالم: {r['crypto_ok_hour_slots']}",'روند و شکست محدوده (بازده از شروع، نه بازده هفته):']
    for k,label in [('trend','روند'),('breakout','شکست محدوده')]:
        s=r['strategies'][k]; lines.append(f"{label}: {pct(s['cumulative_return'])} | خروج هفته: {s['weekly_exits']} | موقعیت باز: {s['open_positions']}")
    for h,s in r['signals'].items(): lines.append(f"سیگنال {h} ساعته: {s['evaluated']}/{s['observations']} ارزیابی | میانگین خالص: {pct(s['mean_return'])}")
    lines += ['تتر: '+('کندل تازه؛ باز بودن بازار نامشخص' if r['tether'].startswith('RECENT CLOSE') else 'داده تازه تأیید نشده'),f"موارد نیازمند بررسی: {len(r['issues'])}",'جزئیات: Actions → SHERPA weekly review → Artifact','معاملات واقعی خاموش؛ این گزارش تأیید سودآوری نیست.']
    return '\n'.join(lines)

def send(text):
    token=os.getenv('TELEGRAM_BOT_TOKEN'); chat=os.getenv('TELEGRAM_CHAT_ID')
    if not token or not chat: raise SystemExit('Admin Telegram secrets missing')
    req=urllib.request.Request(f'https://api.telegram.org/bot{token}/sendMessage',data=json.dumps({'chat_id':chat,'text':text}).encode(),headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=15) as response: ok=json.load(response).get('ok')
    except Exception: ok=False
    if not ok: raise SystemExit('Weekly Telegram delivery failed')

if __name__=='__main__':
    import sys
    out=ROOT/'audit_output'; out.mkdir(exist_ok=True)
    if '--send' in sys.argv: send((out/'summary.txt').read_text()); print('Admin report delivered')
    else:
        report=review(); (out/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False)); (out/'summary.txt').write_text(message(report)); print('Review saved; issues:',len(report['issues']))
