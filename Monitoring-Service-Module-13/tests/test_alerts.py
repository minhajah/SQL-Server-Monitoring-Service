import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from monitoring_service.alerts.rules import AlertEngine, Rule, default_rules, health_findings
from monitoring_service.health.status import LocalHealth
from monitoring_service.validation.catalog import CATALOG

NOW=datetime(2026,11,30,tzinfo=timezone.utc)
class AlertTests(unittest.TestCase):
    def setUp(self): self.e=AlertEngine(default_rules(),cooldown_seconds=60)
    def sample(self,value,seconds=0,status='SUCCESS',code='COL-03',mid='CPU-003'):
        name,cat,rt,unit,*_=CATALOG[(code,mid)]
        return [(NOW+timedelta(seconds=seconds),'SQLTEST','26',mid,cat,rt,'resource',name,None if value is None else Decimal(value),unit,status,None)]
    def run_at(self,value,s=0,status='SUCCESS',capture=None,code='COL-03',mid='CPU-003'):
        return self.e.evaluate(code,self.sample(value,s if capture is None else capture,status,code,mid),expected_server='SQLTEST',now=NOW+timedelta(seconds=s),authorized=True)
    def test_open(self): self.assertEqual(self.run_at('80')[0].transition,'OPEN')
    def test_critical(self): self.assertEqual(self.run_at('95')[0].severity,'CRITICAL')
    def test_cooldown(self): self.run_at('85'); self.assertEqual(self.run_at('85',10),())
    def test_reminder(self): self.run_at('85'); self.assertEqual(self.run_at('85',60)[0].transition,'REMINDER')
    def test_escalation(self): self.run_at('85'); self.assertEqual(self.run_at('99',1)[0].transition,'CHANGED')
    def test_recovery(self): self.run_at('85'); self.assertEqual(self.run_at('50',1)[0].transition,'RECOVERED'); self.assertFalse(self.e.active())
    def test_unknown_no_recovery(self): self.run_at('85'); self.assertEqual(self.run_at(None,1,'UNKNOWN'),()); self.assertTrue(self.e.active())
    def test_stale(self): self.assertEqual(self.run_at('99',200,capture=0),())
    def test_replay(self): self.run_at('85'); self.assertEqual(self.run_at('50',60,capture=0),()); self.assertTrue(self.e.active())
    def test_low(self): self.assertEqual(self.run_at('4',code='COL-05',mid='STG-004')[0].severity,'CRITICAL')
    def test_invalid_rule(self):
        with self.assertRaises(ValueError): Rule('COL-03','CPU-003','HIGH',Decimal(99),Decimal(80))
    def test_authorization(self):
        with self.assertRaises(ValueError): self.e.evaluate('COL-03',self.sample('95'),expected_server='SQLTEST',now=NOW)
    def test_missing_health(self):
        local=LocalHealth(1,None,'NOT YET OBSERVED',0,None,'UNKNOWN',0,0,2)
        self.assertIn(('REPOSITORY','UNKNOWN'),health_findings(local,None))
    def test_invalid_percent(self): self.assertEqual(self.run_at('101'),())
