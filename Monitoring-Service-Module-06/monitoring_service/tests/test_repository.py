import unittest
from datetime import datetime, timezone
from uuid import uuid4
from monitoring_service.repository.store import Repository, RepositoryError, OutcomeUnknown

class Cursor:
    def __init__(self, conn): self.conn=conn; self.description=None; self.rows=[]
    def execute(self, sql, *args):
        self.conn.calls.append((sql,args)); self.description=None; self.rows=[]
        if self.conn.failure and self.conn.failure in sql: raise RuntimeError('simulated')
        if 'SERVERPROPERTY' in sql: self.result(ServerName='CENTRAL',DatabaseName='DBA_Monitoring',MajorVersion=15,TranCount=0,EngineEdition=3)
        elif 'vw_CollectionSchedule' in sql: self.result(CollectorCode='COL-01',MaximumOutputRows=100,ServerName='REMOTE')
        elif 'usp_CollectionRunStart' in sql: self.result(CollectionRunID=123,RunToken=args[2],ReservationStatus='RESERVED',ExecuteCollector=True)
        elif 'usp_IngestMetricSamples' in sql: self.result(CollectionRunID=123,InstanceID=1,CollectorID=2,RowsReturned=1,HistoricalRowsStored=self.conn.stored,TransactionStatus='PENDING CALLER COMMIT')
        elif 'usp_CollectionRunComplete' in sql: self.result(CollectionRunID=123,RunStatus=args[2],RowsReturned=args[3],RowsStored=args[4])
        return self
    def result(self, **kw): self.description=[(k,) for k in kw]; self.rows=[tuple(kw.values())]
    def fetchone(self): return self.rows.pop(0) if self.rows else None
    def nextset(self): return None
    def executemany(self,sql,rows): self.conn.calls.append((sql,rows))
    def close(self): pass
class Connection:
    autocommit=True
    def __init__(self): self.calls=[]; self.failure=None; self.stored=0
    def cursor(self): return Cursor(self)

class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.conn=Connection(); self.repo=Repository(self.conn,expected_server='CENTRAL',authorized=True)
        self.token=uuid4(); self.rows=[(datetime.now(timezone.utc).replace(microsecond=0),'REMOTE','26','INST-001','Availability','Instance','REMOTE','Instance Availability',1,'Boolean','SUCCESS',None)]
    def reserve(self): return self.repo.reserve(1,2,'COL-01',self.token)
    def commands(self): return [x[0] for x in self.conn.calls]
    def test_requires_authorization(self):
        with self.assertRaises(RepositoryError): Repository(self.conn,expected_server='CENTRAL')
        self.assertFalse(self.conn.calls)
    def test_deferred(self):
        with self.assertRaises(RepositoryError): self.repo.reserve(1,2,'COL-11',self.token)
        self.assertFalse(self.conn.calls)
    def test_success_zero_history(self):
        self.assertEqual(self.repo.persist(self.reserve(),self.rows),('SUCCESS',1,0))
        cmds=self.commands(); self.assertLess(cmds.index('BEGIN TRANSACTION;'),cmds.index('COMMIT TRANSACTION;'))
    def test_wrong_assignment(self):
        with self.assertRaises(RepositoryError): self.repo.reserve(1,2,'COL-02',self.token)
        self.assertFalse(any('usp_CollectionRunStart' in x for x in self.commands()))
    def test_ingest_rollback(self):
        r=self.reserve(); self.conn.stored=2
        with self.assertRaises(RepositoryError): self.repo.persist(r,self.rows)
        self.assertIn('IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;',self.commands())
        self.assertNotIn('COMMIT TRANSACTION;',self.commands())
    def test_commit_unknown(self):
        r=self.reserve(); self.conn.failure='COMMIT TRANSACTION;'
        with self.assertRaises(OutcomeUnknown): self.repo.persist(r,self.rows)
        self.assertNotIn('IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;',self.commands())
    def test_reservation_unknown(self):
        self.conn.failure='usp_CollectionRunStart'
        with self.assertRaises(OutcomeUnknown): self.reserve()
    def test_failure_finalization(self):
        self.repo.fail(self.reserve(),status='TIMEOUT')
        self.assertFalse(any('usp_IngestMetricSamples' in x for x in self.commands()))
    def test_invalid_batch_no_write(self):
        r=self.reserve()
        with self.assertRaises(ValueError): self.repo.persist(r,[])
        self.assertNotIn('BEGIN TRANSACTION;',self.commands())
    def test_completion_failure_rolls_back(self):
        r=self.reserve(); self.conn.failure='usp_CollectionRunComplete'
        with self.assertRaises(RepositoryError): self.repo.persist(r,self.rows)
        self.assertIn('IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;',self.commands())
