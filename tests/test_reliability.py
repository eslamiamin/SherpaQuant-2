import unittest, tempfile, os, json, sys, subprocess
from pathlib import Path
from unittest.mock import patch, Mock
import reliability, operations, market_monitor as m
class Reliability(unittest.TestCase):
    def test_retry_then_success(self):
        f=Mock(side_effect=[TimeoutError(),OSError(),42]); sleep=Mock()
        self.assertEqual(reliability.retry(f,sleep=sleep),42)
        self.assertEqual([c.args[0] for c in sleep.call_args_list],[10,60])
    def test_permanent_http(self):
        from urllib.error import HTTPError
        f=Mock(side_effect=HTTPError('https://example.org',403,'',{},None)); sleep=Mock()
        with self.assertRaises(HTTPError): reliability.retry(f,sleep=sleep)
        sleep.assert_not_called()
    def test_isolation_rollback(self):
        with tempfile.TemporaryDirectory() as d, patch.object(operations,'ROOT',Path(d)), patch.dict(os.environ,{'SHERPA_NOTIFY_QUEUE':str(Path(d)/'queue')}):
            p=Path(d)/'state';p.write_text('original');q=Path(d)/'queue';q.write_text('previous')
            def bad(*a,**k): p.write_text('partial');q.write_text('bad');raise subprocess.TimeoutExpired('x',1)
            with patch.object(operations.subprocess,'run',side_effect=bad):
                r=operations.stage('x','x.py',('state',),1)
            self.assertEqual(r['status'],'FAILED');self.assertEqual(p.read_text(),'original');self.assertEqual(q.read_text(),'previous')
    def test_bitpin_fallback_and_gaps(self):
        import types
        now=200*3600+600; raw=[[i*3600000,100,101,99,100,1] for i in range(130,201) if i!=180]
        client=Mock();client.__enter__=Mock(return_value=client);client.__exit__=Mock(return_value=False);client.fetch_ohlcv.side_effect=[OSError(),raw]
        mod=types.SimpleNamespace(Bitpin=Mock(return_value=client),Config=Mock())
        with patch.dict(sys.modules,{'bitpin_sdk':mod}): bars,domain=m.bitpin_bars(now)
        self.assertEqual(domain,'ir');self.assertEqual(bars[-1][0],199*3600);self.assertIsNone(m.observation('USDT/TMN',bars,now,'Bitpin','TMN')['research'])
    def test_degraded_stages_continue(self):
        with tempfile.TemporaryDirectory() as d, patch.object(operations,'HEALTH',Path(d)/'health.json'),patch.object(operations,'notify',return_value=True),patch.object(operations,'stage',side_effect=[{'name':'crypto','status':'OK'},{'name':'research','status':'FAILED'},{'name':'monitor','status':'OK'},{'name':'signals','status':'OK'}]) as stage:
            operations.run();self.assertEqual(stage.call_count,4);self.assertEqual(json.loads(operations.HEALTH.read_text())['status'],'DEGRADED')
