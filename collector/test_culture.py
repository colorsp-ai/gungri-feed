import datetime, unittest
from . import culture

XML = open(__file__.replace('test_culture.py', 'mock_culture.xml'), encoding='utf-8').read()


class T(unittest.TestCase):
    def test_collect_filters(self):
        c = culture.cfg(); today = datetime.date(2026, 1, 3)
        new, seen = culture.collect(c, 'K', today, lambda *a, **k: XML)
        self.assertEqual(seen, 4)
        ids = sorted(x['feedId'] for x in new)
        self.assertEqual(ids, ['CP-E-1001', 'CP-E-1002'])   # 부산·상설(기간 120일 초과) 제외
        r = new[0] if new[0]['feedId'].endswith('1001') else new[1]
        self.assertEqual((r['region'], r['city'], r['fee'], r['start_date']), ('경기', '구리시', '무료', '2026-01-05'))
        self.assertTrue(r['source_label'].startswith('문화포털'))

    def test_merge_keeps_tourapi_and_replaces_cp(self):
        old = [{'feedId': 'TA-E-1', 'start_date': '2026-01-01'}, {'feedId': 'CP-E-9', 'start_date': '2026-01-02'}]
        out = culture.merge(old, [{'feedId': 'CP-E-1001', 'start_date': '2026-01-05'}], datetime.date(2026, 1, 3))
        self.assertEqual([x['feedId'] for x in out], ['TA-E-1', 'CP-E-1001'])

    def test_error_xml(self):
        with self.assertRaises(RuntimeError):
            culture.senuri.items('<r><header><resultCode>30</resultCode><resultMsg>KEY</resultMsg></header></r>')


if __name__ == '__main__':
    unittest.main()
