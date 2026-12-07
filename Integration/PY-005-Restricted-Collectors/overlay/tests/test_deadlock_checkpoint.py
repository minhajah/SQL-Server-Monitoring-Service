import tempfile
import unittest
from pathlib import Path
from monitoring_service.incremental.deadlocks import DeadlockStore, EventRow, FileObservation
from monitoring_service.incremental.state import IncrementalError

class DeadlockCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'xe.db'; self.store=DeadlockStore(self.path,'deployment'); self.store.initialize()
    def row(self,offset,digest='a',name='xml_deadlock_report'):
        return EventRow(offset,name,digest*64)
    def obs(self,*rows,file='system_health_1.xel',startup='2026-12-01',complete=True,server='SQL1'):
        return FileObservation(server,file,startup,rows,complete)
    def runobs(self,obs): return self.store.observe(1,obs,expected_server='SQL1')
    def test_initial_is_not_interval(self):
        r=self.runobs(self.obs(self.row(1))); self.assertIsNone(r.new_deadlocks); self.assertFalse(r.coverage_verified)
    def test_replay_and_restart(self):
        o=self.obs(self.row(1)); self.runobs(o); self.store=DeadlockStore(self.path,'deployment')
        self.assertEqual(self.runobs(o).new_deadlocks,0)
    def test_shared_offset_and_multiplicity(self):
        a=self.row(1); self.runobs(self.obs(a)); b=self.row(2)
        r=self.runobs(self.obs(a,b,b,self.row(2,'b','other'))); self.assertEqual(r.new_deadlocks,2); self.assertEqual(r.offset,2)
    def test_changed_buffer_blocks(self):
        a=self.row(1); self.runobs(self.obs(a)); self.assertEqual(self.runobs(self.obs(a,self.row(1,'b'))).status,'BUFFER_CHANGED_OR_MISSING')
        self.assertEqual(self.runobs(self.obs(a,self.row(2))).new_deadlocks,1)
    def test_missing_buffer_blocks(self):
        self.runobs(self.obs(self.row(1))); self.assertEqual(self.runobs(self.obs(self.row(2))).status,'BUFFER_CHANGED_OR_MISSING')
    def test_rollover_blocks(self):
        self.runobs(self.obs(self.row(1))); self.assertEqual(self.runobs(self.obs(self.row(2),file='system_health_2.xel')).status,'ROLLOVER_OR_RESTART_UNVERIFIED')
    def test_startup_blocks(self):
        self.runobs(self.obs(self.row(1))); self.assertEqual(self.runobs(self.obs(self.row(1),startup='new')).status,'ROLLOVER_OR_RESTART_UNVERIFIED')
    def test_invalid_batch(self):
        for o in (self.obs(complete=False),self.obs(server='SQL2'),self.obs(file='*.xel'),self.obs(self.row(-1)),self.obs(*([self.row(1)]*10001))):
            with self.assertRaises(IncrementalError): self.runobs(o)
    def test_non_append_blocks(self):
        self.runobs(self.obs(self.row(2))); self.assertEqual(self.runobs(self.obs(self.row(1),self.row(2))).status,'NON_APPEND_OBSERVATION')
    def test_deployment_binding(self):
        self.store=DeadlockStore(self.path,'other')
        with self.assertRaises(IncrementalError): self.runobs(self.obs())
    def test_order_independent(self):
        a,b=self.row(1),self.row(1,'b'); self.runobs(self.obs(a,b)); self.assertEqual(self.runobs(self.obs(b,a)).new_deadlocks,0)
