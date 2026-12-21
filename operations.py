"""Isolate stages, retain previous outputs on crashes, publish sanitized health."""
import json, os, subprocess, sys, time
from pathlib import Path
from main import ROOT, VERSION, save, notify, fa
STAGES=(('crypto','main.py',('storage/state.json','docs/data.json'),900),('research','backtest.py',('storage/research_history.json','docs/research.json'),900),('monitor','market_monitor.py',('docs/market_monitor.json',),900),('signals','signal_tracker.py',('storage/signal_observations.json','docs/signals.json'),60))
HEALTH=ROOT/'docs/health.json'

def stage(name,script,files,timeout):
    paths=[ROOT/p for p in files]
    queue=os.getenv('SHERPA_NOTIFY_QUEUE')
    if queue: paths.append(Path(queue))
    before={p:p.read_bytes() if p.exists() else None for p in paths}
    start=time.time()
    try:
        subprocess.run([sys.executable,str(ROOT/script)],cwd=ROOT,timeout=timeout,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if not all((ROOT/p).exists() for p in files): raise RuntimeError('Missing output')
        report=json.loads((ROOT/files[-1]).read_text())
        errors=list(report.get('errors',[]))
        if name=='monitor' and not errors:
            errors += [m for m in [report.get('tether',{}),*report.get('fx_hourly',[]),*report.get('fx_reference',[])] if 'STALE' in m.get('status','') or 'UNAVAILABLE' in m.get('status','')]
        if name in ('crypto','research') and not report.get('markets'): errors.append('no markets')
        return {'name':name,'status':'DEGRADED' if errors else 'OK','warnings':len(errors),'seconds':round(time.time()-start),'last_success':int(time.time())}
    except (subprocess.SubprocessError,OSError,ValueError,RuntimeError) as e:
        for p,raw in before.items():
            if raw is None: p.unlink(missing_ok=True)
            else: p.write_bytes(raw)
        return {'name':name,'status':'FAILED','reason':type(e).__name__,'seconds':round(time.time()-start)}

def run():
    try: previous=json.loads(HEALTH.read_text()) if HEALTH.exists() else {}
    except (OSError,ValueError): previous={}
    old={s['name']:s for s in previous.get('stages',[])}
    results=[]
    for args in STAGES:
        r=stage(*args)
        if args[0]=='crypto': os.environ['SHERPA_CAPTURE_SIGNALS']='0' if r['status']=='FAILED' else '1'
        if r['status']=='FAILED': r['last_success']=old.get(r['name'],{}).get('last_success')
        results.append(r)
    now=int(time.time()); status='OK' if all(r['status']=='OK' for r in results) else 'DEGRADED'
    day=time.strftime('%Y-%m-%d',time.gmtime(now)); key=';'.join(r['name']+':'+r['status'] for r in results)
    report={'version':VERSION,'updated':now,'status':status,'stages':results,'last_report_day':previous.get('last_report_day'),'history':(previous.get('history',[])+[{'time':now,'status':status,'stages':{r['name']:r['status'] for r in results}}])[-2160:]}
    if key!=previous.get('status_key') or day!=report['last_report_day']:
        if notify('SHERPA | سلامت سیستم: '+fa(status)+' | '+day+' UTC\n'+'\n'.join(f"{fa(r['name'])}: {fa(r['status'])} ({r.get('warnings',0)} هشدار)" for r in results),False): report['last_report_day']=day
    report['status_key']=key
    save(HEALTH,report)
    print('Health: '+status+' | '+key)
if __name__=='__main__':run()
