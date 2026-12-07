"""Target-bound recovery evidence and explicit, audited operator decisions.

The caller must hold the exclusive process lease for all operations. SQL
inspection is read-only. Never convert a missing SQL run to a retry decision.
"""
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID, uuid4
import json
import os
from .journal import RecoveryJournal, RecoveryBlocked
from ..scheduler.recovery import inspect_run


@contextmanager
def exclusive_lease(path):
    """Nonblocking OS lock, held for the whole pilot/operator operation.

    Requires an ACL-protected local directory. Never delete the lock file.
    """
    p = Path(path).absolute().with_suffix(Path(path).suffix + '.lock')
    if not p.parent.is_dir() or p.is_symlink():
        raise RecoveryBlocked('Protected local lease directory required.')
    with p.open('a+b') as f:
        f.seek(0, 2)
        if f.tell() == 0:
            f.write(b'\0'); f.flush()
        f.seek(0)
        if os.name == 'nt':
            import msvcrt
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise RecoveryBlocked('Pilot or operator already owns the lease.') from None
            try:
                yield
            finally:
                f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise RecoveryBlocked('Pilot or operator already owns the lease.') from None
            try:
                yield
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


class BoundJournal(RecoveryJournal):
    def __init__(self, path, identity):
        super().__init__(path)
        self.identity = self._encode(identity)
        with self._transaction() as db:
            self._check(db)

    @staticmethod
    def _encode(identity):
        if (not isinstance(identity, tuple) or len(identity) != 5
                or type(identity[2]) is not int or identity[2] < 1
                or any(not isinstance(identity[i], str) or not identity[i].strip()
                       for i in (0, 1, 3, 4))):
            raise RecoveryBlocked('Invalid journal binding.')
        return json.dumps(identity, separators=(',', ':'), ensure_ascii=True)

    def _check(self, db):
        if db.execute('SELECT identity FROM binding').fetchall() != [(self.identity,)]:
            raise RecoveryBlocked('Recovery journal target binding mismatch.')
        db.execute('SELECT tick_id, action, operator, reason, observed, created FROM audit LIMIT 0')

    @classmethod
    def initialize(cls, path, identity, *, authorized=False):
        encoded = cls._encode(identity)
        base = RecoveryJournal.initialize(path, authorized=authorized)
        with base._transaction() as db:
            db.execute('CREATE TABLE binding (identity TEXT NOT NULL)')
            db.execute('INSERT INTO binding VALUES (?)', (encoded,))
            db.execute('CREATE TABLE audit (tick_id TEXT, action TEXT NOT NULL, operator TEXT NOT NULL, reason TEXT NOT NULL, observed TEXT NOT NULL, created TEXT NOT NULL, cutoff INTEGER)')
        return cls(path, identity)

    def _streak(self, db):
        cutoff = db.execute("SELECT COALESCE(MAX(cutoff),0) FROM audit WHERE action='ACK_FAILURE_LIMIT'").fetchone()[0]
        streak = 0
        for (status,) in db.execute('SELECT result FROM ticks WHERE rowid>? ORDER BY rowid DESC', (cutoff,)):
            if status == 'SUCCESS': break
            if status in ('FAILED', 'PARTIAL'): streak += 1
            if streak >= 3: break
        return streak

    def begin(self):
        tick = uuid4()
        with self._transaction() as db:
            self._check(db)
            if db.execute('SELECT 1 FROM ticks WHERE result IS NULL LIMIT 1').fetchone():
                raise RecoveryBlocked('Unresolved tick; operator reconciliation required.')
            if self._streak(db) >= 3:
                raise RecoveryBlocked('Persistent failure limit reached; operator review required.')
            db.execute('INSERT INTO ticks(id,started) VALUES (?,?)', (str(tick), self._now()))
        return tick

    @staticmethod
    def _operator(operator, reason, authorized):
        if authorized is not True or any(not isinstance(v, str) or not v.strip() or len(v)>512 or any(ord(c)<32 for c in v) for v in (operator, reason)):
            raise RecoveryBlocked('Explicit operator and documented reason required.')

    def reconcile(self, tick, connection, *, expected_server, operator, reason, authorized=False):
        """Only terminal SQL evidence can resolve a tick with a run token.

        A pre-token crash can be recorded IDLE without opening SQL because the
        journal-enabled scheduler records its token before submitting reservation.
        No SQL state changes, retries, or automatic resets are performed.
        """
        self._operator(operator, reason, authorized)
        if not isinstance(tick, UUID) or expected_server != json.loads(self.identity)[1]:
            raise RecoveryBlocked('Invalid reconciliation identity.')
        with self._transaction() as db:
            self._check(db)
            row = db.execute('SELECT token FROM ticks WHERE id=? AND result IS NULL', (str(tick),)).fetchone()
            if row is None: raise RecoveryBlocked('Unresolved tick required.')
            token = row[0]
            if token is None:
                if connection is not None: raise RecoveryBlocked('Pre-token resolution is local only.')
                observed, result = 'PRE_TOKEN', 'IDLE'
            else:
                if connection is None: raise RecoveryBlocked('SQL terminal evidence required.')
                evidence = inspect_run(connection, UUID(token), expected_server=expected_server, authorized=True)
                if evidence.token != UUID(token) or evidence.status not in ('SUCCESS','PARTIAL','FAILED','TIMEOUT','SKIPPED','CANCELLED') or type(evidence.run_id) is not int or evidence.run_id <= 0:
                    raise RecoveryBlocked('SQL outcome not terminal; no restart authorized.')
                observed = f'{evidence.status}:{evidence.run_id}'
                result = evidence.status if evidence.status in ('SUCCESS','PARTIAL') else 'FAILED'
            db.execute('UPDATE ticks SET result=?,finished=? WHERE id=?', (result,self._now(),str(tick)))
            db.execute('INSERT INTO audit VALUES (?,?,?,?,?,?,NULL)', (str(tick),'RECONCILE',operator,reason,observed,self._now()))
        return observed

    def acknowledge_failures(self, *, operator, reason, authorized=False):
        self._operator(operator, reason, authorized)
        with self._transaction() as db:
            self._check(db)
            if db.execute('SELECT 1 FROM ticks WHERE result IS NULL').fetchone() or self._streak(db)<3:
                raise RecoveryBlocked('No resolved failure-limit incident to acknowledge.')
            cutoff = db.execute('SELECT MAX(rowid) FROM ticks').fetchone()[0]
            db.execute('INSERT INTO audit VALUES (NULL,?,?,?,?,?,?)', ('ACK_FAILURE_LIMIT',operator,reason,'OPERATOR_REVIEW',self._now(),cutoff))

    def audit(self):
        with self._transaction() as db:
            self._check(db)
            return tuple(db.execute('SELECT tick_id,action,operator,reason,observed,created FROM audit ORDER BY rowid'))
