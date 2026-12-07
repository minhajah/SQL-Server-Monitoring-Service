import unittest
from dataclasses import replace
from datetime import datetime
from monitoring_service.incremental.event_pages import *

class EventPageTests(unittest.TestCase):
    def setUp(self):
        self.anchor=HistoryRow(10,'a'*64,1)
        self.row=HistoryRow(12,'b'*64,0)
        self.page=HistoryPage('SQL',self.anchor,12,12,(self.row,),True)
        self.log=LogObservation('SQL',datetime(2026,1,1),('a'*64,),('b'*64,),True)
    def test_history(self):
        r=assess_history_page(self.page,self.anchor,expected_server='sql')
        self.assertEqual(r.next_anchor,self.row); self.assertFalse(r.ingestion_allowed)
    def test_anchor(self):
        self.assertEqual(assess_history_page(replace(self.page,anchor=self.row),self.anchor,expected_server='SQL').status,'ANCHOR_OR_COLLECTION_UNVERIFIED')
    def test_tail(self):
        self.assertEqual(assess_history_page(replace(self.page,rows=()),self.anchor,expected_server='SQL').status,'TAIL_UNVERIFIED')
    def test_changed(self):
        self.assertEqual(assess_history_page(replace(self.page,highest_after=13),self.anchor,expected_server='SQL').status,'SOURCE_CHANGED')
    def test_order(self):
        with self.assertRaises(IncrementalError): assess_history_page(replace(self.page,rows=(self.row,self.row)),self.anchor,expected_server='SQL')
    def test_page_limit(self):
        rows=tuple(HistoryRow(i,'a'*64,1) for i in range(11,512))
        r=assess_history_page(replace(self.page,rows=rows,highest_before=600,highest_after=600),self.anchor,expected_server='SQL')
        self.assertTrue(r.more); self.assertEqual(r.next_anchor.position,510)
    def test_log_duplicate(self):
        r=assess_log_overlap(self.log,replace(self.log,rows=('b'*64,'b'*64)),expected_server='SQL')
        self.assertEqual(r.rows,('b'*64,)); self.assertFalse(r.coverage_verified)
    def test_rotation(self):
        self.assertEqual(assess_log_overlap(self.log,replace(self.log,archive_inventory=('c'*64,)),expected_server='SQL').status,'ROTATION_OR_RESTART_UNVERIFIED')
    def test_prefix(self):
        self.assertEqual(assess_log_overlap(self.log,replace(self.log,rows=()),expected_server='SQL').status,'LOG_PREFIX_CHANGED')
    def test_partial(self):
        self.assertEqual(assess_log_overlap(self.log,replace(self.log,complete=False),expected_server='SQL').status,'INCOMPLETE_LOG_WINDOW')
