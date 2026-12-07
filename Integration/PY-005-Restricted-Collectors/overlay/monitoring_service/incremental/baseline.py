"""Durable local diagnostic snapshots. Not a repository ingestion checkpoint.
Use a protected local directory, one database per deployment, explicit initialization.
No scheduler integration, SQL connections, epoch claims, or delta authorization.
"""
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
import json
import sqlite3
from .continuity import audit_continuity, extract_evidence, REQUIRED
from .state import IncrementalError
from ..validation.metrics import validate_metrics

@dataclass(frozen=True)
class BaselineResult:
    status: str
    reasons: tuple[str, ...] = ()
    ingestion_allowed: bool = False


def _identity(value):
    if not isinstance(value, str) or not value.strip() or len(value)>128 or '\x00' in value:
        raise IncrementalError('Invalid baseline identity.')
    return value.casefold()


def _snapshot(code, rows, server):
    if code not in REQUIRED:
        raise IncrementalError('Unsupported baseline collector.')
    rows = validate_metrics(code, rows, expected_server=server, max_rows=20000)
    if len({r[0] for r in rows}) != 1 or any(r[10] not in ('SUCCESS','NOT APPLICABLE') for r in rows):
        raise IncrementalError('Incomplete baseline snapshot.')
    extract_evidence(code, rows)
    # Error text is unnecessary for continuity and may contain confidential data.
    return tuple(r[:11]+(None,) for r in rows)


def _encode(rows):
    return json.dumps([[r[0].isoformat(), *r[1:8], str(r[8]) if r[8] is not None else None, *r[9:]] for r in rows], separators=(',',':'), ensure_ascii=True)


def _decode(payload):
    return [tuple([datetime.fromisoformat(r[0]), *r[1:8], Decimal(r[8]) if r[8] is not None else None, *r[9:]]) for r in json.loads(payload)]


class BaselineStore:
    def __init__(self, path, deployment):
        self.path = Path(path).absolute()
        self.deployment = _identity(deployment)

    def initialize(self):
        # Exclusive creation prevents accidentally replacing existing history.
        with self.path.open('xb'):
            pass
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE metadata (version INTEGER NOT NULL, deployment TEXT NOT NULL)')
            db.execute('INSERT INTO metadata VALUES (1, ?)', (self.deployment,))
            db.execute('CREATE TABLE baseline (instance_id INTEGER NOT NULL, code TEXT NOT NULL, server TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(instance_id, code))')

    def observe(self, instance_id, code, rows, *, expected_server):
        if type(instance_id) is not int or not 1 <= instance_id <= 2147483647:
            raise IncrementalError('Invalid registered instance ID.')
        server = _identity(expected_server)
        current = _snapshot(code, rows, expected_server)
        payload = _encode(current)
        try:
            with closing(sqlite3.connect(self.path.as_uri()+'?mode=rw', uri=True, timeout=5)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                if db.execute('SELECT version, deployment FROM metadata').fetchall() != [(1,self.deployment)]:
                    raise IncrementalError('Baseline deployment or schema mismatch.')
                old = db.execute('SELECT server,payload FROM baseline WHERE instance_id=? AND code=?',(instance_id,code)).fetchone()
                if old is None:
                    db.execute('INSERT INTO baseline VALUES (?,?,?,?)',(instance_id,code,server,payload))
                    return BaselineResult('BASELINE_INITIALIZED')
                if old[0] != server:
                    raise IncrementalError('Registered server identity changed; manual review required.')
                previous = _snapshot(code,_decode(old[1]),expected_server)
                result = audit_continuity(code,previous,current,expected_server=expected_server)
                db.execute('UPDATE baseline SET payload=? WHERE instance_id=? AND code=?',(payload,instance_id,code))
                return BaselineResult(result.status,result.reasons)
        except (sqlite3.Error, ValueError, TypeError, IndexError, ArithmeticError) as exc:
            raise IncrementalError('Baseline access or validation failed; no observation accepted.') from None
