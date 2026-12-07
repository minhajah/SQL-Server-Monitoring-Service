import unittest
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from monitoring_service.incremental.preview import compare_counters
from monitoring_service.incremental.state import IncrementalError
from monitoring_service.validation.catalog import CATALOG
from monitoring_service.validation.metrics import ValidationError
from monitoring_service.scheduler.engine import ELIGIBLE

NOW=datetime.now(timezone.utc).replace(microsecond=0,tzinfo=None)-timedelta(minutes=2)
def row(code='COL-04', mid='MEM-018', value=10, resource='LAB', seconds=0,status='SUCCESS'):
    name,cat,rt,unit,_,_=CATALOG[code,mid]
    return (NOW+timedelta(seconds=seconds),'LAB','26',mid,cat,rt,resource,name,Decimal(value) if value is not None else None,unit,status,None)
class PreviewTests(unittest.TestCase):
    def compare(self,a,b,code='COL-04'):
        return compare_counters(code,a,b,expected_server='LAB')
    def test_monotonic_not_proof(self):
        self.assertEqual(self.compare([row()],[row(value=20,seconds=1)]).status,'CONTINUITY_UNPROVEN')
    def test_decrease(self):
        self.assertEqual(len(self.compare([row()],[row(value=1,seconds=1)]).decreased),1)
    def test_resource_changes(self):
        r=self.compare([row()],[row(resource='OTHER',seconds=1)])
        self.assertEqual((len(r.added),len(r.missing)),(1,1))
    def test_chronology(self):
        with self.assertRaises(IncrementalError): self.compare([row()],[row()])
    def test_failed(self):
        with self.assertRaises(IncrementalError): self.compare([row()],[row(value=None,status='FAILED',seconds=1)])
    def test_no_counters(self):
        with self.assertRaises(IncrementalError): self.compare([row(mid='MEM-001')],[row(mid='MEM-001',seconds=1)])
    def test_mixed_time(self):
        with self.assertRaises(IncrementalError): self.compare([row(),row(resource='OTHER',seconds=1)],[row(seconds=2)])
    def test_negative(self):
        with self.assertRaises(ValidationError): self.compare([row()],[row(value=-1,seconds=1)])
    def test_other_counter_collectors(self):
        for c,m in [('COL-05','STG-008'),('COL-13','WAI-001')]:
            self.assertEqual(self.compare([row(c,m)],[row(c,m,seconds=1)],c).status,'CONTINUITY_UNPROVEN')
    def test_holds_unchanged(self):
        self.assertFalse(ELIGIBLE & {'COL-04','COL-05','COL-11','COL-12','COL-13','COL-16'})
