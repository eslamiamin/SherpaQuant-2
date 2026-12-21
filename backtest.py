"""Independent historical simulations. Never reads/writes paper accounts or sends signals."""
import json, math, statistics, time
from main import ROOT, CFG, RISK, FEE, SLIP, decisions, process, fetch, save, equity, VERSION
CACHE=ROOT/'storage/research_history.json'
REPORT=ROOT/'docs/research.json'
MAX_BARS=8760+60
WARMUP=60
STRATEGIES=('trend','mean_reversion','breakout','ema_cross','trend_pullback')

def ema(xs, period):
    value=xs[0]; alpha=2/(period+1)
    for x in xs[1:]: value += alpha*(x-value)
    return value

def research_decisions(xs):
    result=decisions(xs); fast=ema(xs,12); slow=ema(xs,26); long=statistics.mean(xs[-48:]); short=statistics.mean(xs[-12:]); p=xs[-1]
    result['ema_cross']='BUY' if fast>slow else 'EXIT'
    result['trend_pullback']='BUY' if short>long and long<p<short else 'EXIT' if p<long or short<=long else 'HOLD'
    return result

def merge_bars(old,new):
    merged={int(b[0]):tuple(b) for b in old}
    merged.update({int(b[0]):tuple(b) for b in new})
    return [merged[t] for t in sorted(merged)][-MAX_BARS:]

def contiguous_tail(bars):
    start=0
    for i in range(1,len(bars)):
        if bars[i][0]-bars[i-1][0]!=3600: start=i
    return bars[start:]

def validate(bars):
    if any(len(b)!=5 or b[0]%3600 or not all(math.isfinite(x) and x>0 for x in b[1:]) or b[2]<max(b[1],b[4]) or b[3]>min(b[1],b[4]) for b in bars): raise ValueError('Invalid archived candles')
    if any(b[0]-a[0]!=3600 for a,b in zip(bars,bars[1:])): raise ValueError('Non-contiguous candles')

def simulate(bars,start,end,strategy):
    if not WARMUP<=start<end<=len(bars): raise ValueError('Invalid evaluation window')
    initial=CFG['initial_cash']; a={'cash':initial,'qty':0,'last':bars[start][0]-3600,'history':[],'peak':initial}
    # No capital, positions, risk state or trades cross the split. Only past candles warm indicators.
    # Chunking preserves complete equity history despite the live engine's retention cap.
    trades=[]; history=[]
    for left in range(start,end,720):
        right=min(end,left+720)
        a['history']=[]
        trades.extend(process(bars[left-WARMUP:right],a,strategy,research_decisions))
        history.extend(a['history'])
    last=bars[end-1][4]; marked=equity(a,last); liquidated=a['cash']+a['qty']*last*(1-SLIP)*(1-FEE)
    pnl=[t['pnl'] for t in trades if t['side']=='EXIT' and t.get('pnl') is not None]
    gains=sum(x for x in pnl if x>0); losses=-sum(x for x in pnl if x<0)
    final_dd=max(0,1-liquidated/a['peak']) if a['peak'] else 1
    # Benchmark invests only at the beginning; same costs, mark-to-liquidation at end.
    gross=last*(1-SLIP)*(1-FEE)/(bars[start][1]*(1+SLIP)*(1+FEE))
    # Downsample for dashboard while keeping final point; metrics use complete path.
    stride=max(1,math.ceil(len(history)/300)); curve=history[::stride]
    if curve[-1]['time']!=history[-1]['time']: curve.append(history[-1])
    curve=[{'time':p['time'],'equity':p['equity']} for p in curve]
    return {'strategy':strategy,'start':bars[start][0],'end':bars[end-1][0]+3600,'hours':end-start,'initial':initial,'equity':marked,'net_liquidation':liquidated,'return':liquidated/initial-1,'max_drawdown':max(a.get('max_drawdown',0),final_dd),'closed_trades':len(pnl),'win_rate':sum(x>0 for x in pnl)/len(pnl) if pnl else None,'profit_factor':gains/losses if losses else None,'expectancy':statistics.mean(pnl) if pnl else None,'fees_paid':sum(t['fee'] for t in trades),'open_position':bool(a['qty']),'halted':bool(a.get('halted')),'benchmark_full':gross-1,'benchmark_25':.25*(gross-1),'curve':curve}

def evaluate(bars):
    validate(bars)
    if len(bars)<WARMUP+120: raise ValueError('Need at least 180 contiguous closed hourly candles')
    split=WARMUP+int((len(bars)-WARMUP)*.7)
    return {'history_bars':len(bars),'history_start':bars[0][0],'history_end':bars[-1][0]+3600,'development':[simulate(bars,WARMUP,split,s) for s in STRATEGIES],'holdout':[simulate(bars,split,len(bars),s) for s in STRATEGIES]}

def refresh():
    archive=json.loads(CACHE.read_text()) if CACHE.exists() else {}; markets=[]; errors=[]
    for symbol in CFG['crypto']:
        try:
            fresh=fetch(symbol); merged=merge_bars(archive.get(symbol,[]),fresh); bars=contiguous_tail(merged); validate(bars); archive[symbol]=merged
            result=evaluate(bars); result['symbol']=symbol; markets.append(result)
        except Exception as e: errors.append({'symbol':symbol,'error':str(e)[:400]})
    save(CACHE,archive)
    save(REPORT,{'version':VERSION,'updated':int(time.time()),'source':'Kraken closed hourly candles + local archive','mode':'HISTORICAL RESEARCH ONLY','fee_per_side':FEE,'slippage_per_side':SLIP,'risk':RISK,'markets':markets,'errors':errors,'strategies':list(STRATEGIES),'split':'70/30 chronological, fixed rules, no fitting','max_archive_bars':MAX_BARS})
    print(f'Research: {len(markets)} markets, {len(errors)} errors')

if __name__=='__main__': refresh()
