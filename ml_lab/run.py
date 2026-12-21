"""Standalone read-only ML research. Never imports the trading engine."""
import json, math, statistics, time, html
from pathlib import Path
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import brier_score_loss, log_loss, balanced_accuracy_score, roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
HORIZON = 4
LOOKBACK = 48
MIN_TRAIN, MIN_TEST = 240, 60
FEATURES = ('return_1h','return_6h','return_24h','volatility_24h','distance_sma_12','distance_sma_48','range_1h')

def clean(rows, now):
    out=[]
    for row in rows:
        if len(row)!=5: raise ValueError('Invalid candle length')
        t,o,h,l,c=map(float,row)
        if not all(math.isfinite(v) for v in (t,o,h,l,c)) or t%3600 or min(o,h,l,c)<=0 or h<max(o,c) or l>min(o,c): raise ValueError('Invalid candle')
        if t+3600<=now: out.append((int(t),o,h,l,c))
    out.sort()
    if len({b[0] for b in out})!=len(out): raise ValueError('Duplicate candles')
    start=0
    for i in range(1,len(out)):
        if out[i][0]-out[i-1][0]!=3600: start=i
    return out[start:]

def features(bars,i):
    c=bars[i][4]; closes=[b[4] for b in bars[i-47:i+1]]
    returns=[math.log(b/a) for a,b in zip(closes[-25:-1],closes[-24:])]
    return [math.log(c/bars[i-k][4]) for k in (1,6,24)]+[statistics.pstdev(returns),c/statistics.mean(closes[-12:])-1,c/statistics.mean(closes)-1,(bars[i][2]-bars[i][3])/c]

def samples(bars,fee,slip):
    result=[]
    for i in range(LOOKBACK-1,len(bars)-HORIZON):
        # Features at candle close i; hypothetical entry at next open, exit at close i+4.
        entry=bars[i+1][1]*(1+slip)*(1+fee)
        exit_=bars[i+HORIZON][4]*(1-slip)*(1-fee)
        result.append((bars[i][0]+3600,bars[i+HORIZON][0]+3600,features(bars,i),int(exit_>entry)))
    return result

def split(rows):
    k=int(len(rows)*.7)
    if k>=len(rows): raise ValueError('Insufficient samples')
    test=rows[k:]
    train=[r for r in rows[:k] if r[1]<test[0][0]] if test else []
    if len(train)<MIN_TRAIN or len(test)<MIN_TEST: raise ValueError('Insufficient purged train/holdout samples')
    return train,test

def model():
    return make_pipeline(StandardScaler(),LogisticRegression(C=1.0,max_iter=1000,random_state=17))

def regime(bars):
    cs=[b[4] for b in bars[-48:]]; ratio=statistics.mean(cs[-12:])/statistics.mean(cs)-1
    return 'UPTREND' if ratio>.005 else 'DOWNTREND' if ratio<-.005 else 'SIDEWAYS'

def evaluate(rows,fee,slip,now):
    bars=clean(rows,now)
    if len(bars)<LOOKBACK+HORIZON: raise ValueError('Insufficient continuous history')
    records=samples(bars,fee,slip); train,test=split(records)
    y=[r[3] for r in train]; yt=[r[3] for r in test]
    if len(set(y))<2: raise ValueError('Training has one class')
    m=model(); m.fit([r[2] for r in train],y)
    p=m.predict_proba([r[2] for r in test])[:,1]; base=sum(y)/len(y)
    # Latest estimate uses a fresh fit on all matured labels, not the holdout model.
    m2=model(); m2.fit([r[2] for r in records],[r[3] for r in records])
    asof=bars[-1][0]+3600; fresh=0<=now-asof<=7200
    return {'status':'RESEARCH' if fresh else 'STALE', 'regime':regime(bars),'asof':asof,'history_bars':len(bars), 'train_samples':len(train),'holdout_samples':len(test),'train_last_label_time':train[-1][1],'holdout_first_feature_time':test[0][0], 'holdout_positive_rate':sum(yt)/len(yt),'baseline_train_positive_rate':base,'brier':float(brier_score_loss(yt,p)), 'baseline_brier':float(brier_score_loss(yt,[base]*len(yt))), 'log_loss':float(log_loss(yt,p,labels=[0,1])), 'balanced_accuracy':float(balanced_accuracy_score(yt,p>=.5)) if len(set(yt))==2 else None, 'roc_auc':float(roc_auc_score(yt,p)) if len(set(yt))==2 else None,'latest_probability':float(m2.predict_proba([features(bars,len(bars)-1)])[0,1]) if fresh else None,'forecast_due':asof+HORIZON*3600 if fresh else None}

def generate(archive,config,now):
    fee,slip=float(config['fee']),float(config['slippage'])
    if not (0<=fee<.1 and 0<=slip<.1): raise ValueError('Invalid cost assumptions')
    results={}
    for s in config['crypto']:
        try: results[s]=evaluate(archive.get(s,[]),fee,slip,now)
        except (ValueError,TypeError,IndexError,KeyError,ArithmeticError) as e: results[s]={'status':'UNAVAILABLE','reason':str(e)[:160]}
    return {'mode':'RESEARCH ONLY — NO TRADING SIGNALS','updated':now,'horizon_hours':HORIZON,'fee_per_side':fee,'slippage_per_side':slip,'features':FEATURES,'model':'StandardScaler + regularized logistic regression','markets':results}

def render(report):
    def num(x): return '—' if x is None else f'{x:.3f}'
    rows=[]
    for s,m in report['markets'].items():
        values=[s,m['status'],m.get('regime','—'),str(m.get('train_samples','—')),str(m.get('holdout_samples','—')),num(m.get('brier')),num(m.get('baseline_brier')),num(m.get('roc_auc')),num(m.get('latest_probability')),m.get('reason','')]
        rows.append('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in values)+'</tr>')
    return '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>SHERPA ML Research</title><style>body{background:#131720;color:#e9edf4;font:15px system-ui;padding:24px}h1{letter-spacing:2px}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:12px;border-bottom:1px solid #414956}th{color:#ffaf70}.wrap{overflow:auto}p{max-width:1000px;line-height:1.6}</style><h1>SHERPA / ML RESEARCH</h1><p>Research only. No order execution, allocation changes or trade alerts. Predicted probability is an uncalibrated model estimate that the next four-hour hypothetical round trip is positive after assumed costs. Lower Brier is better; compare to the training-frequency baseline. Holdout observations overlap and are not independent. Not evidence of profitability.</p><div class="wrap"><table><thead><tr>'+''.join('<th>'+x+'</th>' for x in ['Asset','Status','Regime','Train','Holdout','Brier','Baseline Brier','AUC','Latest estimate','Note'])+'</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div><p>Generated UTC: '+time.strftime('%Y-%m-%d %H:%M',time.gmtime(report['updated']))+'</p></html>'

def main():
    archive=json.loads((ROOT/'storage/research_history.json').read_text()); config=json.loads((ROOT/'config.json').read_text()); report=generate(archive,config,int(time.time()))
    out=ROOT/'ml-output'; out.mkdir(exist_ok=True)
    (out/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False)); (out/'report.html').write_text(render(report))
    print('ML research: '+', '.join(s+' '+m['status'] for s,m in report['markets'].items()))

if __name__=='__main__': main()
