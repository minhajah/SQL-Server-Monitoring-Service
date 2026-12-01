"""Opt-in foreground lifecycle host; no SCM registration or SQL activation."""
from threading import Event, Lock
from ..app_logging.events import LoggedSupervisor
from ..health.status import HealthMonitor


class ServiceHost:
    """Single-use host for an already authorized pilot. Stop is cooperative.

    No restart, no forced cancellation, no extra SQL sessions. The caller owns
    the supervisor, health monitor and all configuration authorization.
    """
    def __init__(self, supervisor, health, *, authorized=False, interval_seconds=5):
        if authorized is not True:
            raise ValueError('Explicit pilot host authorization required.')
        if not isinstance(supervisor, LoggedSupervisor) or not isinstance(health, HealthMonitor):
            raise TypeError('LoggedSupervisor and HealthMonitor required.')
        if type(interval_seconds) is not int or not 1 <= interval_seconds <= 300:
            raise ValueError('Invalid polling interval.')
        self._supervisor = supervisor
        self._health = health
        self._interval = interval_seconds
        self._stop = Event()
        self._lock = Lock()
        self._state = 'NEW'

    @property
    def state(self):
        with self._lock:
            return self._state

    def stop(self):
        self._stop.set()
        with self._lock:
            if self._state == 'RUNNING':
                self._state = 'STOP_PENDING'
        self._supervisor.stop()

    def run(self, *, max_ticks=None):
        if max_ticks is not None and (type(max_ticks) is not int or max_ticks < 1):
            raise ValueError('Invalid tick limit.')
        with self._lock:
            if self._state != 'NEW':
                raise RuntimeError('Host is single-use; operator review required.')
            self._state = 'RUNNING'
        counts = {}
        ticks = 0
        try:
            while not self._stop.is_set() and (max_ticks is None or ticks < max_ticks):
                result = self._supervisor.run(max_ticks=1)
                if not result and self._stop.is_set():
                    break
                if (len(result) != 1 or next(iter(result)) not in ('IDLE','SUCCESS','PARTIAL','FAILED')
                        or type(next(iter(result.values()))) is not int or next(iter(result.values())) != 1):
                    raise RuntimeError('Invalid supervisor outcome.')
                status = next(iter(result))
                counts[status] = counts.get(status, 0) + 1
                ticks += 1
                self._health.heartbeat()
                if max_ticks is None or ticks < max_ticks:
                    self._stop.wait(self._interval)
        except BaseException:
            with self._lock:
                self._state = 'HALTED'
            try:
                self.stop()
            except Exception:
                pass
            raise
        with self._lock:
            self._state = 'STOPPED'
        self._stop.set()
        self._supervisor.stop()
        return counts
