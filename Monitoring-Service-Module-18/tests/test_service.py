import unittest
from unittest.mock import Mock
from monitoring_service.service import ServiceHost
from monitoring_service.app_logging.events import LoggedSupervisor
from monitoring_service.health.status import HealthMonitor

class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.worker = Mock(spec=LoggedSupervisor)
        self.health = Mock(spec=HealthMonitor)
        self.worker.run.return_value = {'IDLE': 1}
    def host(self, **kw):
        return ServiceHost(self.worker, self.health, authorized=True, **kw)
    def test_authorization(self):
        with self.assertRaises(ValueError): ServiceHost(self.worker,self.health)
    def test_tick(self):
        h=self.host(); self.assertEqual(h.run(max_ticks=1), {'IDLE':1}); self.health.heartbeat.assert_called_once(); self.assertEqual(h.state,'STOPPED')
    def test_single_use(self):
        h=self.host(); h.run(max_ticks=1)
        with self.assertRaises(RuntimeError): h.run(max_ticks=1)
    def test_stop_before_run(self):
        h=self.host(); h.stop(); self.assertEqual(h.run(max_ticks=1),{}); self.worker.run.assert_not_called()
    def test_failure_preserved(self):
        h=self.host(); err=RuntimeError('failure'); self.worker.run.side_effect=err
        with self.assertRaises(RuntimeError) as ctx: h.run(max_ticks=1)
        self.assertIs(ctx.exception,err); self.assertEqual(h.state,'HALTED'); self.health.heartbeat.assert_not_called()
    def test_invalid_result(self):
        h=self.host(); self.worker.run.return_value={'UNKNOWN':1}
        with self.assertRaises(RuntimeError): h.run(max_ticks=1)
        self.assertEqual(h.state,'HALTED')
    def test_stop_during_tick(self):
        h=self.host()
        def tick(**kw):
            h.stop(); self.assertEqual(h.state,'STOP_PENDING'); return {'SUCCESS':1}
        self.worker.run.side_effect=tick
        self.assertEqual(h.run(),{'SUCCESS':1}); self.assertEqual(h.state,'STOPPED')
    def test_invalid_limit(self):
        h=self.host()
        with self.assertRaises(ValueError): h.run(max_ticks=True)
        self.assertEqual(h.state,'NEW')
    def test_invalid_interval(self):
        with self.assertRaises(ValueError): self.host(interval_seconds=0)
