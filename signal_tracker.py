"""Prospective BUY snapshot study; no account mutation or execution authority."""
import json, time, math, os, statistics
from main import ROOT, FEE, SLIP, save, notify, utc_day, ACTIVE_CRYPTO
LEDGER=ROOT/'storage/signal_observations.json'
REPORT=ROOT/'docs/signals.json'
HORIZONS=(4,24)

def observe(snapshot, records, now):
    if not 0<=now-snapshot['updated']<=3600: return 0
    added=0
    for m in snapshot['markets']:
        candle=m['candle']
        if not 0<=now-(candle+3600)<3600: continue
        for a in m['accounts']:
            if a['strategy'] not in ACTIVE_CRYPTO or a.get('policy','ACTIVE')!='ACTIVE' or a['signal']!='BUY' or not a.get('plan') or a.get('qty') or a.get('risk_status')!='ACTIVE': continue
            key=f"{m['symbol']}:{a['strategy']}:{candle}"
            if key in records: continue
            records[key]={'symbol':m['symbol'],'strategy':a['strategy'],'source_candle':candle,'observed':now,'entry_bar':(now//3600+1)*3600,'reference':m['price'],'fee':FEE,'slippage':SLIP,'outcomes':{}}
            added+=1
    return added

def evaluate(records,archive,now):
    indexes={s:{int(b[0]):b for b in bars} for s,bars in archive.items()}
    for r in records.values():
        idx=indexes.get(r['symbol'],{}); entry=r['entry_bar']
        for h in HORIZONS:
            key=str(h)
            if key in r['outcomes'] or now<entry+h*3600: continue
            bars=[idx.get(entry+i*3600) for i in range(h)]
            if not all(b and len(b)==5 and all(math.isfinite(x) and x>0 for x in b[1:]) and b[2]>=max(b[1],b[4]) and b[3]<=min(b[1],b[4]) for b in bars):
                if now>=entry+h*3600+7*86400: r['outcomes'][key]={'status':'MISSING_DATA'}
                continue
            op=bars[0][1]; end=bars[-1][4]; fee=r['fee']; slip=r['slippage']
            net=end*(1-slip)*(1-fee)/(op*(1+slip)*(1+fee))-1
            r['outcomes'][key]={'status':'EVALUATED','net_return':net,'entry_open':op,'exit_close':end,'mfe':max(b[2] for b in bars)/op-1,'mae':min(b[3] for b in bars)/op-1}

def summarize(records):
    groups={}
    for r in records.values():
        groups.setdefault((r['symbol'],r['strategy']),[]).append(r)
    rows=[]
    for (symbol,strategy),rs in sorted(groups.items()):
        row={'symbol':symbol,'strategy':strategy,'observations':len(rs),'horizons':{}}
        for h in HORIZONS:
            outcomes=[r['outcomes'].get(str(h),{}) for r in rs]; vals=[o['net_return'] for o in outcomes if o.get('status')=='EVALUATED']
            row['horizons'][str(h)]={'evaluated':len(vals),'missing':sum(o.get('status')=='MISSING_DATA' for o in outcomes),'pending':sum(not o for o in outcomes),'positive_rate':sum(v>0 for v in vals)/len(vals) if vals else None,'mean_return':statistics.mean(vals) if vals else None}
        rows.append(row)
    return rows

def run():
    now=int(time.time()); state=json.loads(LEDGER.read_text()) if LEDGER.exists() else {'records':{},'report_day':None}
    records=state['records']; errors=[]
    if os.getenv('SHERPA_CAPTURE_SIGNALS')=='1':
        try: observe(json.loads((ROOT/'docs/data.json').read_text()),records,now)
        except (OSError,ValueError,KeyError,TypeError): errors.append('Snapshot unavailable or invalid')
    else: errors.append('New observations skipped: crypto stage not available')
    try: evaluate(records,json.loads((ROOT/'storage/research_history.json').read_text()),now)
    except (OSError,ValueError,KeyError,TypeError): errors.append('Archive unavailable or invalid')
    # 120-day rolling study; export ledger before older observations age out.
    state['records']=records={k:r for k,r in records.items() if now-r['observed']<=120*86400}
    rows=summarize(records); day=utc_day(now)
    if state.get('report_day')!=day:
        lines=['SHERPA | ارزیابی آینده‌نگر سیگنال‌ها (صرفاً تحقیقاتی)',f'موقعیت‌های خرید مشاهده‌شده: {len(records)}']
        for h in HORIZONS:
            vals=[r['outcomes'][str(h)]['net_return'] for r in records.values() if r['outcomes'].get(str(h),{}).get('status')=='EVALUATED']
            lines.append(f'{h} ساعت: {len(vals)} ارزیابی‌شده'+(f' | مثبت پس از هزینه: {sum(v>0 for v in vals)/len(vals):.1%}' if vals else ' | در انتظار نتیجه'))
        lines.append('مشاهدات هم‌پوشان، معاملات مستقل نیستند. این بخش دسترسی اجرای معامله ندارد.')
        if notify('\n'.join(lines),False): state['report_day']=day
    save(LEDGER,state); save(REPORT,{'updated':now,'version':'alpha.8','observations':len(records),'rows':rows,'errors':errors,'recent':sorted(records.values(),key=lambda r:r['observed'],reverse=True)[:30]})
if __name__=='__main__': run()
