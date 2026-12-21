import unittest
from main import process, execute, FEE, SLIP, ACTIVE_CRYPTO
from signal_tracker import observe
from backtest import STRATEGIES
class Policy(unittest.TestCase):
    def bars(self): return [(i*3600,100,101,99,100) for i in range(61)]
    def test_no_new_entry(self):
        a={'cash':1000,'qty':0,'last':59*3600}
        self.assertEqual(process(self.bars(),a,'mean_reversion',lambda _: {'mean_reversion':'BUY'},allow_entry=False),[])
        self.assertEqual(a['qty'],0)
    def test_existing_exit(self):
        a={'cash':1000,'qty':0,'last':59*3600}; execute(a,'BUY',100,1,FEE,SLIP,2)
        t=process(self.bars(),a,'mean_reversion',lambda _: {'mean_reversion':'EXIT'},allow_entry=False)
        self.assertEqual(t[0]['side'],'EXIT'); self.assertEqual(a['qty'],0)
    def test_no_new_observation(self):
        snap={'updated':3700,'markets':[{'symbol':'X','candle':0,'price':100,'accounts':[{'strategy':'mean_reversion','signal':'BUY','plan':{'stop':95},'qty':0,'risk_status':'ACTIVE'}]}]}
        self.assertEqual(observe(snap,{},3701),0)
    def test_strategy_scope(self):
        self.assertNotIn('mean_reversion',ACTIVE_CRYPTO); self.assertNotIn('mean_reversion',STRATEGIES)
