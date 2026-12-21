import unittest
from unittest.mock import patch
from main import execute,decisions,process,entry_plan,update_risk,blocked,migrate,RISK,FEE,SLIP
class Core(unittest.TestCase):
 def account(self): return {'cash':1000,'qty':0,'last':59*3600}
 def bars(self, op=100, hi=101, lo=99, close=100): return [(i*3600,100,101,99,100) for i in range(60)]+[(60*3600,op,hi,lo,close)]
 def test_roundtrip(self):
  a=self.account();execute(a,'BUY',100,1,FEE,SLIP,2); t=execute(a,'EXIT',100,2,FEE,SLIP);self.assertLess(t['pnl'],0);self.assertEqual(a['qty'],0)
 def test_repeat(self):
  a=self.account();execute(a,'BUY',100,1,0,0);self.assertIsNone(execute(a,'BUY',100,2,0,0))
 def test_flat(self): self.assertEqual(decisions([100]*60)['mean_reversion'],'EXIT')
 def test_no_replay(self):
  a=self.account();process(self.bars(),a,'trend');self.assertEqual(process(self.bars(),a,'trend'),[]);self.assertEqual(len(a['history']),1)
 def test_size(self):
  p=entry_plan(self.account(),100,2);self.assertLessEqual(p['estimated_risk'],10.000001);self.assertLessEqual(p['price']*p['qty']*(1+FEE),250.000001)
 def test_stop_first(self):
  a=self.account()
  with patch('main.decisions',return_value={'trend':'BUY'}): t=process(self.bars(100,110,90,100),a,'trend')
  self.assertEqual([x['reason'] for x in t],['STRATEGY','STOP']);self.assertEqual(a['qty'],0)
 def test_gap(self):
  a=self.account();execute(a,'BUY',100,1,FEE,SLIP,2)
  with patch('main.decisions',return_value={'trend':'HOLD'}): t=process(self.bars(80,81,79,80),a,'trend')
  self.assertEqual(t[0]['reason'],'STOP_GAP');self.assertAlmostEqual(t[0]['price'],80*(1-SLIP))
 def test_drawdown(self):
  a=self.account();update_risk(a,100,0);a['cash']=890;update_risk(a,100,3600);self.assertTrue(blocked(a));self.assertTrue(a['halted'])
 def test_daily(self):
  a=self.account();update_risk(a,100,0);a['cash']=960;update_risk(a,100,3600);self.assertTrue(blocked(a));update_risk(a,100,86400);self.assertFalse(blocked(a))
 def test_migration(self):
  a={'cash':800,'qty':2,'last':0};migrate(a,[{'symbol':'X','strategy':'trend','side':'BUY','price':99,'qty':2,'fee':2}],'X','trend');self.assertEqual(a['basis'],200);self.assertEqual(a['cash'],800)
 def test_prior_candle_only(self):
  a=self.account()
  with patch('main.decisions',return_value={'trend':'HOLD'}) as m: process(self.bars(100,130,90,125),a,'trend')
  self.assertEqual(m.call_args.args[0][-1],100)
if __name__=='__main__': unittest.main()
