"""Explicit SQL transactions on one dedicated autocommit repository connection.
No remote connection creation, scheduling, retries or checkpoint advancement.
Caller owns the connection and must discard it on any error.
"""
from dataclasses import dataclass
from uuid import UUID
from ..collectors.runner import PINNED, DEFERRED
from ..validation.metrics import validate_metrics
from ..validation.catalog import CATALOG

class RepositoryError(RuntimeError):
    pass

class OutcomeUnknown(RepositoryError):
    """Do not retry or mark failed automatically; reconcile original token."""

@dataclass(frozen=True)
class Reservation:
    run_id: int
    token: UUID
    instance_id: int
    collector_id: int
    code: str
    server: str
    max_rows: int

SETUP = """SET NOCOUNT ON; SET XACT_ABORT ON; SET IMPLICIT_TRANSACTIONS OFF;
SET ANSI_NULLS ON; SET ANSI_PADDING ON; SET ANSI_WARNINGS ON;
SET ARITHABORT ON; SET CONCAT_NULL_YIELDS_NULL ON; SET QUOTED_IDENTIFIER ON;
SET NUMERIC_ROUNDABORT OFF;"""
STAGE = """CREATE TABLE #MonitoringInput (
CaptureDateUTC datetime2(3) NOT NULL, ServerName nvarchar(128) NOT NULL,
ModuleID varchar(10) NOT NULL, MetricID varchar(30) NOT NULL,
Category varchar(50) NOT NULL, ResourceType varchar(30) NOT NULL,
ResourceName nvarchar(256) COLLATE Latin1_General_100_BIN2 NOT NULL,
MetricName varchar(100) NOT NULL, MetricValue decimal(28,4) NULL,
MetricUnit varchar(30) NOT NULL, CollectionStatus varchar(20) NOT NULL,
ErrorMessage nvarchar(2048) NULL);"""
INGEST = """DECLARE @samples dbo.MetricSampleInput, @stored bigint;
INSERT @samples SELECT CaptureDateUTC,ServerName,ModuleID,MetricID,Category,
ResourceType,ResourceName,MetricName,MetricValue,MetricUnit,CollectionStatus,ErrorMessage
FROM #MonitoringInput;
EXEC dbo.usp_IngestMetricSamples @CollectionRunID=?, @RunToken=?, @Samples=@samples,
@CounterEpoch=?, @RowsStored=@stored OUTPUT;"""
COMPLETE = "EXEC dbo.usp_CollectionRunComplete @CollectionRunID=?, @RunToken=?, @RunStatus=?, @RowsReturned=?, @RowsStored=?, @ErrorMessage=?;"

def _one(cursor):
    while cursor.description is None:
        if not cursor.nextset():
            raise RepositoryError('Expected repository result missing.')
    names = [c[0] for c in cursor.description]
    row = cursor.fetchone()
    if row is None or cursor.fetchone() is not None:
        raise RepositoryError('Unexpected repository result count.')
    result = dict(zip(names,row))
    while cursor.nextset():
        if cursor.description is not None:
            raise RepositoryError('Unexpected additional repository result.')
    return result

def _id(value):
    return type(value) is int and 0 < value <= 2147483647

class Repository:
    def __init__(self, connection, *, expected_server, authorized=False):
        if authorized is not True or connection.autocommit is not True or not isinstance(expected_server,str) or not expected_server.strip() or expected_server.upper().startswith('REPLACE_'):
            raise RepositoryError('Dedicated authorized repository connection required.')
        self.connection=connection
        self.expected_server=expected_server
        self._active=None
        self._broken=False

    def _cursor(self):
        if self._broken:
            raise RepositoryError('Discard unusable repository connection.')
        c=self.connection.cursor()
        try:
            c.execute("SELECT CONVERT(nvarchar(128), SERVERPROPERTY('ServerName')) AS ServerName, DB_NAME() AS DatabaseName, TRY_CONVERT(int, SERVERPROPERTY('ProductMajorVersion')) AS MajorVersion, @@TRANCOUNT AS TranCount, TRY_CONVERT(int, SERVERPROPERTY('EngineEdition')) AS EngineEdition;")
            r=_one(c)
            if not isinstance(r.get('ServerName'),str) or r['ServerName'].casefold()!=self.expected_server.casefold() or r.get('DatabaseName')!='DBA_Monitoring' or r.get('MajorVersion',0)<15 or r.get('TranCount')!=0 or r.get('EngineEdition') not in (2,3,4):
                raise RepositoryError('Repository identity or transaction state mismatch.')
            c.execute(SETUP)
            return c
        except Exception:
            self._broken=True
            c.close()
            raise RepositoryError('Repository session validation failed.') from None

    def _close(self, cursor):
        try:
            cursor.close()
        except Exception:
            self._broken=True
            raise OutcomeUnknown("Cursor cleanup failed; discard session and reconcile original token.") from None

    def reserve(self, instance_id, collector_id, code, token):
        if self._active is not None or not _id(instance_id) or not _id(collector_id) or code not in PINNED or code in DEFERRED or not isinstance(token,UUID):
            raise RepositoryError('Invalid or deferred reservation request.')
        c=self._cursor()
        submitted=False
        try:
            c.execute('SELECT S.CollectorCode, S.MaximumOutputRows, I.ServerName FROM dbo.vw_CollectionSchedule S JOIN dbo.MonitoredInstances I ON I.InstanceID=S.InstanceID WHERE S.InstanceID=? AND S.CollectorID=?;',instance_id,collector_id)
            r=_one(c)
            if r.get('CollectorCode')!=code or not isinstance(r.get('ServerName'),str) or not r['ServerName'].strip() or r['ServerName'].upper().startswith('REPLACE_') or type(r.get('MaximumOutputRows')) is not int or not 1<=r['MaximumOutputRows']<=20000:
                raise RepositoryError('Assignment does not match approved collector and server.')
            submitted=True
            c.execute('DECLARE @id bigint; EXEC dbo.usp_CollectionRunStart @InstanceID=?, @CollectorID=?, @RunToken=?, @CollectionRunID=@id OUTPUT;',instance_id,collector_id,str(token))
            q=_one(c)
            if str(q.get('RunToken')).lower()!=str(token) or q.get('ReservationStatus')!='RESERVED' or q.get('ExecuteCollector')!=True or type(q.get('CollectionRunID')) is not int or q['CollectionRunID']<=0:
                raise OutcomeUnknown('Reservation not newly confirmed; reconcile original token.')
            self._active=Reservation(q['CollectionRunID'],token,instance_id,collector_id,code,r['ServerName'],r['MaximumOutputRows'])
            return self._active
        except Exception:
            self._broken=True
            if submitted:
                raise OutcomeUnknown('Reservation outcome not confirmed; reconcile original token.') from None
            raise RepositoryError('Reservation precheck failed.') from None
        finally:
            self._close(c)

    def persist(self, reservation, rows, *, counter_epoch=None):
        if reservation is not self._active or reservation is None:
            raise RepositoryError('Active reservation required.')
        valid=validate_metrics(reservation.code,rows,expected_server=reservation.server,max_rows=reservation.max_rows)
        policies=[CATALOG[(reservation.code,row[3])][-1] for row in valid if row[10]=='SUCCESS']
        if 'EVENT_ONLY' in policies:
            raise RepositoryError('Event ingestion deferred.')
        if 'DELTA' in policies and (not isinstance(counter_epoch,str) or not counter_epoch.strip() or '\x00' in counter_epoch or len(counter_epoch.encode('utf-16-le'))>256):
            raise RepositoryError('Verified counter epoch required.')
        # Conservative classification: no SUCCESS observations => failed run, no ingestion.
        if not any(row[10]=='SUCCESS' for row in valid):
            raise RepositoryError('No successful observations; finalize as failure separately.')
        status='PARTIAL' if any(row[10] not in ('SUCCESS','NOT APPLICABLE') for row in valid) else 'SUCCESS'
        c=self._cursor(); commit_sent=False; started=False
        try:
            c.execute('BEGIN TRANSACTION;'); started=True
            c.execute(STAGE)
            # Ordinary executemany, not fast_executemany. SQL stages typed rows then
            # constructs its native TVP; no dynamic text or direct repository writes.
            c.executemany('INSERT #MonitoringInput VALUES (?,?,?,?,?,?,?,?,?,?,?,?);',valid)
            c.execute(INGEST,reservation.run_id,str(reservation.token),counter_epoch)
            r=_one(c); stored=r.get('HistoricalRowsStored')
            if r.get('CollectionRunID')!=reservation.run_id or r.get('InstanceID')!=reservation.instance_id or r.get('CollectorID')!=reservation.collector_id or r.get('RowsReturned')!=len(valid) or type(stored) is not int or not 0<=stored<=len(valid) or r.get('TransactionStatus')!='PENDING CALLER COMMIT':
                raise RepositoryError('Ingestion result mismatch.')
            c.execute(COMPLETE,reservation.run_id,str(reservation.token),status,len(valid),stored,None)
            r=_one(c)
            if r.get('CollectionRunID')!=reservation.run_id or r.get('RunStatus')!=status or r.get('RowsReturned')!=len(valid) or r.get('RowsStored')!=stored:
                raise RepositoryError('Completion result mismatch.')
            c.execute('DROP TABLE #MonitoringInput;')
            commit_sent=True
            c.execute('COMMIT TRANSACTION;')
            self._active=None
            return status, len(valid), stored
        except Exception:
            self._broken=True
            if commit_sent:
                raise OutcomeUnknown('Commit outcome unknown; reconcile original token.') from None
            if started:
                try: c.execute('IF XACT_STATE() <> 0 ROLLBACK TRANSACTION;')
                except Exception: raise OutcomeUnknown('Rollback not confirmed; reconcile original token.') from None
            raise RepositoryError('Ingestion aborted; discard session and reconcile run before failure finalization.') from None
        finally:
            self._close(c)

    def fail(self, reservation, *, status='FAILED'):
        if reservation is None or reservation is not self._active or status not in ('FAILED','TIMEOUT','CANCELLED','SKIPPED'):
            raise RepositoryError('Active reservation and unsuccessful status required.')
        c=self._cursor()
        try:
            c.execute(COMPLETE,reservation.run_id,str(reservation.token),status,0,0,'Collection did not complete.')
            r=_one(c)
            if r.get('CollectionRunID')!=reservation.run_id or r.get('RunStatus')!=status:
                raise OutcomeUnknown('Failure finalization not confirmed.')
            self._active=None
        except Exception:
            self._broken=True
            raise OutcomeUnknown('Failure finalization not confirmed; reconcile original token.') from None
        finally:
            self._close(c)
