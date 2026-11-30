"""Explicit local JSONL logging; no SQL, network or root logger changes."""
import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from threading import Lock, Event
from uuid import UUID, uuid4
from ..scheduler.recovery import SupervisedPoller, CircuitOpen
from ..scheduler.engine import ReconciliationRequired

EVENTS = frozenset({'START','STOP','SUCCESS','PARTIAL','FAILED','IDLE','HALTED','CIRCUIT_OPEN','RECONCILIATION_REQUIRED'})
PATTERN = re.compile(r'monitoring-(\d{4}-\d{2}-\d{2})-([0-9a-f]{32})\.jsonl')

class LogError(RuntimeError):
    pass

class EventLog:
    def __init__(self, directory, *, retention_days=30, max_bytes=10*1024*1024):
        if type(retention_days) is not int or not 1 <= retention_days <= 365:
            raise ValueError('Invalid retention days.')
        if type(max_bytes) is not int or not 1024 <= max_bytes <= 100*1024*1024:
            raise ValueError('Invalid daily file size limit.')
        self.directory = Path(directory).resolve()
        self.retention_days = retention_days
        self.max_bytes = max_bytes
        self.session = uuid4().hex
        self._lock = Lock()

    def write(self, event, *, token=None):
        if not isinstance(event,str) or event not in EVENTS or (token is not None and (event != 'RECONCILIATION_REQUIRED' or not isinstance(token, UUID))):
            raise ValueError('Invalid logging event.')
        if event == 'RECONCILIATION_REQUIRED' and token is None:
            raise ValueError('Run token required.')
        now = datetime.now(timezone.utc)
        record = {'timestamp_utc': now.isoformat(), 'event': event, 'session': self.session}
        if token is not None:
            record['run_token'] = str(token)
        payload = (json.dumps(record, separators=(',', ':'))+'\n').encode('utf-8')
        path = self.directory / f'monitoring-{now.date().isoformat()}-{self.session}.jsonl'
        with self._lock:
            try:
                self.directory.mkdir(parents=True, exist_ok=True)
                if path.is_symlink() or (path.exists() and not path.is_file()):
                    raise LogError('Unsafe log file.')
                with path.open('ab') as f:
                    if f.tell()+len(payload)>self.max_bytes:
                        raise LogError('Daily log capacity reached.')
                    f.write(payload)
                    f.flush()
                    # Flush to OS storage for run-token recovery.
                    import os
                    os.fsync(f.fileno())
            except OSError:
                raise LogError('Local logging failed.') from None

    def retention(self, *, apply=False, service_stopped=False):
        """Preview by default; delete only expired, matching regular files when stopped."""
        if type(apply) is not bool or (apply and service_stopped is not True):
            raise ValueError('Stop all service processes before applying retention.')
        cutoff = datetime.now(timezone.utc).date()-timedelta(days=self.retention_days)
        names=[]
        try:
            if not self.directory.exists():
                return ()
            for p in sorted(self.directory.iterdir()):
                m=PATTERN.fullmatch(p.name)
                if not m or p.is_symlink() or not p.is_file():
                    continue
                try:
                    day=datetime.strptime(m[1], '%Y-%m-%d').date()
                except ValueError:
                    continue
                if day < cutoff:
                    # Preserve potential recovery evidence; malformed files also stay.
                    try:
                        with p.open('rb') as stream:
                            protected = any(json.loads(line).get('event') == 'RECONCILIATION_REQUIRED' for line in stream)
                    except (ValueError, AttributeError, UnicodeError):
                        continue
                    if protected:
                        continue
                    if apply:
                        p.unlink()
                    names.append(p.name)
            return tuple(names)
        except OSError:
            raise LogError('Log retention failed; inspect locally.') from None

class LoggedSupervisor:
    """Opt-in wrapper; preserves supervisor safety and never retries a failed tick."""
    def __init__(self, supervisor, log, *, interval_seconds=5):
        if not isinstance(supervisor, SupervisedPoller) or not isinstance(log, EventLog):
            raise TypeError('Supervisor and event log required.')
        if type(interval_seconds) is not int or not 1 <= interval_seconds <= 300:
            raise ValueError('Invalid interval.')
        self._supervisor=supervisor
        self._log=log
        self._interval=interval_seconds
        self._stop=Event()
        self._lock=Lock()

    def stop(self):
        self._stop.set()
        self._supervisor.stop()

    def run(self, *, max_ticks=None):
        if max_ticks is not None and (type(max_ticks) is not int or max_ticks<1):
            raise ValueError('Invalid tick limit.')
        if not self._lock.acquire(False):
            raise LogError('Logging supervisor already running.')
        counts={}
        ticks=0
        try:
            self._log.write('START')
            while not self._stop.is_set() and (max_ticks is None or ticks<max_ticks):
                result=self._supervisor.run(max_ticks=1)
                if not result and self._stop.is_set():
                    break
                if len(result)!=1 or next(iter(result.values()))!=1:
                    raise LogError('Unexpected supervisor result.')
                status=next(iter(result))
                if status not in ('IDLE','SUCCESS','PARTIAL','FAILED'):
                    raise LogError('Unexpected supervisor status.')
                self._log.write(status)
                counts[status]=counts.get(status,0)+1
                ticks+=1
                if max_ticks is None or ticks<max_ticks:
                    self._stop.wait(self._interval)
            self._log.write('STOP')
            return counts
        except BaseException as exc:
            self.stop()
            try:
                if isinstance(exc, ReconciliationRequired):
                    self._log.write('RECONCILIATION_REQUIRED',token=exc.token)
                elif isinstance(exc,CircuitOpen):
                    self._log.write('CIRCUIT_OPEN')
                else:
                    self._log.write('HALTED')
            except Exception:
                # Preserve the original exception (especially its run token).
                pass
            raise
        finally:
            self._lock.release()
