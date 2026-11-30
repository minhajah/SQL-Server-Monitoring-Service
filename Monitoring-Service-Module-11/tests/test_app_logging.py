import unittest
from unittest.mock import Mock
from tempfile import TemporaryDirectory
from pathlib import Path
from uuid import uuid4
import json
from monitoring_service.app_logging import EventLog, LogError, LoggedSupervisor
from monitoring_service.scheduler.recovery import SupervisedPoller, CircuitOpen
from monitoring_service.scheduler.engine import ReconciliationRequired

class LoggingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.log=EventLog(self.root)
        self.supervisor=Mock(spec=SupervisedPoller)
    def records(self):
        return [json.loads(s) for p in self.root.glob('*.jsonl') for s in p.read_text().splitlines()]
    def test_no_io_on_init(self):
        self.assertEqual(list(self.root.iterdir()),[])
    def test_event(self):
        self.log.write('SUCCESS'); self.assertEqual(self.records()[0]['event'],'SUCCESS')
    def test_reject_raw(self):
        with self.assertRaises(ValueError): self.log.write('PWD=secret')
    def test_token(self):
        token=uuid4(); self.log.write('RECONCILIATION_REQUIRED',token=token)
        self.assertEqual(self.records()[0]['run_token'],str(token))
    def test_reject_token(self):
        with self.assertRaises(ValueError): self.log.write('SUCCESS',token=uuid4())
    def test_retention(self):
        p=self.root/('monitoring-2000-01-01-'+'a'*32+'.jsonl'); p.touch()
        other=self.root/'other.jsonl'; other.touch()
        self.assertEqual(self.log.retention(),(p.name,)); self.assertTrue(p.exists())
        self.log.retention(apply=True,service_stopped=True); self.assertFalse(p.exists()); self.assertTrue(other.exists())
    def test_recovery_evidence_retained(self):
        p=self.root/('monitoring-2000-01-01-'+'b'*32+'.jsonl'); p.write_text('{"event":"RECONCILIATION_REQUIRED"}\n')
        self.assertEqual(self.log.retention(apply=True,service_stopped=True),()); self.assertTrue(p.exists())
    def test_retention_guard(self):
        with self.assertRaises(ValueError): self.log.retention(apply=True)
    def test_cap(self):
        log=EventLog(self.root,max_bytes=1024)
        with self.assertRaises(LogError):
            for _ in range(100): log.write('IDLE')
        self.assertLessEqual(next(self.root.glob('*.jsonl')).stat().st_size,1024)
    def test_wrapper(self):
        self.supervisor.run.return_value={'SUCCESS':1}
        self.assertEqual(LoggedSupervisor(self.supervisor,self.log).run(max_ticks=1),{'SUCCESS':1})
        self.assertEqual([r['event'] for r in self.records()],['START','SUCCESS','STOP'])
    def test_uncertain(self):
        token=uuid4(); self.supervisor.run.side_effect=ReconciliationRequired(token)
        with self.assertRaises(ReconciliationRequired): LoggedSupervisor(self.supervisor,self.log).run(max_ticks=1)
        self.assertEqual(self.records()[-1]['run_token'],str(token)); self.supervisor.stop.assert_called_once()
    def test_circuit(self):
        self.supervisor.run.side_effect=CircuitOpen('private message')
        with self.assertRaises(CircuitOpen): LoggedSupervisor(self.supervisor,self.log).run(max_ticks=1)
        self.assertEqual(self.records()[-1]['event'],'CIRCUIT_OPEN'); self.assertNotIn('private message',str(self.records()))
    def test_log_failure_prevents_tick(self):
        self.log.write=Mock(side_effect=LogError('failed'))
        with self.assertRaises(LogError): LoggedSupervisor(self.supervisor,self.log).run(max_ticks=1)
        self.supervisor.run.assert_not_called(); self.supervisor.stop.assert_called_once()
