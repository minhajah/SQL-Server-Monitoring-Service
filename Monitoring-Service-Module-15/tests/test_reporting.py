import unittest
from unittest.mock import patch, MagicMock
from datetime import datetime, timezone, timedelta
from monitoring_service.reporting.html import read_daily, read_history, render, Report, ReportError

NOW=datetime.now(timezone.utc).replace(minute=0,second=0,microsecond=0)
class ReportingTests(unittest.TestCase):
    def test_no_authorization(self):
        with self.assertRaises(ReportError): read_daily(None,expected_server='test')
    def test_scope_required(self):
        with self.assertRaises(ValueError): read_daily(None,expected_server='test',mode='ALWAYS ON')
    def test_no_scope_for_all(self):
        with self.assertRaises(ValueError): read_daily(None,expected_server='test',instance_id=1)
    def test_boolean_scope(self):
        with self.assertRaises(ValueError): read_daily(None,expected_server='test',mode='STANDALONE',instance_id=True)
    def test_limit(self):
        with self.assertRaises(ValueError): read_daily(None,expected_server='test',max_rows=20001)
    @patch('monitoring_service.reporting.html._read',return_value=[((),False),((),True)])
    def test_bound_scope(self,read):
        r=read_daily(None,expected_server='test',authorized=True,mode='ALWAYS ON',instance_id=5,max_rows=10)
        self.assertTrue(r.truncated); self.assertEqual(read.call_args.args[3][1][1],(11,5))
    def test_empty(self):
        h=render(Report('CONSOLIDATED',NOW,(),(),False)); self.assertIn('No rows available',h); self.assertIn('Always On / HA',h)
    def test_escape_stale(self):
        r=(1,'COL-03','CPU-003','<script>','Server','&',NOW,98765,'Percent','SUCCESS','STALE')
        h=render(Report('STANDALONE',NOW,(),(r,),True)); self.assertNotIn('<script>',h); self.assertIn('&lt;script&gt;',h); self.assertNotIn('98765',h); self.assertIn('TRUNCATED',h)
    def test_current(self):
        r=(1,'COL-03','CPU-003','CPU','Server','host',NOW,87.123,'Percent','SUCCESS','CURRENT')
        self.assertIn('87.123',render(Report('STANDALONE',NOW,(),(r,),False)))
    def test_history_window(self):
        with self.assertRaises(ValueError): read_history(None,expected_server='test',start=NOW-timedelta(days=8),end=NOW)
    @patch('monitoring_service.reporting.html._read',return_value=[((),False)])
    def test_history(self,read):
        r=read_history(None,expected_server='test',start=NOW-timedelta(days=7),end=NOW,authorized=True)
        self.assertIn('Missing hours are not zero',render(r)); self.assertEqual(read.call_args.args[3][0][1][1].tzinfo,None)
    @patch('monitoring_service.reporting.html.Repository')
    def test_actual_read_path(self,repo):
        cur=repo.return_value._cursor.return_value; cur.fetchmany.side_effect=[[],[(1,),(2,)]]
        r=read_daily(MagicMock(),expected_server='test',authorized=True,max_rows=1)
        self.assertTrue(r.truncated); self.assertEqual(r.rows,((1,),)); cur.close.assert_called_once()
