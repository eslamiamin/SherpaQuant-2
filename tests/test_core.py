import unittest
from main import execute, decisions, process
class Core(unittest.TestCase):
 def test_roundtrip(self):
  a={'cash':1000,'qty':0}; execute(a,'BUY',100,1,.0026,.001); execute(a,'EXIT',100,2,.0026,.001); self.assertLess(a['cash'],1000); self.assertEqual(a['qty'],0)
 def test_repeat(self):
  a={'cash':1000,'qty':0}; execute(a,'BUY',100,1,0,0); self.assertIsNone(execute(a,'BUY',100,2,0,0))
 def test_flat(self): self.assertEqual(decisions([100]*60)['mean_reversion'],'EXIT')
 def test_no_replay(self):
  bars=[(i*3600,100,101,99,100+i*.01) for i in range(65)]; a={'cash':1000,'qty':0,'last':0}; process(bars,a,'trend'); self.assertEqual(process(bars,a,'trend'),[])
