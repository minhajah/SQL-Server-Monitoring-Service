import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from monitoring_service.scheduler import engine as e

class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.settings=SimpleNamespace(monitoring_enabled=True,pilot_mode_enabled=True,production_collection_enabled=False)
        self.central=Mock(); self.remote=Mock(); self.cf=Mock(return_value=self.central); self.rf=Mock(return_value=self.remote)
        self.s=e.Scheduler(self.settings,self.cf,self.rf,'sql/collectors',expected_repository='TEST-REPO',authorized=True)
        self.item=e.Candidate(1,2,'COL-01','TEST-SQL','TEST-SQL',15,30,100)
        self.repo=Mock(); self.repo.reserve.return_value=SimpleNamespace(server='TEST-SQL',max_rows=100)
        self.repo.persist.return_value=('SUCCESS',1,1)
        self.row=(None,)*10+('SUCCESS',None)
        for name,value in [('Repository',self.repo),('discover',self.item),('recheck',None),('run_collector',(self.row,)),('validate_metrics',(self.row,))]:
            p=patch.object(e,name,return_value=value); self.addCleanup(p.stop); setattr(self,name,p.start())
    def test_success(self):
        self.assertEqual(self.s.tick(),'SUCCESS'); self.repo.reserve.assert_called_once(); self.repo.persist.assert_called_once(); self.remote.close.assert_called_once(); self.central.close.assert_called_once()
    def test_disabled(self):
        self.settings.monitoring_enabled=False
        with self.assertRaises(e.SchedulerError): self.s.tick()
        self.cf.assert_not_called()
    def test_production_blocked(self):
        self.settings.production_collection_enabled=True
        with self.assertRaises(e.SchedulerError): self.s.tick()
        self.cf.assert_not_called()
    def test_pilot_required(self):
        self.settings.pilot_mode_enabled=False
        with self.assertRaises(e.SchedulerError): self.s.tick()
    def test_no_authorization(self):
        self.s.authorized=False
        with self.assertRaises(e.SchedulerError): self.s.tick()
    def test_idle(self):
        self.discover.return_value=None
        self.assertEqual(self.s.tick(),'IDLE'); self.rf.assert_not_called()
    def test_reservation_unknown(self):
        self.repo.reserve.side_effect=RuntimeError()
        with self.assertRaises(e.ReconciliationRequired) as cm: self.s.tick()
        self.assertIsNotNone(cm.exception.token); self.rf.assert_not_called(); self.assertTrue(self.s.halted)
        with self.assertRaises(e.SchedulerError): self.s.tick()
    def test_remote_failure(self):
        self.run_collector.side_effect=RuntimeError()
        self.assertEqual(self.s.tick(),'FAILED'); self.repo.fail.assert_called_once(); self.repo.persist.assert_not_called()
    def test_commit_unknown(self):
        self.repo.persist.side_effect=RuntimeError()
        with self.assertRaises(e.ReconciliationRequired): self.s.tick()
        self.repo.fail.assert_not_called(); self.assertTrue(self.s.halted)
    def test_changed_assignment(self):
        self.recheck.side_effect=e.SchedulerError()
        self.assertEqual(self.s.tick(),'FAILED'); self.rf.assert_not_called()
    def test_overlap(self):
        self.s._lock.acquire()
        try:
            with self.assertRaises(e.SchedulerError): self.s.tick()
        finally: self.s._lock.release()
    def test_hold(self):
        self.assertEqual(e.COUNTER_HOLD,{'COL-04','COL-05','COL-13'})
        self.assertEqual(len(e.ELIGIBLE),10); self.assertFalse(e.ELIGIBLE & e.DEFERRED)
    def test_endpoint(self):
        self.assertTrue(e._endpoint('host\\instance,1433')); self.assertFalse(e._endpoint('host;Encrypt=no')); self.assertFalse(e._endpoint('host,99999'))

if __name__=='__main__': unittest.main()
