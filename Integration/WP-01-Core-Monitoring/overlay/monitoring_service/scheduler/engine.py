"""Sequential, explicitly authorized pilot tick. No automatic startup or retries."""
from dataclasses import dataclass
from contextlib import closing
from uuid import uuid4
from ..repository.store import Repository
from ..collectors.runner import PINNED, DEFERRED, run_collector
from ..validation.metrics import validate_metrics
from ..validation.catalog import CATALOG
import re

# Counter reset/generation detection is not yet implemented; fail closed.
COUNTER_HOLD = frozenset(code for (code, _), meta in CATALOG.items() if meta[-1] == 'DELTA')
ELIGIBLE = frozenset(PINNED) - DEFERRED - COUNTER_HOLD

class SchedulerError(RuntimeError):
    pass

class ReconciliationRequired(SchedulerError):
    def __init__(self, token):
        self.token = token
        super().__init__(f'Execution stopped; reconcile run token {token} before restarting.')

@dataclass(frozen=True)
class Candidate:
    instance_id: int
    collector_id: int
    code: str
    server: str
    endpoint: str
    login_timeout: int
    command_timeout: int
    max_rows: int

DUE_SQL = '''SELECT TOP (1) S.InstanceID, S.CollectorID, S.CollectorCode,
 I.ServerName, I.ConnectionTarget, I.ConnectionTimeoutSeconds,
 S.EffectiveTimeoutSeconds, S.MaximumOutputRows
 FROM dbo.vw_CollectionSchedule S
 JOIN dbo.MonitoredInstances I ON I.InstanceID=S.InstanceID
 WHERE S.IsDueCandidate=1 AND S.ScheduleStatus='DUE'
 AND S.IsPilotInstance=1 AND S.Environment IN ('UAT','TEST','DEVELOPMENT')
 AND I.AuthenticationType='WINDOWS' AND I.CredentialReference IS NULL
 AND S.CollectorCode IN (''' + ','.join('?' for _ in ELIGIBLE) + ''')
 ORDER BY S.NextRunDateUTC, S.ExecutionPriority, S.InstanceID, S.CollectorID;'''

def _positive(value, maximum):
    return type(value) is int and 1 <= value <= maximum

def _endpoint(value, identity=False):
    pattern = r'[A-Za-z0-9_.-]+(?:\\[A-Za-z0-9_.-]+)?' + ('' if identity else r'(?:,[0-9]{1,5})?')
    return isinstance(value,str) and len(value)<=256 and not value.upper().startswith('REPLACE_') and re.fullmatch(pattern,value) is not None and (',' not in value or 1<=int(value.rsplit(',',1)[1])<=65535)

def discover(repository, target=None):
    # Repository._cursor enforces identity and a clean autocommit session.
    with closing(repository._cursor()) as c:
        if target is None:
            c.execute(DUE_SQL, *sorted(ELIGIBLE))
        else:
            sql = DUE_SQL.replace(' ORDER BY', ' AND S.InstanceID=? ORDER BY')
            c.execute(sql, *sorted(ELIGIBLE), target.instance_id)
        row = c.fetchone()
        if row is None:
            return None
        if c.fetchone() is not None or c.nextset():
            raise SchedulerError('Unexpected scheduling result.')
        item = Candidate(*row)
        if (item.code not in ELIGIBLE or not _positive(item.instance_id,2147483647)
            or not _positive(item.collector_id,2147483647) or not _endpoint(item.server,True)
            or not _endpoint(item.endpoint) or not _positive(item.login_timeout,300)
            or not _positive(item.command_timeout,600) or not _positive(item.max_rows,20000)):
            raise SchedulerError('Invalid scheduling metadata.')
        if target is not None and (item.instance_id, item.server, item.endpoint) != (target.instance_id, target.server, target.endpoint):
            raise SchedulerError('Approved target identity mismatch before reservation.')
        return item

def recheck(repository, item):
    # Reservation has changed the due status to RUNNING. Recheck local pilot policy
    # and endpoint metadata before opening a remote connection.
    sql = DUE_SQL.split(' WHERE ')[0] + """ WHERE S.InstanceID=? AND S.CollectorID=?
    AND S.ScheduleStatus='RUNNING' AND S.IsPilotInstance=1
    AND S.Environment IN ('UAT','TEST','DEVELOPMENT') AND S.InstanceEnabled=1
    AND S.CollectorEnabled=1 AND S.AssignmentEnabled=1
    AND I.AuthenticationType='WINDOWS' AND I.CredentialReference IS NULL;"""
    with closing(repository._cursor()) as c:
        c.execute(sql,item.instance_id,item.collector_id)
        row=c.fetchone()
        if row is None or Candidate(*row)!=item or c.fetchone() is not None or c.nextset():
            raise SchedulerError('Pilot assignment changed after reservation.')

class Scheduler:
    """One tick at a time. Factories must return fresh dedicated encrypted sessions.
    No autonomous loop, retry, counter epochs or production execution in this increment.
    The configuration loader still blocks activation; this is a library/test contract.
    """
    def __init__(self, settings, repository_factory, remote_factory, directory, *, expected_repository, authorized=False, journal=None, target=None):
        self.settings=settings
        self.repository_factory=repository_factory
        self.remote_factory=remote_factory
        self.directory=directory
        self.expected_repository=expected_repository
        self.authorized=authorized
        self.halted=False
        self.journal=journal
        self.target=target
        self._journal_tick=None
        from threading import Lock
        self._lock=Lock()

    def tick(self):
        if not self._lock.acquire(blocking=False):
            raise SchedulerError('Scheduler tick already active.')
        try:
            if self.journal is None:
                return self._tick()
            if self.halted or self.authorized is not True or self.settings.monitoring_enabled is not True or self.settings.pilot_mode_enabled is not True or self.settings.production_collection_enabled is not False:
                raise SchedulerError('Authorized non-production pilot required.')
            try:
                self._journal_tick = self.journal.begin()
                result = self._tick()
                self.journal.finish(self._journal_tick, result)
                return result
            except BaseException:
                self.halted = True
                raise
            finally:
                self._journal_tick = None
        finally:
            self._lock.release()

    def _tick(self):
        s=self.settings
        if (self.halted or self.authorized is not True or s.monitoring_enabled is not True
            or s.pilot_mode_enabled is not True or s.production_collection_enabled is not False):
            raise SchedulerError('Authorized non-production pilot required.')
        token=None
        try:
            with closing(self.repository_factory()) as central:
                repo=Repository(central, expected_server=self.expected_repository, authorized=True)
                item=discover(repo) if self.target is None else discover(repo,self.target)
                if item is None:
                    return 'IDLE'
                token=uuid4()
                if self.journal is not None:
                    self.journal.record_token(self._journal_tick, token)
                reservation=repo.reserve(item.instance_id,item.collector_id,item.code,token)
                # Reservation metadata must agree with the candidate; never execute on mismatch.
                if reservation.server.casefold()!=item.server.casefold() or reservation.max_rows!=item.max_rows:
                    raise SchedulerError('Reservation metadata changed.')
                try:
                    recheck(repo,item)
                    with closing(self.remote_factory(item)) as remote:
                        rows=run_collector(remote,item.code,self.directory,expected_server=item.server,authorized=True,max_rows=item.max_rows)
                    rows=validate_metrics(item.code,rows,expected_server=item.server,max_rows=item.max_rows)
                    if not any(row[10]=='SUCCESS' for row in rows):
                        raise SchedulerError('No successful observations.')
                except Exception:
                    repo.fail(reservation)
                    return 'FAILED'
                result=repo.persist(reservation,rows)
                return result[0]
        except Exception:
            self.halted=True
            if token is not None:
                raise ReconciliationRequired(token) from None
            raise SchedulerError('Scheduler stopped before reservation; inspect locally.') from None
