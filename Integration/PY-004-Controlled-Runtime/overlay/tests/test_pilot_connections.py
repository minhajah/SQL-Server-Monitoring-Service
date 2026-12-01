import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock
from monitoring_service.config.models import Settings, RepositorySettings
from monitoring_service.scheduler.engine import Candidate, ELIGIBLE
from monitoring_service.integration.connections import ApprovedTarget, PilotFactories, PilotConnectionError

class PilotFactoryTests(unittest.TestCase):
    def setUp(self):
        self.s = Settings(RepositorySettings('repo','DBA_Monitoring','ODBC Driver 17 for SQL Server','WINDOWS',None,15,30),2,True,False,True,False,Path('logs'),Path('reports'))
        self.t = ApprovedTarget(1,'uat01','uat01,1433')
        self.d = Mock(); self.d.drivers.return_value = [self.s.repository.driver]
        self.c = Candidate(1,1,sorted(ELIGIBLE)[0],'uat01','uat01,1433',15,20,100)
    def factory(self, **kw):
        return PilotFactories(kw.pop('settings',self.s),'repo',self.t,driver=self.d,authorized=kw.pop('authorized',True),**kw)
    def test_no_connection_at_construction(self):
        self.factory(); self.d.connect.assert_not_called()
    def test_unauthorized(self):
        with self.assertRaises(PilotConnectionError): self.factory(authorized=False)
        self.d.connect.assert_not_called()
    def test_flags(self):
        for flags in [dict(monitoring_enabled=False),dict(production_collection_enabled=True),dict(pilot_mode_enabled=False),dict(email_enabled=True),dict(maximum_concurrent_connections=1)]:
            with self.subTest(flags=flags), self.assertRaises(PilotConnectionError): self.factory(settings=replace(self.s,**flags))
        self.d.connect.assert_not_called()
    def test_repository(self):
        f=self.factory(); f.repository(); args,kwargs=self.d.connect.call_args
        self.assertIn('DATABASE=DBA_Monitoring',args[0]); self.assertIn('Encrypt=yes;TrustServerCertificate=no',args[0]); self.assertTrue(kwargs['autocommit']); self.assertFalse(self.d.pooling); self.assertEqual(self.d.connect.return_value.timeout,30)
    def test_remote(self):
        self.factory().remote(self.c); args,kwargs=self.d.connect.call_args
        self.assertIn('SERVER=uat01,1433;DATABASE=master',args[0]); self.assertEqual(kwargs['timeout'],15); self.assertEqual(self.d.connect.return_value.timeout,20)
    def test_reject_changed_target(self):
        f=self.factory()
        for c in [replace(self.c,instance_id=2),replace(self.c,server='prod'),replace(self.c,endpoint='prod'),replace(self.c,code='COL-11'),replace(self.c,command_timeout=0)]:
            with self.assertRaises(PilotConnectionError): f.remote(c)
        self.d.connect.assert_not_called()
    def test_failed_connect_halts_factory(self):
        self.d.connect.side_effect=RuntimeError('private details'); f=self.factory()
        with self.assertRaisesRegex(PilotConnectionError,'inspect locally'): f.repository()
        with self.assertRaises(PilotConnectionError): f.repository()
        self.assertEqual(self.d.connect.call_count,1)
    def test_missing_driver(self):
        self.d.drivers.return_value=[]
        with self.assertRaises(PilotConnectionError): self.factory().repository()
        self.d.connect.assert_not_called()
