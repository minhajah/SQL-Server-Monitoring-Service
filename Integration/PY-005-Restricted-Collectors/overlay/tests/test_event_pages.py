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


class ResultSetAdapterTests(unittest.TestCase):
    def setUp(self):
        self.anchor = HistoryRow(10, 'a'*64, 1)
        self.agent = ((('ServerName','HighestBefore'), (('SQL',12),)),
                      (('Position','Fingerprint','RunStatus'), ((10,'a'*64,1),(12,'b'*64,0))),
                      (('HighestAfter',), ((12,),)))
        self.xe = ((('ServerName','FileName','StartupLocal'), (('SQL','x.xel','2026-01-01T00:00:00'),)),
                   (('FileName','FileOffset','EventName','EventDigest'), (('x.xel',0,'xml_deadlock_report','a'*64),)),
                   (('SourceUnchanged',), ((1,),)))
    def agent_result(self, sets):
        return assess_agent_result_sets(sets,self.anchor,expected_server='SQL')
    def xe_result(self, sets):
        return deadlock_result_sets(sets,expected_server='SQL')
    def test_agent_valid(self):
        r=self.agent_result(self.agent)
        self.assertEqual(r.next_anchor.position,12)
        self.assertFalse(r.ingestion_allowed)
    def test_missing_trailer(self):
        with self.assertRaises(IncrementalError): self.agent_result(self.agent[:2])
    def test_bad_schema(self):
        with self.assertRaises(IncrementalError): self.agent_result(self.agent[:2]+((('Wrong',),((12,),)),))
    def test_agent_changed_highwater(self):
        self.assertEqual(self.agent_result(self.agent[:2]+((('HighestAfter',),((13,),)),)).status,'SOURCE_CHANGED')
    def test_agent_empty_data(self):
        with self.assertRaises(IncrementalError): self.agent_result((self.agent[0],(self.agent[1][0],()),self.agent[2]))
    def test_agent_overflow(self):
        with self.assertRaises(IncrementalError): self.agent_result((self.agent[0],(self.agent[1][0],self.agent[1][1]*252),self.agent[2]))
    def test_xe_valid(self):
        self.assertEqual(self.xe_result(self.xe).rows[0].name,'xml_deadlock_report')
    def test_xe_mixed_file(self):
        with self.assertRaises(IncrementalError): self.xe_result((self.xe[0],(self.xe[1][0],(('other.xel',0,'xml_deadlock_report','a'*64),)),self.xe[2]))
    def test_xe_unstable(self):
        with self.assertRaises(IncrementalError): self.xe_result(self.xe[:2]+((('SourceUnchanged',),((0,),)),))
    def test_xe_overflow(self):
        with self.assertRaises(IncrementalError): self.xe_result((self.xe[0],(self.xe[1][0],self.xe[1][1]*10001),self.xe[2]))
    def test_xe_wrong_server(self):
        with self.assertRaises(IncrementalError): deadlock_result_sets(self.xe,expected_server='OTHER')


class FakeEventCursor:
    def __init__(self, sets, fail_fetch=False, fail_next=False):
        self.sets = sets
        self.index = 0
        self.offset = 0
        self.fail_fetch = fail_fetch
        self.fail_next = fail_next

    @property
    def description(self):
        return tuple((name,) for name in self.sets[self.index][0])

    def fetchmany(self, count):
        if self.fail_fetch and self.index == 1:
            raise RuntimeError('private SQL details')
        rows = self.sets[self.index][1][self.offset:self.offset + count]
        self.offset += len(rows)
        return rows

    def nextset(self):
        if self.fail_next and self.index == 2:
            raise RuntimeError('private SQL details')
        self.index += 1
        self.offset = 0
        return True if self.index < len(self.sets) else None


class CursorAdapterTests(unittest.TestCase):
    def setUp(self):
        self.anchor = HistoryRow(10, 'a'*64, 1)
        self.agent = ((('ServerName','HighestBefore'), (('SQL',12),)),
                      (('Position','Fingerprint','RunStatus'), ((10,'a'*64,1),(12,'b'*64,0))),
                      (('HighestAfter',), ((12,),)))
        self.xe = ((('ServerName','FileName','StartupLocal'), (('SQL','x.xel','2026-01-01T00:00:00'),)),
                   (('FileName','FileOffset','EventName','EventDigest'), (('x.xel',0,'xml_deadlock_report','a'*64),)),
                   (('SourceUnchanged',), ((1,),)))

    def read(self, cursor):
        return assess_agent_cursor(cursor, self.anchor, expected_server='SQL')

    def test_agent(self):
        result = self.read(FakeEventCursor(self.agent))
        self.assertEqual(result.next_anchor.position, 12)
        self.assertFalse(result.ingestion_allowed)

    def test_xe(self):
        self.assertEqual(assess_deadlock_cursor(FakeEventCursor(self.xe), expected_server='SQL').rows[0].name, 'xml_deadlock_report')

    def test_missing_set(self):
        with self.assertRaises(IncrementalError): self.read(FakeEventCursor(self.agent[:2]))

    def test_extra_set(self):
        with self.assertRaises(IncrementalError): self.read(FakeEventCursor(self.agent + self.agent[:1]))

    def test_fetch_failure(self):
        with self.assertRaisesRegex(IncrementalError, '^Diagnostic cursor consumption failed\\.$'):
            self.read(FakeEventCursor(self.agent, fail_fetch=True))

    def test_final_nextset_failure(self):
        with self.assertRaises(IncrementalError): self.read(FakeEventCursor(self.agent, fail_next=True))

    def test_overflow(self):
        sets = (self.agent[0], (self.agent[1][0], self.agent[1][1]*252), self.agent[2])
        with self.assertRaises(IncrementalError): self.read(FakeEventCursor(sets))

    def test_wrong_schema(self):
        with self.assertRaises(IncrementalError): self.read(FakeEventCursor(self.xe))

    def test_multiple_fetches(self):
        rows = tuple((i,'a'*64,1) for i in range(10,511))
        sets = ((self.agent[0][0],(('SQL',510),)), (self.agent[1][0],rows), (self.agent[2][0],((510,),)))
        result = self.read(FakeEventCursor(sets))
        self.assertEqual(len(result.rows),500)
        self.assertFalse(result.more)


class SourceExecutionTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import Mock, patch
        from monitoring_service.incremental import event_pages
        from monitoring_service.integration.connections import ApprovedTarget
        import hashlib
        self.target = ApprovedTarget(1, 'SQL', 'sql.example')
        self.anchor = HistoryRow(10, 'a'*64, 1)
        self.source = b'DECLARE @Anchor int = NULL;'
        self.xe_source = b'-- XE fixture'
        self.patch = patch.dict(event_pages._SOURCE_HASHES, {
            'COL-16': hashlib.sha256(self.source).hexdigest(),
            'COL-11': hashlib.sha256(self.xe_source).hexdigest()})
        self.patch.start(); self.addCleanup(self.patch.stop)
        self.driver = Mock(); self.driver.drivers.return_value = ['ODBC Driver 18 for SQL Server']
        self.conn = self.driver.connect.return_value
        self.cursor = self.conn.cursor.return_value
        self.cursor.fetchone.side_effect = [('SQL','master',16,3),None]
        self.cursor.nextset.return_value = None
        self.reader = patch.object(event_pages,'assess_agent_cursor',return_value=PageResult('DIAGNOSTIC_PAGE'))
        self.read = self.reader.start(); self.addCleanup(self.reader.stop)

    def run_source(self, **kw):
        args = dict(authorized_uat=True,previous=self.anchor,_driver=self.driver)
        args.update(kw)
        return execute_event_diagnostic('COL-16',self.source,self.target,**args)

    def test_bound_anchor_and_cleanup(self):
        result = self.run_source()
        self.assertFalse(result.ingestion_allowed)
        self.cursor.execute.assert_called_with('DECLARE @Anchor int = ?;',10)
        self.assertEqual(self.conn.timeout,30)
        self.assertIn('TrustServerCertificate=no',self.driver.connect.call_args.args[0])
        self.assertFalse(self.driver.pooling)
        self.cursor.close.assert_called_once(); self.conn.close.assert_called_once()

    def test_authorization_required(self):
        with self.assertRaises(IncrementalError): self.run_source(authorized_uat=False)
        self.driver.connect.assert_not_called()

    def test_hash_mismatch(self):
        self.source += b' changed'
        with self.assertRaises(IncrementalError): self.run_source()
        self.driver.connect.assert_not_called()

    def test_missing_anchor(self):
        with self.assertRaises(IncrementalError): self.run_source(previous=None)
        self.driver.connect.assert_not_called()

    def test_timeout_limit(self):
        with self.assertRaises(IncrementalError): self.run_source(command_timeout=61)
        self.driver.connect.assert_not_called()

    def test_identity_mismatch(self):
        self.cursor.fetchone.side_effect = [('OTHER','master',16,3),None]
        with self.assertRaises(IncrementalError): self.run_source()
        self.cursor.execute.assert_called_once(); self.read.assert_not_called()
        self.conn.close.assert_called_once()

    def test_driver_failure_sanitized(self):
        self.cursor.execute.side_effect = RuntimeError('private connection details')
        with self.assertRaisesRegex(IncrementalError,'^Diagnostic execution failed; inspect locally\\.$'): self.run_source()
        self.conn.close.assert_called_once()

    def test_cleanup_failure_rejects_result(self):
        self.cursor.close.side_effect = RuntimeError('private details')
        with self.assertRaisesRegex(IncrementalError,'cleanup failed'): self.run_source()
        self.conn.close.assert_called_once()

    def test_xe_no_parameter(self):
        from unittest.mock import patch
        with patch('monitoring_service.incremental.event_pages.assess_deadlock_cursor',return_value='observation') as read:
            self.assertEqual(execute_event_diagnostic('COL-11',self.xe_source,self.target,authorized_uat=True,_driver=self.driver),'observation')
            self.cursor.execute.assert_called_with('-- XE fixture')
            read.assert_called_once()


class AgentEvidenceStoreTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/'agent.db'
        self.store = AgentEvidenceStore(self.path,'deployment-A')
        self.store.initialize(authorized=True)
        self.a = HistoryRow(10,'a'*64,1)
        self.b = HistoryRow(12,'b'*64,0)
        self.store.enroll(1,self.a,expected_server='SQL',authorized=True)
        self.page = HistoryPage('SQL',self.a,12,12,(self.b,),True)
    def test_reopen_and_replay(self):
        self.store.observe(1,self.page,expected_server='SQL')
        reopened = AgentEvidenceStore(self.path,'deployment-A')
        self.assertEqual(reopened.anchor(1,expected_server='sql'),self.b)
        self.assertEqual(reopened.observe(1,self.page,expected_server='SQL').status,'ANCHOR_OR_COLLECTION_UNVERIFIED')
    def test_incomplete(self):
        self.store.observe(1,replace(self.page,complete=False),expected_server='SQL')
        self.assertEqual(self.store.anchor(1,expected_server='SQL'),self.a)
    def test_wrong_deployment(self):
        with self.assertRaises(IncrementalError): AgentEvidenceStore(self.path,'other').anchor(1,expected_server='SQL')
    def test_wrong_server(self):
        with self.assertRaises(IncrementalError): self.store.observe(1,self.page,expected_server='OTHER')
    def test_reset_denied(self):
        with self.assertRaises(IncrementalError): self.store.enroll(1,self.b,expected_server='SQL',authorized=True)
    def test_transaction_rollback(self):
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TRIGGER reject_update BEFORE UPDATE ON source BEGIN SELECT RAISE(ABORT,'test'); END")
        with self.assertRaises(IncrementalError): self.store.observe(1,self.page,expected_server='SQL')
        self.assertEqual(self.store.anchor(1,expected_server='SQL'),self.a)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM evidence').fetchone()[0],0)
    def test_no_central_permission(self):
        result = self.store.observe(1,self.page,expected_server='SQL')
        self.assertFalse(result.ingestion_allowed)
        self.assertFalse(result.coverage_verified)
    def test_missing_store_not_created(self):
        path = self.path.with_name('missing.db')
        with self.assertRaises(IncrementalError): AgentEvidenceStore(path,'deployment-A').anchor(1,expected_server='SQL')
        self.assertFalse(path.exists())

    def test_result_sets(self):
        sets = ((('ServerName','HighestBefore'), (('SQL',12),)),
                (('Position','Fingerprint','RunStatus'), ((10,'a'*64,1),(12,'b'*64,0))),
                (('HighestAfter',), ((12,),)))
        with self.assertRaises(IncrementalError): self.store.observe_result_sets(1,sets[:2],expected_server='SQL')
        self.assertEqual(self.store.anchor(1,expected_server='SQL'),self.a)
        self.store.observe_result_sets(1,sets,expected_server='SQL')
        self.assertEqual(self.store.anchor(1,expected_server='SQL'),self.b)
