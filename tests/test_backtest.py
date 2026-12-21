import unittest, tempfile, json, math
from pathlib import Path
from unittest.mock import patch
import backtest as b
from main import CFG

def bars(n=360):
    out=[]
    for i in range(n):
        p=100+i*.04+3*math.sin(i/12); o=out[-1][4] if out else p
        out.append((i*3600,o,max(o,p)+.5,min(o,p)-.5,p))
    return out

class Research(unittest.TestCase):
    def test_archive_dedup_and_gap(self):
        xs=bars(); self.assertEqual(b.merge_bars(xs[:200],xs[150:]),xs)
        self.assertEqual(b.contiguous_tail(xs[:80]+xs[81:]),xs[81:])
    def test_split(self):
        r=b.evaluate(bars()); d=r['development'][0]; h=r['holdout'][0]
        self.assertEqual(d['end'],h['start']); self.assertEqual(d['hours']+h['hours'],300)
        self.assertEqual(len(r['holdout']),4); self.assertEqual(h['initial'],CFG['initial_cash'])
    def test_no_future(self):
        xs=bars(); a=b.simulate(xs,60,150,'trend'); ys=xs[:150]+bars()[150:]; ys[151]=(151*3600,1000,1100,900,1000)
        self.assertEqual(a,b.simulate(ys,60,150,'trend'))
    def test_no_trades(self):
        with patch('backtest.research_decisions',return_value={'trend':'HOLD'}): r=b.simulate(bars(),60,200,'trend')
        self.assertEqual(r['return'],0); self.assertEqual(r['closed_trades'],0); self.assertIsNone(r['win_rate']); self.assertEqual(r['max_drawdown'],0)
    def test_benchmark_cost(self):
        xs=[(i*3600,100,101,99,100) for i in range(200)]
        r=b.simulate(xs,60,200,'trend'); self.assertLess(r['benchmark_full'],0); self.assertAlmostEqual(r['benchmark_25'],r['benchmark_full']*.25)
    def test_chunks_and_determinism(self):
        xs=bars(1600); a=b.simulate(xs,60,1600,'ema_cross'); self.assertEqual(a,b.simulate(xs,60,1600,'ema_cross')); self.assertEqual(a['curve'][-1]['time'],xs[-1][0]+3599)
    def test_short_gap_rejected(self):
        with self.assertRaises(ValueError): b.evaluate(bars(100))
        with self.assertRaises(ValueError): b.evaluate(bars()[:100]+bars()[101:])
    def test_refresh_isolation(self):
        with tempfile.TemporaryDirectory() as p:
            root=Path(p); state=root/'state.json'; state.write_text('sentinel')
            with patch.object(b,'CACHE',root/'archive.json'),patch.object(b,'REPORT',root/'report.json'),patch.object(b,'CFG',{'crypto':['X','BAD'],'initial_cash':1000}),patch.object(b,'fetch',side_effect=[bars(),ValueError('missing')]): b.refresh()
            self.assertEqual(state.read_text(),'sentinel'); d=json.loads((root/'report.json').read_text()); self.assertEqual(len(d['markets']),1); self.assertEqual(len(d['errors']),1)

if __name__=='__main__': unittest.main()
