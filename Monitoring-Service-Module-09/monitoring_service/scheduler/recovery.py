"""Conservative pilot failure supervision and read-only operator reconciliation."""
from dataclasses import dataclass
from threading import Event, Lock
from uuid import UUID
from contextlib import closing
from .engine import SchedulerError, ReconciliationRequired
from .polling import PilotPoller
from ..repository.store import Repository


class CircuitOpen(SchedulerError):
    """Operator inspection required; never reset automatically."""


class SupervisedPoller:
    """Run one authorized tick at a time; SQL owns assignment retry timing.

    Count consecutive FAILED/PARTIAL results globally. IDLE does not reset
    the streak. Exceptions, unknown outcomes and cleanup errors halt at once.
    No retry of an original reservation, transaction or connection exception.
    """
    def __init__(self, poller, *, failure_limit=3, interval_seconds=5):
        if not isinstance(poller, PilotPoller):
            raise TypeError('PilotPoller required.')
        if type(failure_limit) is not int or not 1 <= failure_limit <= 10:
            raise ValueError('Failure limit must be 1–10.')
        if type(interval_seconds) is not int or not 1 <= interval_seconds <= 300:
            raise ValueError('Interval must be 1–300 seconds.')
        self._poller = poller
        self._limit = failure_limit
        self._interval = interval_seconds
        self._stop = Event()
        self._lock = Lock()
        self._halted = False
        self._streak = 0

    @property
    def failure_streak(self):
        return self._streak

    @property
    def halted(self):
        return self._halted

    def stop(self):
        self._stop.set()
        self._poller.stop()

    def run(self, *, max_ticks=None):
        if max_ticks is not None and (type(max_ticks) is not int or max_ticks < 1):
            raise ValueError('max_ticks must be positive or None.')
        if not self._lock.acquire(blocking=False):
            raise SchedulerError('Supervisor already running.')
        counts = {}
        ticks = 0
        try:
            if self._halted:
                raise CircuitOpen('Supervisor halted; inspect before restart.')
            while not self._stop.is_set() and (max_ticks is None or ticks < max_ticks):
                result = self._poller.run(max_ticks=1)
                if not result and self._stop.is_set():
                    break
                if len(result) != 1 or next(iter(result.values())) != 1:
                    raise SchedulerError('Unexpected tick result.')
                status = next(iter(result))
                if status not in ('SUCCESS', 'FAILED', 'PARTIAL', 'IDLE'):
                    raise SchedulerError('Unexpected tick status.')
                counts[status] = counts.get(status, 0) + 1
                ticks += 1
                if status in ('FAILED', 'PARTIAL'):
                    self._streak += 1
                elif status == 'SUCCESS':
                    self._streak = 0
                if self._streak >= self._limit:
                    raise CircuitOpen('Consecutive unsuccessful collections; inspect before restart.')
                if max_ticks is None or ticks < max_ticks:
                    self._stop.wait(self._interval)
            return counts
        except BaseException:
            self._halted = True
            self.stop()
            raise
        finally:
            self._lock.release()


@dataclass(frozen=True)
class RunInspection:
    token: UUID
    run_id: int | None
    status: str


def inspect_run(connection, token, *, expected_server, authorized=False):
    """Read original token on a dedicated approved operator connection.

    Caller owns connection. Requires explicit SELECT permission on the three
    columns of CollectionRuns. No status changes, recovery, or restart decision.
    Missing row is NOT proof that a retry is safe. Stop the service first.
    """
    if authorized is not True or not isinstance(token, UUID):
        raise SchedulerError('Explicit operator authorization and UUID required.')
    try:
        repo = Repository(connection, expected_server=expected_server, authorized=True)
        with closing(repo._cursor()) as cursor:
            cursor.execute('SELECT CollectionRunID, RunStatus FROM dbo.CollectionRuns WHERE RunToken=?;', str(token))
            row = cursor.fetchone()
            if cursor.fetchone() is not None or cursor.nextset():
                raise SchedulerError('Unexpected inspection result.')
            if row is None:
                return RunInspection(token, None, 'NOT FOUND')
            run_id, status = row
            if type(run_id) is not int or run_id <= 0 or status not in ('RUNNING','SUCCESS','PARTIAL','FAILED','TIMEOUT','SKIPPED','CANCELLED'):
                raise SchedulerError('Invalid inspection result.')
            return RunInspection(token, run_id, status)
    except Exception:
        raise SchedulerError('Run inspection failed; discard session and review permissions locally.') from None
