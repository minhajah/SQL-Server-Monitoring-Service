import unittest
from test_counter_preview import row
from monitoring_service.incremental.continuity import audit_continuity, REQUIRED
from monitoring_service.incremental.state import IncrementalError

class ContinuityTests(unittest.TestCase):
    def batch(self, code, seconds=0, overrides=None):
        values = {m: 10 + seconds for m in REQUIRED[code]}
        if code == 'COL-05': values['STG-017'] = 0
        if code == 'COL-13': values.update({'WAI-010': 100, 'WAI-006': 1})
        values.update(overrides or {})
        return [row(code,m,v,seconds=seconds) for m,v in values.items()]
    def audit(self, code, overrides=None):
        return audit_continuity(code,self.batch(code),self.batch(code,1,overrides),expected_server='LAB')
    def test_monotonic_never_authorizes(self):
        for code in REQUIRED:
            result=self.audit(code)
            self.assertEqual(result.status,'CONTINUITY_UNPROVEN')
            self.assertFalse(result.ingestion_allowed)
    def test_memory_decrease(self):
        self.assertIn('COUNTER_DECREASE',self.audit('COL-04',{'MEM-018':1}).reasons)
    def test_file_clock_reset(self):
        self.assertIn('FILE_SAMPLE_CLOCK_NOT_ADVANCING',self.audit('COL-05',{'STG-016':1}).reasons)
    def test_file_type_change(self):
        self.assertIn('FILE_TYPE_CHANGED',self.audit('COL-05',{'STG-017':1}).reasons)
    def test_wait_restart(self):
        self.assertIn('STARTUP_TICK_CHANGED',self.audit('COL-13',{'WAI-010':200}).reasons)
    def test_incomplete_group(self):
        with self.assertRaises(IncrementalError):
            audit_continuity('COL-04',self.batch('COL-04'),self.batch('COL-04',1)[:1],expected_server='LAB')
    def test_wait_count(self):
        with self.assertRaises(IncrementalError): self.audit('COL-13',{'WAI-006':2})
