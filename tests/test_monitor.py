import unittest, datetime as dt, tempfile, json, os
from pathlib import Path
from unittest.mock import patch
import market_monitor as m
import main

NOW=200*3600+600
XML=b'''<Envelope><Cube><Cube time="2026-12-18"><Cube currency="USD" rate="1.2"/><Cube currency="GBP" rate="0.8"/><Cube currency="JPY" rate="180"/></Cube><Cube time="2026-12-17"><Cube currency="USD" rate="1.1"/><Cube currency="GBP" rate="0.8"/><Cube currency="JPY" rate="165"/></Cube></Cube></Envelope>'''
def rows(): return [(i*3600,100,101,99,100) for i in range(130,201)]
def wallex(): return dict(s='ok',**{k:[r[i] for r in rows()] for i,k in enumerate('tohlc')})
def twelve(symbol='EUR/USD'):
    return {'meta':{'symbol':symbol,'interval':'1h','timezone':'UTC'},'values':[dict(datetime=dt.datetime.fromtimestamp(r[0],m.UTC).strftime('%Y-%m-%d %H:%M:%S'),**dict(zip(('open','high','low','close'),r[1:]))) for r in reversed(rows())]}
class Monitor(unittest.TestCase):
    def test_cross_rates(self):
        r=m.ecb_rates(XML,dt.date(2026,12,21)); self.assertAlmostEqual(r[0]['price'],1.2);self.assertAlmostEqual(r[1]['price'],1.5);self.assertAlmostEqual(r[2]['price'],150);self.assertEqual(r[0]['date'],'2026-12-18')
    def test_ecb_stale_and_future(self):
        self.assertEqual(m.ecb_rates(XML,dt.date(2026,12,25))[0]['status'],'STALE')
        with self.assertRaises(m.FeedError): m.ecb_rates(XML,dt.date(2026,12,17))
    def test_wallex_closed_only(self):
        r=m.wallex_bars(wallex(),NOW); self.assertEqual(r[-1][0],199*3600); self.assertEqual(len(r),70)
    def test_gap_rejected(self):
        d=wallex(); [v.pop(50) for k,v in d.items() if k!='s']
        with self.assertRaises(m.FeedError): m.wallex_bars(d,NOW)
    def test_malformed(self):
        d=wallex();d['h'][50]=98
        with self.assertRaises(m.FeedError): m.wallex_bars(d,NOW)
        d=wallex();d['c'].pop()
        with self.assertRaises(m.FeedError): m.wallex_bars(d,NOW)
    def test_twelve_order_and_meta(self):
        r=m.twelve_bars(twelve(),NOW,'EUR/USD');self.assertEqual(r[-1][0],199*3600)
        with self.assertRaises(m.FeedError):m.twelve_bars(twelve(),NOW,'GBP/USD')
    def test_stale_no_research(self):
        r=m.observation('X',rows()[:-1],NOW+7200,'test','USD');self.assertIsNone(r['research']);self.assertIn('STALE',r['status'])
    def test_fx_gap_no_research(self):
        r=m.observation('X',rows()[:-3]+rows()[-2:-1],NOW,'test','USD');self.assertIsNone(r['research']);self.assertIsNone(r['change'])
    def test_private_feed_not_public(self):
        with tempfile.TemporaryDirectory() as d, patch.object(m,'REPORT',Path(d)/'out.json'), patch.object(m.time,'time',return_value=NOW), patch.object(m,'request',side_effect=[XML.replace(b'2026-12-18',b'1970-01-09').replace(b'2026-12-17',b'1970-01-08'),twelve('EUR/USD'),twelve('GBP/USD'),twelve('USD/JPY')]), patch.object(m,'bitpin_bars',return_value=(rows()[:-1],'org')), patch.object(m,'notify') as n, patch.dict(os.environ,{'TWELVE_DATA_API_KEY':'test-secret','SHERPA_TETHER_PUBLIC':'false'}):
            m.refresh(); text=m.REPORT.read_text();out=json.loads(text);self.assertEqual(len(out['fx_reference']),3);self.assertFalse(out['errors']);self.assertNotIn('price',out['tether']);self.assertTrue(all('price' not in x for x in out['fx_hourly']));self.assertNotIn('test-secret',text);self.assertFalse(n.call_args.args[1]);self.assertIn('USDT/TMN',n.call_args.args[0])
    def test_queue_no_http(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{'TELEGRAM_BOT_TOKEN':'token','TELEGRAM_CHAT_ID':'id','SHERPA_NOTIFY_QUEUE':str(Path(d)/'q')}), patch('main.urllib.request.urlopen') as call:
            self.assertTrue(main.notify('hello',True));call.assert_not_called();self.assertEqual(json.loads((Path(d)/'q').read_text()),{'message':'hello','subscribers':True})
if __name__=='__main__':unittest.main()
