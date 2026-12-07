"""COL-11 diagnostic checkpoint: full exact-file observations, no live ingestion."""
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from .state import IncrementalError

MAX_ROWS = 10000

@dataclass(frozen=True)
class EventRow:
    offset: int
    name: str
    digest: str

@dataclass(frozen=True)
class FileObservation:
    server: str
    filename: str
    startup: str
    rows: tuple
    complete: bool

@dataclass(frozen=True)
class DeadlockResult:
    status: str
    new_deadlocks: int | None = None
    offset: int | None = None
    coverage_verified: bool = False
    ingestion_allowed: bool = False


def _text(x, size):
    if not isinstance(x, str) or not x.strip() or len(x)>size or any(ord(c)<32 for c in x):
        raise IncrementalError('Invalid XE identity.')
    return x


def _buffers(observation):
    if not isinstance(observation, FileObservation) or observation.complete is not True:
        raise IncrementalError('Incomplete XE observation.')
    _text(observation.server,128); _text(observation.startup,128)
    name=_text(observation.filename,260)
    if not name.lower().endswith('.xel') or any(c in name for c in '*?'):
        raise IncrementalError('Expected one exact XEL filename.')
    if not isinstance(observation.rows, tuple) or len(observation.rows)>MAX_ROWS:
        raise IncrementalError('XE row limit exceeded or invalid batch.')
    groups=defaultdict(Counter)
    for row in observation.rows:
        if (not isinstance(row,EventRow) or type(row.offset) is not int or not 0<=row.offset<=2**63-1
                or not isinstance(row.digest,str) or not re.fullmatch('[0-9a-fA-F]{64}',row.digest)):
            raise IncrementalError('Invalid XE row.')
        groups[row.offset][_text(row.name,256),row.digest.lower()]+=1
    # Preserve multiplicity: identical event rows in a buffer may be legitimate.
    return {offset:(hashlib.sha256(json.dumps(sorted((n,h,c) for (n,h),c in counts.items()),separators=(',',':')).encode()).hexdigest(),
                    sum(c for (n,h),c in counts.items() if n=='xml_deadlock_report'))
            for offset,counts in groups.items()}


class DeadlockStore:
    """Local, deployment-bound store. No XML or query text persisted."""
    def __init__(self,path,deployment):
        self.path=Path(path).absolute(); self.deployment=_text(deployment,128)

    def initialize(self):
        with self.path.open('xb'): pass
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE metadata (version INTEGER, deployment TEXT)')
            db.execute('INSERT INTO metadata VALUES (1,?)',(self.deployment,))
            db.execute('CREATE TABLE source (instance_id INTEGER PRIMARY KEY, server TEXT, filename TEXT, startup TEXT)')
            db.execute('CREATE TABLE buffer (instance_id INTEGER, offset INTEGER, fingerprint TEXT, deadlocks INTEGER, PRIMARY KEY(instance_id,offset))')

    def observe(self,instance_id,observation,*,expected_server):
        if type(instance_id) is not int or not 1<=instance_id<=2147483647:
            raise IncrementalError('Invalid registered instance ID.')
        groups=_buffers(observation)
        server=_text(expected_server,128).casefold()
        if observation.server.casefold()!=server:
            raise IncrementalError('Unexpected XE server.')
        identity=(server,observation.filename,observation.startup)
        try:
            with closing(sqlite3.connect(self.path.as_uri()+'?mode=rw',uri=True,timeout=5)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                if db.execute('SELECT version,deployment FROM metadata').fetchall()!=[(1,self.deployment)]:
                    raise IncrementalError('XE deployment or schema mismatch.')
                old=db.execute('SELECT server,filename,startup FROM source WHERE instance_id=?',(instance_id,)).fetchone()
                if old is not None and old[0]!=server:
                    raise IncrementalError('Registered server identity changed.')
                if old is not None and old!=identity:
                    return DeadlockResult('ROLLOVER_OR_RESTART_UNVERIFIED')
                prior={a:(b,c) for a,b,c in db.execute('SELECT offset,fingerprint,deadlocks FROM buffer WHERE instance_id=?',(instance_id,))}
                if any(groups.get(k)!=v for k,v in prior.items()):
                    return DeadlockResult('BUFFER_CHANGED_OR_MISSING')
                new={k:v for k,v in groups.items() if k not in prior}
                if prior and any(k<=max(prior) for k in new):
                    return DeadlockResult('NON_APPEND_OBSERVATION')
                if old is None:
                    db.execute('INSERT INTO source VALUES (?,?,?,?)',(instance_id,*identity))
                db.executemany('INSERT INTO buffer VALUES (?,?,?,?)',[(instance_id,k,*v) for k,v in new.items()])
                # Initial observation is retained history, not a new interval count.
                return DeadlockResult('INITIAL_RETAINED_HISTORY' if old is None else 'SAME_FILE_OBSERVED',
                    None if old is None else sum(v[1] for v in new.values()), max(groups,default=None))
        except sqlite3.Error:
            raise IncrementalError('XE checkpoint transaction failed.') from None
