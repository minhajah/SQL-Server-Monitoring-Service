import unittest
from datetime import datetime, timezone
from monitoring_service.reporting.html import Report
from monitoring_service.dashboard import render_dashboard
from monitoring_service.health.status import LocalHealth, RepositoryHealth
from monitoring_service.alerts.rules import AlertEvent

class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime.now(timezone.utc)
        self.overview=((1,'<script>alert(1)</script>','TEST',1,1,0,0,0,self.now,'CURRENT COVERAGE'),(2,'OTHER_SERVER','TEST',1,0,0,1,0,None,'STALE'))
        self.rows=((1,'COL-03','CPU-003','CPU','SERVER','one',self.now,81,'Percent','SUCCESS','CURRENT'),(2,'COL-03','CPU-003','CPU','SERVER','two',self.now,987654,'Percent','SUCCESS','STALE'))
        self.report=Report('CONSOLIDATED',self.now,self.overview,self.rows,False)
    def test_escape(self):
        page=render_dashboard(self.report)
        self.assertNotIn('<script>',page); self.assertIn('&lt;script&gt;',page)
    def test_stale(self):
        page=render_dashboard(self.report)
        self.assertNotIn('987654',page); self.assertIn('UNKNOWN',page)
    def test_instance_filter(self):
        self.assertNotIn('OTHER_SERVER',render_dashboard(self.report,instance_id=1))
    def test_collector_filter(self):
        self.assertNotIn('CPU-003',render_dashboard(self.report,collector='COL-02'))
    def test_invalid_filter(self):
        for kwargs in ({'instance_id':True},{'collector':'invalid'}):
            with self.assertRaises(ValueError): render_dashboard(self.report,**kwargs)
    def test_truncation(self):
        self.assertIn('TRUNCATED',render_dashboard(Report('CONSOLIDATED',self.now,(),(),True)))
    def test_empty(self):
        self.assertIn('Coverage not established',render_dashboard(Report('CONSOLIDATED',self.now,(),(),False)))
    def test_history_rejected(self):
        with self.assertRaises(ValueError): render_dashboard(Report('WEEKLY',self.now,(),(),False))
    def test_health(self):
        local=LocalHealth(20,5,'CURRENT',1,100,'LOW SPACE',1,2,2)
        repo=RepositoryHealth((('STALE',3),),3,(('FAILED',2),))
        page=render_dashboard(self.report,local=local,repository=repo)
        self.assertIn('LOW SPACE',page); self.assertIn('FAILED',page)
    def test_events(self):
        event=AlertEvent(('server','COL-03','CPU-003','SERVER','<resource>'),'WARNING','OPENED',self.now)
        page=render_dashboard(self.report,events=(event,))
        self.assertIn('&lt;resource&gt;',page); self.assertIn('OPENED',page)
    def test_invalid_event(self):
        with self.assertRaises(ValueError): render_dashboard(self.report,events=('bad',))
    def test_offline(self):
        page=render_dashboard(self.report)
        self.assertIn("default-src 'none'",page); self.assertNotIn('https://',page); self.assertIn('Planned Module 21',page)
