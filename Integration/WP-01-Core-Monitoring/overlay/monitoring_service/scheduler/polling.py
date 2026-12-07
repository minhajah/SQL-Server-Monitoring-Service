"""Bounded sequential pilot polling; no automatic activation or retries."""
from threading import BoundedSemaphore, Event, Lock
from .engine import Scheduler, SchedulerError


class ConnectionBudget:
    """Share one connection budget across central and remote factories.

    A failed close poisons the budget and retains its slot. Factories must
    return fresh dedicated connections or clean up internally on failure.
    This counts application-owned sessions, not driver-internal sockets.
    """
    def __init__(self, limit):
        if type(limit) is not int or not 1 <= limit <= 2:
            raise ValueError('Connection limit must be 1 or 2.')
        self._slots = BoundedSemaphore(limit)
        self._lock = Lock()
        self._poisoned = False
        self._active = 0
        self._peak = 0

    @property
    def counts(self):
        with self._lock:
            return self._active, self._peak

    def open(self, factory, *args):
        with self._lock:
            if self._poisoned or not self._slots.acquire(blocking=False):
                raise SchedulerError('Connection budget unavailable.')
            self._active += 1
            self._peak = max(self._peak, self._active)
        try:
            connection = factory(*args)
        except BaseException:
            self._release()
            raise
        return _Lease(self, connection)

    def _release(self):
        with self._lock:
            self._active -= 1
            self._slots.release()

    def _poison(self):
        with self._lock:
            self._poisoned = True


class _Lease:
    def __init__(self, budget, connection):
        self._budget = budget
        self._connection = connection
        self._closed = False

    def __getattr__(self, name):
        if self._closed:
            raise SchedulerError('Connection lease closed.')
        return getattr(self._connection, name)

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self._connection.close()
        except BaseException:
            self._budget._poison()
            raise
        self._budget._release()


class PilotPoller:
    """Single worker, interruptible idle wait; stop never kills active SQL.

    One central + one remote session consumes the entire configured budget.
    Module 07 SQL reservation remains authoritative. No retries on exceptions
    or unknown outcomes. No production or DR activation is introduced.
    """
    def __init__(self, settings, repository_factory, remote_factory, directory,
                 *, expected_repository, authorized=False, interval_seconds=5, journal=None, target=None):
        if (authorized is not True or settings.monitoring_enabled is not True
                or settings.pilot_mode_enabled is not True
                or settings.production_collection_enabled is not False):
            raise SchedulerError('Authorized non-production pilot required.')
        if type(settings.maximum_concurrent_connections) is not int or settings.maximum_concurrent_connections != 2:
            raise SchedulerError('Pilot requires a two-session connection budget.')
        if type(interval_seconds) is not int or not 1 <= interval_seconds <= 300:
            raise ValueError('Polling interval must be 1–300 seconds.')
        self.budget = ConnectionBudget(settings.maximum_concurrent_connections)
        self._scheduler = Scheduler(settings,
            lambda: self.budget.open(repository_factory),
            lambda item: self.budget.open(remote_factory, item), directory,
            expected_repository=expected_repository, authorized=authorized, journal=journal, target=target)
        self._interval = interval_seconds
        self._stop = Event()
        self._lock = Lock()
        self._halted = False

    def stop(self):
        self._stop.set()

    def run(self, *, max_ticks=None):
        if max_ticks is not None and (type(max_ticks) is not int or max_ticks < 1):
            raise ValueError('max_ticks must be a positive integer or None.')
        if not self._lock.acquire(blocking=False):
            raise SchedulerError('Poller already running.')
        counts = {}
        ticks = 0
        try:
            if self._halted:
                raise SchedulerError('Poller halted; inspect before creating a new one.')
            while not self._stop.is_set() and (max_ticks is None or ticks < max_ticks):
                try:
                    result = self._scheduler.tick()
                    if self.budget.counts[0] != 0:
                        raise SchedulerError("Connection cleanup incomplete; stop and inspect.")
                    if result not in ('IDLE', 'SUCCESS', 'PARTIAL', 'FAILED'):
                        raise SchedulerError('Unexpected scheduler outcome.')
                except BaseException:
                    self._halted = True
                    self._stop.set()
                    raise
                counts[result] = counts.get(result, 0) + 1
                ticks += 1
                if max_ticks is None or ticks < max_ticks:
                    self._stop.wait(self._interval)
            return counts
        finally:
            self._lock.release()
