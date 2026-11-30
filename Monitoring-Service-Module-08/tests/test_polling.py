import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace
from monitoring_service.scheduler.polling import ConnectionBudget, PilotPoller
from monitoring_service.scheduler.engine import SchedulerError, ReconciliationRequired
from uuid import uuid4

class BudgetTests(unittest.TestCase):
    def test_limit_and_release(self):
        b=ConnectionBudget(2)
        a=b.open(Mock(return_value=Mock())); c=b.open(Mock(return_value=Mock()))
        denied=Mock()
        with self.assertRaises(SchedulerError): b.open(denied)
        denied.assert_not_called()
        a.close(); a.close(); c.close()
        self.assertEqual(b.counts,(0,2))
    def test_factory_failure(self):
        b=ConnectionBudget(1)
        with self.assertRaises(ValueError): b.open(Mock(side_effect=ValueError()))
        self.assertEqual(b.counts,(0,1))
    def test_failed_close_poison(self):
        b=ConnectionBudget(2); x=b.open(lambda: Mock(close=Mock(side_effect=ValueError())))
        with self.assertRaises(ValueError): x.close()
        with self.assertRaises(SchedulerError): b.open(Mock())
        self.assertEqual(b.counts,(1,1))
    def test_invalid_limit(self):
        for n in (0,3,True,2.0):
            with self.assertRaises(ValueError): ConnectionBudget(n)
    def test_closed_lease(self):
        b=ConnectionBudget(1); x=b.open(Mock(return_value=Mock())); x.close()
        with self.assertRaises(SchedulerError): x.cursor()

class PollTests(unittest.TestCase):
    def make(self, **kwargs):
        s=dict(maximum_concurrent_connections=2,monitoring_enabled=True,pilot_mode_enabled=True,production_collection_enabled=False)
        s.update(kwargs)
        return PilotPoller(SimpleNamespace(**s),Mock(),Mock(),'.',expected_repository='TEST',authorized=True)
    def test_safety(self):
        for bad in (dict(maximum_concurrent_connections=1),dict(monitoring_enabled=False),dict(pilot_mode_enabled=False),dict(production_collection_enabled=True)):
            with self.assertRaises(SchedulerError): self.make(**bad)
    def test_bounded_poll(self):
        p=self.make(); p._scheduler.tick=Mock(side_effect=['IDLE','SUCCESS','FAILED'])
        with patch.object(p._stop,'wait') as wait:
            self.assertEqual(p.run(max_ticks=3),{'IDLE':1,'SUCCESS':1,'FAILED':1})
            self.assertEqual(wait.call_count,2)
    def test_stop(self):
        p=self.make(); p._scheduler.tick=Mock(side_effect=lambda: (p.stop(),'SUCCESS')[1])
        self.assertEqual(p.run(),{'SUCCESS':1})
        self.assertEqual(p.run(),{})
        self.assertEqual(p._scheduler.tick.call_count,1)
    def test_reconciliation_stops(self):
        p=self.make(); p._scheduler.tick=Mock(side_effect=ReconciliationRequired(uuid4()))
        with self.assertRaises(ReconciliationRequired): p.run(max_ticks=3)
        with self.assertRaises(SchedulerError): p.run(max_ticks=1)
        self.assertEqual(p._scheduler.tick.call_count,1)
    def test_overlap(self):
        p=self.make(); p._lock.acquire()
        try:
            with self.assertRaises(SchedulerError): p.run(max_ticks=1)
        finally: p._lock.release()
    def test_leak_halts(self):
        p=self.make(); p.budget.open(Mock(return_value=Mock()))
        p._scheduler.tick=Mock(return_value='FAILED')
        with self.assertRaises(SchedulerError): p.run(max_ticks=1)
    def test_no_startup_connections(self):
        p=self.make(); self.assertEqual(p.budget.counts,(0,0))
    def test_invalid_ticks(self):
        p=self.make()
        for n in (0,-1,True,1.0):
            with self.assertRaises(ValueError): p.run(max_ticks=n)
