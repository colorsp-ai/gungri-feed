import json, os, tempfile, unittest
from collector import durunubi as d, durunubi_mock as m
class T(unittest.TestCase):
    def test_mock(self):
        o = tempfile.mkdtemp()
        self.assertEqual(d.main(['--mock', '--out', o]), 0)
        f = json.load(open(os.path.join(o, 'gungri_trails.json'), encoding='utf-8'))
        self.assertEqual(f['schema'], 'GUNGRI_TRAILS_V1'); t = {x['id']: x for x in f['trails']}
        self.assertEqual(t['DN-C1']['route'], '예시 해파랑길'); self.assertEqual(t['DN-C1']['min'], 90); self.assertEqual(t['DN-C1']['level'], '쉬움')
        self.assertLessEqual(len(t['DN-C1']['line']), 140); self.assertGreaterEqual(len(t['DN-C1']['line']), 2)
        self.assertNotIn('<', t['DN-C1']['summary']); self.assertEqual(t['DN-C1']['flags'], [])
        self.assertTrue(any('확인' in x or '불일치' in x for x in t['DN-C2']['flags']))
        self.assertNotIn('line', t['DN-C3']); self.assertEqual(t['DN-C3']['min'], 120)
    def test_cache(self):   # 두 번째 실행에서는 바뀌지 않은 GPX 를 다시 받지 않는다
        calls = []
        def f(u): calls.append(u); return m.fetch(u)
        st = {}; d.collect('K', d.DEF, f, state=st, log=lambda *_: None); n1 = sum('gpx' in c for c in calls)
        calls.clear(); d.collect('K', d.DEF, f, state=st, log=lambda *_: None)
        self.assertEqual(n1, 2); self.assertEqual(sum('mock/gpx' in c for c in calls), 0)
    def test_portal_error(self):
        with self.assertRaises(d.DurunubiError): d.parse_items(m.fetch('x?serviceKey=BAD'))
    def test_minutes(self):
        self.assertEqual(d.minutes('2시간 30분'), 150); self.assertEqual(d.minutes('90'), 90); self.assertEqual(d.minutes('3'), 180); self.assertIsNone(d.minutes('몰라'))
if __name__ == '__main__': unittest.main()
