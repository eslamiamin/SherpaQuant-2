import unittest
from run import parse
class News(unittest.TestCase):
    def test_allowlist_window_and_duplicates(self):
        import email.utils
        now=1800000000
        def item(link,stamp): return f'<item><title>Policy update</title><link>{link}</link><pubDate>{email.utils.formatdate(stamp,usegmt=True)}</pubDate></item>'
        raw=('<rss><channel>'+item('https://www.ecb.europa.eu/a',now-10)*2+item('https://ecb.europa.eu.example.org/a',now-10)+item('https://www.ecb.europa.eu/b',now-90000)+item('https://www.ecb.europa.eu/c',now+100)+'</channel></rss>').encode()
        self.assertEqual(len(parse(raw,'ecb.europa.eu',now)),1)
    def test_invalid_feed(self):
        with self.assertRaises(ValueError): parse(b'<html/>','ecb.europa.eu',1)
