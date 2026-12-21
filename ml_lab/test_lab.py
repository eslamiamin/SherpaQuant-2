import unittest, math
from run import clean, features, samples, split, evaluate, generate, render

def fixture(n=720):
    p=100.; out=[]
    for i in range(n):
        c=p*(1+.012*math.sin(i*.47)+.003*math.cos(i*.13)); out.append((i*3600,p,max(p,c)*1.002,min(p,c)*.998,c)); p=c
    return out

class LabTest(unittest.TestCase):
    def test_future_not_features(self):
        b=fixture(); original=features(b,100); b[101:]=[]; self.assertEqual(original,features(b,100))
    def test_purge(self):
        tr,te=split(samples(fixture(),.0026,.001)); self.assertLess(tr[-1][1],te[0][0])
    def test_cost_label(self):
        b=[(i*3600,100,101,99,100) for i in range(100)]; self.assertTrue(all(r[3]==0 for r in samples(b,.0026,.001)))
    def test_open_candle_excluded(self):
        self.assertEqual(len(clean(fixture(),719*3600+2)),719)
    def test_gap(self):
        b=fixture(); del b[100]; self.assertEqual(len(clean(b,720*3600)),619)
    def test_invalid_duplicate(self):
        b=fixture(); b.append(b[-1]); self.assertRaises(ValueError,clean,b,720*3600)
    def test_evaluate(self):
        m=evaluate(fixture(),.0026,.001,720*3600+50); self.assertEqual(m['status'],'RESEARCH'); self.assertTrue(0<=m['latest_probability']<=1); self.assertLess(m['train_last_label_time'],m['holdout_first_feature_time'])
    def test_stale(self):
        m=evaluate(fixture(),.0026,.001,723*3600); self.assertIsNone(m['latest_probability'])
    def test_market_isolation(self):
        r=generate({'OK':fixture(),'BAD':[]},{'crypto':['OK','BAD'],'fee':.0026,'slippage':.001},720*3600); self.assertEqual(r['markets']['BAD']['status'],'UNAVAILABLE'); self.assertEqual(r['markets']['OK']['status'],'RESEARCH'); self.assertIn('NO TRADING SIGNALS',r['mode']); self.assertIn('Baseline Brier',render(r))

if __name__=='__main__': unittest.main()
