import unittest
from unittest.mock import Mock, patch
from uuid import uuid4
from monitoring_service.scheduler.polling import PilotPoller
from monitoring_service.scheduler.engine import ReconciliationRequired, SchedulerError
from monitoring_service.scheduler.recovery import SupervisedPoller, CircuitOpen, inspect_run

class SupervisorTests(unittest.TestCase):
    def make(self, outcomes, limit=3):
        p=Mock(spec=PilotPoller); p.run.side_effect=outcomes
        s=SupervisedPoller(p,failure_limit=limit)
        s._stop.wait=Mock()
        return s,p
    def test_breaker(self):
        s,p=self.make([{'FAILED':1},{'IDLE':1},{'PARTIAL':1}],2)
        with self.assertRaises(CircuitOpen): s.run(max_ticks=4)
        self.assertTrue(s.halted); self.assertEqual(p.run.call_count,3)
        with self.assertRaises(CircuitOpen): s.run(max_ticks=1)
        self.assertEqual(p.run.call_count,3)
    def test_success_resets(self):
        s,p=self.make([{'FAILED':1},{'SUCCESS':1},{'PARTIAL':1}],2)
        self.assertEqual(s.run(max_ticks=3),{'FAILED':1,'SUCCESS':1,'PARTIAL':1})
        self.assertEqual(s.failure_streak,1)
    def test_unknown_preserved(self):
        token=uuid4(); s,p=self.make([ReconciliationRequired(token)])
        with self.assertRaises(ReconciliationRequired) as e: s.run(max_ticks=3)
        self.assertEqual(e.exception.token,token); p.stop.assert_called_once(); self.assertTrue(s.halted)
        self.assertEqual(p.run.call_count,1)
    def test_exception_no_retry(self):
        s,p=self.make([SchedulerError('failure')])
        with self.assertRaises(SchedulerError): s.run(max_ticks=3)
        self.assertEqual(p.run.call_count,1)
    def test_streak_across_calls(self):
        s,p=self.make([{'FAILED':1},{'FAILED':1}],2)
        s.run(max_ticks=1)
        with self.assertRaises(CircuitOpen): s.run(max_ticks=1)
    def test_stop(self):
        s,p=self.make([]); s.stop(); self.assertEqual(s.run(),{}); p.run.assert_not_called()
    def test_invalid(self):
        for v in (0,True,11,1.5):
            with self.assertRaises(ValueError): SupervisedPoller(Mock(spec=PilotPoller),failure_limit=v)
    def test_bad_result(self):
        s,p=self.make([{'SUCCESS':2}])
        with self.assertRaises(SchedulerError): s.run(max_ticks=1)
    def test_overlap(self):
        s,p=self.make([]); s._lock.acquire()
        try:
            with self.assertRaises(SchedulerError): s.run(max_ticks=1)
        finally: s._lock.release()

class InspectionTests(unittest.TestCase):
    def test_auth(self):
        c=Mock()
        with self.assertRaises(SchedulerError): inspect_run(c,uuid4(),expected_server='TEST')
        self.assertFalse(c.mock_calls)
    @patch('monitoring_service.scheduler.recovery.Repository')
    def test_status(self, repo):
        token=uuid4(); c=repo.return_value._cursor.return_value
        c.fetchone.side_effect=[(7,'RUNNING'),None]; c.nextset.return_value=False
        r=inspect_run(Mock(),token,expected_server='TEST',authorized=True)
        self.assertEqual((r.run_id,r.status),(7,'RUNNING')); self.assertEqual(c.execute.call_args.args[1],str(token)); c.close.assert_called_once()
    @patch('monitoring_service.scheduler.recovery.Repository')
    def test_missing(self,repo):
        c=repo.return_value._cursor.return_value; c.fetchone.return_value=None; c.nextset.return_value=False
        self.assertEqual(inspect_run(Mock(),uuid4(),expected_server='TEST',authorized=True).status,'NOT FOUND')
    @patch('monitoring_service.scheduler.recovery.Repository')
    def test_error_sanitized(self,repo):
        repo.side_effect=ValueError('secret')
        with self.assertRaises(SchedulerError) as e: inspect_run(Mock(),uuid4(),expected_server='TEST',authorized=True)
        self.assertNotIn('secret',str(e.exception))
