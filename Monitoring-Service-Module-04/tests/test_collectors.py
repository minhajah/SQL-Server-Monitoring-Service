import unittest
from pathlib import Path
from unittest.mock import Mock
from monitoring_service.collectors.runner import COLUMNS, PINNED, CollectorError, load_batches, run_collector

SQL = Path(__file__).resolve().parents[1] / 'sql' / 'collectors'

class CollectorTests(unittest.TestCase):
    def test_all_pins(self):
        import hashlib
        for e in PINNED.values():
            self.assertEqual(hashlib.sha256((SQL/e['file']).read_bytes()).hexdigest(), e['sha256'])
    def test_batches(self):
        for code in set(PINNED)-{'COL-11','COL-12','COL-16'}:
            self.assertEqual(len(load_batches(code, SQL)), 2)
    def test_deferred(self):
        for code in ('COL-11','COL-12','COL-16'):
            with self.assertRaises(CollectorError): load_batches(code, SQL)
    def test_unknown(self):
        with self.assertRaises(CollectorError): load_batches('../x', SQL)
    def test_no_authorization(self):
        c=Mock()
        with self.assertRaises(CollectorError): run_collector(c,'COL-01',SQL,expected_server='LAB')
        c.cursor.assert_not_called()
    def test_missing_file(self):
        with self.assertRaises(CollectorError): load_batches('COL-01', SQL/'missing')
    def fake(self, rows, identity='LAB', columns=COLUMNS):
        c=Mock(); c.autocommit=True; cur=c.cursor.return_value
        cur.fetchone.side_effect=[(identity,15,3),None]
        def execute(s):
            cur.description=None if 'USE master' in s or 'SERVERPROPERTY' in s and s.startswith('SELECT') else [(x,) for x in columns]
        cur.execute.side_effect=execute; cur.nextset.return_value=None
        cur.fetchmany.side_effect=[rows, []]
        return c,cur
    def test_success(self):
        row=tuple(range(12)); c,cur=self.fake([row]); self.assertEqual(run_collector(c,'COL-01',SQL,expected_server='LAB',authorized=True),(row,)); cur.close.assert_called_once()
    def test_wrong_identity(self):
        c,cur=self.fake([],identity='OTHER')
        with self.assertRaises(CollectorError): run_collector(c,'COL-01',SQL,expected_server='LAB',authorized=True)
        self.assertEqual(cur.execute.call_count,1)
    def test_wrong_schema(self):
        c,cur=self.fake([],columns=('bad',))
        with self.assertRaises(CollectorError): run_collector(c,'COL-01',SQL,expected_server='LAB',authorized=True)
    def test_row_limit(self):
        c,cur=self.fake([tuple(range(12))]*2)
        with self.assertRaises(CollectorError): run_collector(c,'COL-01',SQL,expected_server='LAB',authorized=True,max_rows=1)
    def test_empty(self):
        c,cur=self.fake([])
        with self.assertRaises(CollectorError): run_collector(c,'COL-01',SQL,expected_server='LAB',authorized=True)
