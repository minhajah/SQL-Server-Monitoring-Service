"""Local durable pilot tick journal. Never retries or changes SQL state."""
import sqlite3
from pathlib import Path
from contextlib import closing, contextmanager
from uuid import UUID, uuid4
from datetime import datetime, timezone

class RecoveryBlocked(RuntimeError):
    pass

class RecoveryJournal:
    """One journal per repository/pilot, on a protected local disk.
    Missing or damaged state blocks startup; initialization is separate.
    Pending ticks are never automatically cleared. No SQL credentials stored.
    """
    def __init__(self, path):
        self.path = Path(path).absolute()
        if not self.path.is_file() or self.path.is_symlink():
            raise RecoveryBlocked('Existing local recovery journal required.')

    @classmethod
    def initialize(cls, path, *, authorized=False):
        if authorized is not True:
            raise RecoveryBlocked('Explicit initialization required.')
        path = Path(path).absolute()
        # Exclusive creation prevents replacing an existing recovery record.
        with path.open('xb'):
            pass
        journal = cls(path)
        with journal._transaction() as db:
            db.execute('CREATE TABLE ticks (id TEXT PRIMARY KEY, started TEXT NOT NULL, token TEXT UNIQUE, result TEXT, finished TEXT)')
        return journal

    @contextmanager
    def _transaction(self):
        try:
            with closing(sqlite3.connect(self.path.as_uri() + '?mode=rw', uri=True, timeout=2, isolation_level=None)) as db:
                db.execute('PRAGMA synchronous=FULL')
                db.execute('BEGIN IMMEDIATE')
                try:
                    yield db
                    db.execute('COMMIT')
                except BaseException:
                    if db.in_transaction:
                        db.execute('ROLLBACK')
                    raise
        except sqlite3.Error:
            raise RecoveryBlocked('Recovery journal unavailable; stop and inspect locally.') from None

    def begin(self):
        tick = uuid4()
        with self._transaction() as db:
            if db.execute('SELECT 1 FROM ticks WHERE result IS NULL LIMIT 1').fetchone():
                raise RecoveryBlocked('Unresolved tick; operator reconciliation required.')
            streak = 0
            for (status,) in db.execute('SELECT result FROM ticks ORDER BY rowid DESC'):
                if status == 'SUCCESS': break
                if status in ('FAILED','PARTIAL'): streak += 1
                if streak >= 3:
                    raise RecoveryBlocked('Persistent failure limit reached; operator review required.')
            db.execute('INSERT INTO ticks(id,started) VALUES (?,?)',(str(tick),self._now()))
        return tick

    def record_token(self, tick, token):
        if not isinstance(tick, UUID) or not isinstance(token, UUID):
            raise RecoveryBlocked('Invalid recovery identity.')
        with self._transaction() as db:
            if db.execute('UPDATE ticks SET token=? WHERE id=? AND result IS NULL AND token IS NULL',(str(token),str(tick))).rowcount != 1:
                raise RecoveryBlocked('Recovery token cannot be recorded.')

    def finish(self, tick, status):
        if not isinstance(tick, UUID) or status not in ('IDLE','SUCCESS','FAILED','PARTIAL'):
            raise RecoveryBlocked('Invalid recovery outcome.')
        with self._transaction() as db:
            if db.execute("UPDATE ticks SET result=?,finished=? WHERE id=? AND result IS NULL AND ((token IS NULL AND ?='IDLE') OR (token IS NOT NULL AND ?<>'IDLE'))",(status,self._now(),str(tick),status,status)).rowcount != 1:
                raise RecoveryBlocked('Recovery outcome cannot be recorded.')

    def pending(self):
        with self._transaction() as db:
            return tuple(db.execute('SELECT id,started,token FROM ticks WHERE result IS NULL ORDER BY rowid'))

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()
