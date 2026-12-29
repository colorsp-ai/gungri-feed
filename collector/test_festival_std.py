import datetime, unittest
from . import festival_std as F

XML = open(__file__.replace('test_festival_std.py', 'mock_festival.xml'), encoding='utf-8').read()


class T(unittest.TestCase):
    def test_collect(self):
        new, seen = F.collect(F.cfg(), 'K', datetime.date(2026, 12, 29), lambda *a, **k: XML)
        self.assertEqual(seen, 4)
        self.assertEqual(sorted(x['name'] for x in new), ['구리 한강 해맞이 축제', '남양주 겨울 빛축제'])
        r = [x for x in new if x['name'].startswith('구리')][0]
        self.assertEqual((r['region'], r['city'], r['start_date'], r['organizer']), ('경기', '구리시', '2027-01-01', '구리시'))
        self.assertTrue(r['feedId'].startswith('FS-E-'))

    def test_merge_dedup_with_tourapi(self):
        old = [{'feedId': 'TA-E-1', 'name': '구리 한강 해맞이 축제', 'start_date': '2027-01-01'}, {'feedId': 'FS-E-old', 'start_date': '2026-12-30'}]
        new = [{'feedId': 'FS-E-a', 'name': '구리 한강 해맞이 축제', 'start_date': '2027-01-01'}, {'feedId': 'FS-E-b', 'name': '다른 축제', 'start_date': '2027-01-02'}]
        out = F.merge(old, new)
        self.assertEqual([x['feedId'] for x in out], ['TA-E-1', 'FS-E-b'])


if __name__ == '__main__':
    unittest.main()
