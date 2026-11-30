import unittest
from unittest.mock import patch, MagicMock
from datetime import datetime, timezone, timedelta
from monitoring_service.maintenance import inspect as m

class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.conn=MagicMock(); self.hour=(datetime.now(timezone.utc)-timedelta(hours=3)).replace(minute=0,second=0,microsecond=0)
    def test_disabled(self):
        with self.assertRaises(m.MaintenanceError): m.storage(self.conn,expected_server='test')
        self.conn.cursor.assert_not_called()
    def test_bad_hour(self):
        for h in (self.hour.replace(tzinfo=None), self.hour.replace(minute=1),datetime.now(timezone.utc)+timedelta(days=1)):
            with self.assertRaises(ValueError): m.aggregation_preview(self.conn,expected_server='test',hour=h,authorized=True)
    def test_bad_lookback(self):
        for n in (True,0,366):
            with self.assertRaises(ValueError): m.retention_history(self.conn,expected_server='test',lookback_days=n,authorized=True)
    def test_aggregation_only_preview(self):
        with patch.object(m,'_read',return_value=(m.Result(('ExecutionStatus',),(('PREVIEW ONLY',),),False),)) as r:
            m.aggregation_preview(self.conn,expected_server='test',hour=self.hour,authorized=True)
            self.assertIn('@AllowAggregation=0',r.call_args.args[3]); self.assertIsNone(r.call_args.args[4][0].tzinfo)
    def test_unexpected_aggregation_status(self):
        with patch.object(m,'_read',return_value=(m.Result(('ExecutionStatus',),(('SUCCESS',),),False),)):
            with self.assertRaises(m.MaintenanceError): m.aggregation_preview(self.conn,expected_server='test',hour=self.hour,authorized=True)
    def test_storage_limit(self):
        with patch.object(m,'Repository') as r:
            c=r.return_value._cursor.return_value
            c.description=[(x,) for x in ('TableName','TableRows','ReservedSpaceMB','UsedSpaceMB')]; c.fetchmany.return_value=[('x',1,2,1)]*1001; c.nextset.return_value=False
            result=m.storage(self.conn,expected_server='test',authorized=True)
            self.assertTrue(result.truncated); self.assertEqual(len(result.rows),1000); c.close.assert_called_once()
    def test_missing_result(self):
        with patch.object(m,'Repository') as r:
            c=r.return_value._cursor.return_value; c.description=None; c.nextset.return_value=False
            with self.assertRaises(m.MaintenanceError): m.storage(self.conn,expected_server='test',authorized=True)
    def test_sanitized_error(self):
        with patch.object(m,'Repository',side_effect=RuntimeError('secret')):
            with self.assertRaises(m.MaintenanceError) as e: m.storage(self.conn,expected_server='test',authorized=True)
            self.assertNotIn('secret',str(e.exception))
    def test_retention_two_sets(self):
        with patch.object(m,'Repository') as r:
            c=r.return_value._cursor.return_value
            cols=[('DataCategory','RetentionDays','CutoffDateUTC','AgeEligibleRows'),('SettingKey','SettingValue','Description')]
            c.description=[(x,) for x in cols[0]]; c.fetchmany.side_effect=[[('raw',7,self.hour,1)],[('Retention','0','')]]
            def advance(): c.description=[(x,) for x in cols[1]]; return True
            calls=iter([True,False]); c.nextset.side_effect=lambda: advance() if next(calls) else False
            self.assertEqual(len(m.retention_preview(self.conn,expected_server='test',authorized=True)),2)
    def test_history_redaction(self):
        with patch.object(m,'Repository') as r:
            c=r.return_value._cursor.return_value
            cols=[m._HISTORY_SAFE+('ErrorMessage','ExecutedBy'),('RetentionExecutions','SuccessfulExecutions','FailedExecutions'),('ProtectedObject','ProtectedRows')]
            c.description=[(x,) for x in cols[0]]; c.fetchmany.side_effect=[[tuple(range(8))+('secret','user')],[(1,1,0)],[('LatestMetrics',2)]]
            idx=iter([1,2,None])
            def advance():
                i=next(idx)
                if i is None:return False
                c.description=[(x,) for x in cols[i]];return True
            c.nextset.side_effect=advance
            result=m.retention_history(self.conn,expected_server='test',authorized=True)
            self.assertEqual(result[0].columns,m._HISTORY_SAFE); self.assertNotIn('secret',repr(result))
