import unittest
from signal_tracker import observe,evaluate,summarize
class Signals(unittest.TestCase):
    def setup_snapshot(self):
        return {'updated':3700,'markets':[{'symbol':'X','candle':0,'price':100,'accounts':[{'strategy':'trend','signal':'BUY','plan':{'stop':95},'qty':0,'risk_status':'ACTIVE'}]}]}
    def test_no_retroactive_entry_and_dedupe(self):
        r={}; self.assertEqual(observe(self.setup_snapshot(),r,3701),1); self.assertEqual(observe(self.setup_snapshot(),r,3702),0); self.assertEqual(next(iter(r.values()))['entry_bar'],7200)
    def test_stale(self):
        self.assertEqual(observe(self.setup_snapshot(),{},8000),0)
    def test_blocked(self):
        d=self.setup_snapshot();d['markets'][0]['accounts'][0]['risk_status']='HALTED'; self.assertEqual(observe(d,{},3701),0)
    def test_mature_cost_and_no_future(self):
        r={}; observe(self.setup_snapshot(),r,3701); b={'X':[(7200+i*3600,100,101,99,100) for i in range(24)]}; evaluate(r,b,7200+4*3600-1); self.assertEqual(next(iter(r.values()))['outcomes'],{});evaluate(r,b,7200+4*3600); self.assertLess(next(iter(r.values()))['outcomes']['4']['net_return'],0); self.assertEqual(summarize(r)[0]['horizons']['24']['pending'],1)
    def test_missing_not_loss(self):
        r={}; observe(self.setup_snapshot(),r,3701); evaluate(r,{},7200+24*3600+7*86400); a=summarize(r)[0]['horizons']['4']; self.assertEqual(a['missing'],1);self.assertIsNone(a['positive_rate'])
