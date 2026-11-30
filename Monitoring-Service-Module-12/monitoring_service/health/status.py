"""Read-only, opt-in monitoring service health snapshots; no background work."""
from dataclasses import dataclass
from threading import Lock
from time import monotonic, process_time
from shutil import disk_usage
from contextlib import closing
from pathlib import Path
from ..repository.store import Repository


class HealthError(RuntimeError):
    pass


@dataclass(frozen=True)
class LocalHealth:
    uptime_seconds: float
    heartbeat_age_seconds: float | None
    heartbeat_status: str
    process_cpu_seconds: float
    disk_free_bytes: int | None
    disk_status: str
    active_connections: int
    peak_connections: int
    connection_limit: int


class HealthMonitor:
    """Lifetime of this object, not operating system or Windows service uptime.

    Caller records heartbeat after a completed polling tick (including IDLE).
    Snapshot never opens SQL sessions or writes files.
    """
    def __init__(self, log_directory, *, connection_limit=2, heartbeat_limit=120,
                 disk_warning_bytes=1024**3):
        if (type(connection_limit) is not int or not 1 <= connection_limit <= 2
                or type(heartbeat_limit) is not int or not 1 <= heartbeat_limit <= 3600
                or type(disk_warning_bytes) is not int or disk_warning_bytes < 0):
            raise ValueError('Invalid health configuration.')
        self._path = Path(log_directory)
        self._limit = connection_limit
        self._heartbeat_limit = heartbeat_limit
        self._disk_warning = disk_warning_bytes
        self._start = monotonic()
        self._cpu_start = process_time()
        self._last = None
        self._lock = Lock()

    def heartbeat(self):
        with self._lock:
            self._last = monotonic()

    def snapshot(self, *, connection_counts):
        active, peak = connection_counts
        if (type(active) is not int or type(peak) is not int
                or not 0 <= active <= peak <= self._limit):
            raise ValueError('Invalid connection counts.')
        with self._lock:
            now = monotonic()
            age = None if self._last is None else now - self._last
        state = ('NOT YET OBSERVED' if age is None else
                 'STALE' if age > self._heartbeat_limit else 'CURRENT')
        try:
            free = disk_usage(self._path).free
            disk_state = 'LOW SPACE' if free < self._disk_warning else 'OK'
        except OSError:
            free, disk_state = None, 'UNKNOWN'
        return LocalHealth(now-self._start, age, state,
                           process_time()-self._cpu_start, free, disk_state,
                           active, peak, self._limit)


@dataclass(frozen=True)
class RepositoryHealth:
    status_counts: tuple[tuple[str, int], ...]
    assignment_count: int
    last_run_counts: tuple[tuple[str, int], ...]


# Only aggregate counts; do not expose instance names or error messages.
QUERY = """SELECT CollectionHealthStatus, COALESCE(LastRunStatus,'NO RUN'),
COUNT_BIG(*) FROM dbo.vw_CollectionHealth
GROUP BY CollectionHealthStatus, COALESCE(LastRunStatus,'NO RUN');"""


def inspect_repository(connection, *, expected_server, authorized=False):
    """Caller owns a dedicated authorized autocommit connection, obtained
    within the existing connection budget. Discard it on failure.
    Latest run counts are assignment snapshots, not historical success rates.
    """
    if authorized is not True:
        raise HealthError('Explicit repository inspection authorization required.')
    health, runs = {}, {}
    try:
        repo = Repository(connection, expected_server=expected_server, authorized=True)
        with closing(repo._cursor()) as cursor:
            cursor.execute('SET LOCK_TIMEOUT 5000; SET DEADLOCK_PRIORITY LOW;')
            cursor.execute(QUERY)
            for status, run, count in cursor:
                if (not isinstance(status, str) or not status or len(status)>64
                        or run not in ('NO RUN','RUNNING','SUCCESS','PARTIAL','FAILED','TIMEOUT','SKIPPED','CANCELLED')
                        or type(count) is not int or count <= 0):
                    raise HealthError('Invalid health result.')
                health[status] = health.get(status, 0) + count
                runs[run] = runs.get(run, 0) + count
            if cursor.nextset():
                raise HealthError('Unexpected additional health result.')
        return RepositoryHealth(tuple(sorted(health.items())), sum(health.values()),
                                tuple(sorted(runs.items())))
    except Exception:
        raise HealthError('Repository health unavailable; discard session and inspect locally.') from None
