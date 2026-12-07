import unittest
from datetime import timedelta
from uuid import UUID
from test_counter_preview import row, NOW
from monitoring_service.incremental.continuity import REQUIRED
from monitoring_service.incremental.generation import SourceEvidence, preview_changes
from monitoring_service.incremental.state import IncrementalError

class GenerationTests(unittest.TestCase):
    def batch(self, code, seconds):
        vals = {m: 10+seconds for m in REQUIRED[code]}
        if code == 'COL-05': vals['STG-017']=0
        if code == 'COL-13': vals.update({'WAI-010':100,'WAI-006':1})
        return [row(code,m,v,resource='5:1' if code=='COL-05' else 'LAB',seconds=seconds) for m,v in vals.items()]
    def source(self, seconds, code, **kw):
        args=dict(server='LAB',captured_utc=NOW+timedelta(seconds=seconds),startup_local=NOW-timedelta(days=1),startup_ticks=100,files=(('5:1',UUID(int=1),UUID(int=2),UUID(int=3)),) if code=='COL-05' else ())
        args.update(kw); return SourceEvidence(**args)
    def run_pair(self, code='COL-04', seconds=1, gap=60, **kw):
        return preview_changes(code,self.batch(code,0),self.batch(code,seconds),self.source(0,code),self.source(seconds,code,**kw),expected_server='LAB',max_gap_seconds=gap)
    def test_stable_observed_only(self):
        for code in REQUIRED:
            result=self.run_pair(code)
            self.assertEqual(result.status,'OBSERVED_CHANGE_ONLY')
            self.assertTrue(result.observed_changes); self.assertFalse(result.ingestion_allowed)
            self.assertTrue(all(x[-1]==1 for x in result.observed_changes))
    def test_restart(self):
        result=self.run_pair(startup_ticks=101)
        self.assertIn('SOURCE_STARTUP_CHANGED',result.reasons); self.assertFalse(result.observed_changes)
    def test_gap(self):
        self.assertIn('OBSERVATION_GAP',self.run_pair(seconds=10,gap=5).reasons)
    def test_file_recreated(self):
        self.assertIn('FILE_IDENTITY_CHANGED',self.run_pair('COL-05',files=(('5:1',UUID(int=1),UUID(int=4),UUID(int=3)),)).reasons)
    def test_file_missing(self):
        with self.assertRaises(IncrementalError): self.run_pair('COL-05',files=())
    def test_null_guid(self):
        with self.assertRaises(IncrementalError): self.run_pair('COL-05',files=(('5:1',None,UUID(int=2),UUID(int=3)),))
    def test_stale(self):
        with self.assertRaises(IncrementalError): self.run_pair(captured_utc=NOW-timedelta(minutes=1))
    def test_wrong_server(self):
        with self.assertRaises(IncrementalError): self.run_pair(server='OTHER')
    def test_wait_mismatch(self):
        with self.assertRaises(IncrementalError): self.run_pair('COL-13',startup_ticks=200)
    def test_invalid_gap(self):
        with self.assertRaises(IncrementalError): self.run_pair(gap=0)
