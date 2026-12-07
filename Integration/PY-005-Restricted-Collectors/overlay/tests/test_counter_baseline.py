import tempfile
import unittest
from pathlib import Path
from test_counter_preview import row
from monitoring_service.incremental.baseline import BaselineStore
from monitoring_service.incremental.state import IncrementalError
from monitoring_service.incremental.continuity import REQUIRED

class BaselineTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'baseline.sqlite'
        self.store=BaselineStore(self.path,'lab-deployment'); self.store.initialize()
    def batch(self, seconds=0, value=10):
        return [row('COL-04',m,value,seconds=seconds) for m in REQUIRED['COL-04']]
    def observe(self, seconds=0, value=10, store=None, instance=1):
        return (store or self.store).observe(instance,'COL-04',self.batch(seconds,value),expected_server='LAB')
    def test_restart(self):
        self.assertEqual(self.observe().status,'BASELINE_INITIALIZED')
        result=self.observe(1,20,BaselineStore(self.path,'lab-deployment'))
        self.assertEqual(result.status,'CONTINUITY_UNPROVEN'); self.assertFalse(result.ingestion_allowed)
    def test_reset(self):
        self.observe(); self.assertEqual(self.observe(1,1).status,'DISCONTINUITY_SUSPECTED')
        self.assertEqual(self.observe(2,2).status,'CONTINUITY_UNPROVEN')
    def test_out_of_order_preserves_snapshot(self):
        self.observe(2)
        with self.assertRaises(IncrementalError): self.observe(1)
        self.assertEqual(self.observe(3).status,'CONTINUITY_UNPROVEN')
    def test_incomplete(self):
        with self.assertRaises(IncrementalError): self.store.observe(1,'COL-04',self.batch()[:1],expected_server='LAB')
        self.assertEqual(self.observe().status,'BASELINE_INITIALIZED')
    def test_deployment_mismatch(self):
        with self.assertRaises(IncrementalError): self.observe(store=BaselineStore(self.path,'other'))
    def test_missing_store(self):
        missing=self.path.with_name('absent')
        with self.assertRaises(IncrementalError): self.observe(store=BaselineStore(missing,'lab-deployment'))
        self.assertFalse(missing.exists())
    def test_no_overwrite(self):
        self.observe()
        with self.assertRaises(FileExistsError): self.store.initialize()
        self.assertEqual(self.observe(1).status,'CONTINUITY_UNPROVEN')
    def test_instance_isolation(self):
        self.observe(); self.assertEqual(self.observe(instance=2).status,'BASELINE_INITIALIZED')
