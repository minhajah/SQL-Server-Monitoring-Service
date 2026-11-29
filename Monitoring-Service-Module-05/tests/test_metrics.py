import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from monitoring_service.validation import validate_metrics, ValidationError
from monitoring_service.validation.catalog import CATALOG

NOW = datetime(2026, 11, 29, 12)

def row(code="COL-01", mid="INST-001", value=Decimal("1"), status="SUCCESS", resource="LAB"):
    name, cat, rt, unit, _, _ = CATALOG[code,mid]
    return (NOW,"LAB","26",mid,cat,rt,resource,name,value,unit,status,None)

def change(r, index, value):
    return r[:index]+(value,)+r[index+1:]

class MetricTests(unittest.TestCase):
    def validate(self, rows, code="COL-01", **kwargs):
        return validate_metrics(code,rows,expected_server="LAB",now_utc=NOW,**kwargs)
    def reject(self, r, code="COL-01"):
        with self.assertRaises(ValidationError): self.validate([r],code)
    def test_catalog(self):
        self.assertEqual(len(CATALOG),327)
        self.assertEqual(len({k[0] for k in CATALOG}),16)
    def test_valid(self):
        self.assertEqual(self.validate([row()])[0][8],Decimal("1.0000"))
    def test_wrong_server(self): self.reject(change(row(),1,"SECRET"))
    def test_wrong_module(self): self.reject(change(row(),2,"30"))
    def test_unknown_metric(self): self.reject(change(row(),3,"X"))
    def test_wrong_category(self): self.reject(change(row(),4,"X"))
    def test_wrong_resource_type(self): self.reject(change(row(),5,"X"))
    def test_wrong_unit(self): self.reject(change(row(),9,"MB"))
    def test_tempdb_exception(self):
        self.assertEqual(self.validate([change(row("COL-14","TMP-012"),9,"Percent")],"COL-14")[0][9],"Percent")
    def test_duplicate(self):
        with self.assertRaises(ValidationError): self.validate([row(),row(resource="LAB ")])
    def test_null_success(self): self.reject(row(value=None))
    def test_null_failed(self): self.assertIsNone(self.validate([row(value=None,status="FAILED")])[0][8])
    def test_status(self): self.reject(row(status="OK"))
    def test_invalid_decimal(self):
        for value in (True,1.1,Decimal("NaN"),Decimal("1e24"),Decimal("0.00001")):
            with self.subTest(value=value): self.reject(row(value=value))
    def test_negative_counter(self): self.reject(row("COL-13","WAI-002",Decimal("-1")),"COL-13")
    def test_negative_non_counter(self): self.assertEqual(self.validate([row(value=Decimal("-1"))])[0][8],-1)
    def test_future(self): self.reject(change(row(),0,NOW+timedelta(minutes=6)))
    def test_utc_aware(self): self.assertEqual(self.validate([change(row(),0,NOW.replace(tzinfo=timezone.utc))])[0][0],NOW)
    def test_timestamp_precision(self): self.reject(change(row(),0,NOW.replace(microsecond=1)))
    def test_utf16_length(self): self.reject(change(row(),6,"😀"*129))
    def test_empty(self):
        with self.assertRaises(ValidationError): self.validate([])
    def test_limit(self):
        with self.assertRaises(ValidationError): self.validate([row(),row(resource="OTHER")],max_rows=1)
    def test_deferred(self): self.reject(row("COL-11","DLK-001"),"COL-11")
    def test_shape(self): self.reject(row()[:-1])
    def test_safe_error(self):
        with self.assertRaises(ValidationError) as cm: self.validate([change(row(),1,"PRIVATE_HOST")])
        self.assertNotIn("PRIVATE_HOST",str(cm.exception))
    def test_all_active_catalog_entries(self):
        for code, mid in CATALOG:
            if code in ("COL-11","COL-12","COL-16"): continue
            with self.subTest(code=code,mid=mid): self.validate([row(code,mid)],code)
