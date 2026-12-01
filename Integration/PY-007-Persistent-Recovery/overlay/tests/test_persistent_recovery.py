import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from monitoring_service.integration.journal import RecoveryJournal, RecoveryBlocked
from monitoring_service.scheduler import engine as e
from unittest.mock import Mock, patch
from types import SimpleNamespace

class JournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'recovery.db'
        self.j=RecoveryJournal.initialize(self.path,authorized=True)
    def test_restart_block(self):
        tick=self.j.begin(); token=uuid4(); self.j.record_token(tick,token)
        other=RecoveryJournal(self.path)
        self.assertEqual(other.pending()[0][2],str(token))
        with self.assertRaises(RecoveryBlocked): other.begin()
    def test_pre_token_crash(self):
        self.j.begin()
        self.assertIsNone(RecoveryJournal(self.path).pending()[0][2])
        with self.assertRaises(RecoveryBlocked): self.j.begin()
    def test_clean(self):
        tick=self.j.begin(); self.j.record_token(tick,uuid4()); self.j.finish(tick,'SUCCESS')
        self.assertEqual(self.j.pending(),())
        self.j.finish(self.j.begin(),'IDLE')
    def test_persistent_streak(self):
        for status in ('FAILED','IDLE','PARTIAL','FAILED'):
            tick=self.j.begin()
            if status!='IDLE': self.j.record_token(tick,uuid4())
            self.j.finish(tick,status)
        with self.assertRaises(RecoveryBlocked): RecoveryJournal(self.path).begin()
    def test_success_resets(self):
        for status in ('FAILED','FAILED','SUCCESS','FAILED','FAILED'):
            tick=self.j.begin(); self.j.record_token(tick,uuid4()); self.j.finish(tick,status)
        self.j.begin()
    def test_missing(self):
        with self.assertRaises(RecoveryBlocked): RecoveryJournal(self.path.with_name('missing.db'))
    def test_no_overwrite(self):
        with self.assertRaises(FileExistsError): RecoveryJournal.initialize(self.path,authorized=True)
    def test_wrong_outcome(self):
        tick=self.j.begin()
        with self.assertRaises(RecoveryBlocked): self.j.finish(tick,'SUCCESS')
        self.assertEqual(len(self.j.pending()),1)
    def test_scheduler_pre_reserve(self):
        settings=SimpleNamespace(monitoring_enabled=True,pilot_mode_enabled=True,production_collection_enabled=False)
        scheduler=e.Scheduler(settings,Mock(),Mock(),'unused',expected_repository='TEST',authorized=True,journal=self.j)
        repo=Mock(); item=e.Candidate(1,2,'COL-01','TEST','TEST',15,30,100)
        def fail(*args):
            self.assertEqual(self.j.pending()[0][2],str(args[-1])); raise RuntimeError()
        repo.reserve.side_effect=fail
        with patch.object(e,'Repository',return_value=repo),patch.object(e,'discover',return_value=item):
            with self.assertRaises(e.ReconciliationRequired): scheduler.tick()
        self.assertEqual(len(self.j.pending()),1)
        self.assertTrue(scheduler.halted)
    def test_block_before_connection(self):
        self.j.begin()
        settings=SimpleNamespace(monitoring_enabled=True,pilot_mode_enabled=True,production_collection_enabled=False)
        cf=Mock(); scheduler=e.Scheduler(settings,cf,Mock(),'unused',expected_repository='TEST',authorized=True,journal=self.j)
        with self.assertRaises(RecoveryBlocked): scheduler.tick()
        cf.assert_not_called()
