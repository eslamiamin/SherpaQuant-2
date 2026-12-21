import unittest,tempfile,json
from pathlib import Path
from run import review,message
class ReviewTest(unittest.TestCase):
    def test_missing(self):
        with tempfile.TemporaryDirectory() as d:
            r=review(Path(d),1000000); self.assertTrue(r['issues']); self.assertIsNone(r['strategies']['trend']['cumulative_return']); self.assertIn('تتر',message(r))
    def test_coverage_and_legacy(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); now=1000000
            def put(p,x):
                f=root/p;f.parent.mkdir(exist_ok=True,parents=True);f.write_text(json.dumps(x))
            put('config.json',{'crypto':['BTC'],'initial_cash':1000})
            put('docs/data.json',{'updated':now,'mode':'PAPER','markets':[{'symbol':'BTC','candle':now-3700,'accounts':[{'strategy':'trend','policy':'ACTIVE','equity':1010},{'strategy':'breakout','policy':'ACTIVE','equity':990},{'strategy':'mean_reversion','signal':'BUY'}]}]})
            put('docs/health.json',{'updated':now,'history':[{'time':now,'stages':{'crypto':'OK'}},{'time':now,'stages':{'crypto':'OK'}}]})
            put('storage/state.json',{'accounts':{'BTC:trend':{},'BTC:breakout':{}},'trades':[]})
            put('docs/market_monitor.json',{'updated':now,'forex_enabled':False,'tether':{'status':'UNAVAILABLE'}})
            put('storage/signal_observations.json',{'records':{}});put('storage/research_history.json',{'BTC':[[1,2,3,1,2]]})
            r=review(root,now); self.assertEqual(r['fresh_accounts'],2);self.assertAlmostEqual(r['strategies']['trend']['cumulative_return'],.01);self.assertEqual(r['observed_hour_slots'],1);self.assertTrue(any('Retired strategy BUY' in s for s in r['issues']));self.assertIsNone(r['signals']['4']['mean_return'])
            r=review(root,now+8000);self.assertEqual(r['fresh_accounts'],0);self.assertIsNone(r['strategies']['trend']['cumulative_return'])
if __name__=='__main__': unittest.main()
