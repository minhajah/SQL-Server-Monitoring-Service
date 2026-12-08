"""Bounded diagnostic event pages; no scheduler or repository writes.
Never infer continuity from a monotonically increasing history ID alone.
"""
from dataclasses import dataclass
from datetime import datetime
import re
from .state import IncrementalError

MAX_PAGE = 500

def _digest(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None

@dataclass(frozen=True)
class HistoryRow:
    position: int
    fingerprint: str
    status: int

@dataclass(frozen=True)
class HistoryPage:
    server: str
    anchor: HistoryRow
    highest_before: int
    highest_after: int
    rows: tuple
    complete: bool

@dataclass(frozen=True)
class PageResult:
    status: str
    next_anchor: HistoryRow | None = None
    rows: tuple = ()
    more: bool = False
    coverage_verified: bool = False
    ingestion_allowed: bool = False


def _row(row):
    return (isinstance(row, HistoryRow) and type(row.position) is int
            and 0 < row.position <= 2147483647 and _digest(row.fingerprint)
            and type(row.status) is int and row.status in (0,1,2,3,4))


def assess_history_page(page, previous, *, expected_server):
    """Validate an anchor-inclusive SQL Agent page, without advancing state.
    All history rows (including step rows) must be included in the input.
    Gaps in identity sequence alone do not prove purge; retained anchor is
    necessary but insufficient to establish full history coverage.
    """
    if not isinstance(page, HistoryPage) or not _row(previous) or not _row(page.anchor):
        raise IncrementalError('Invalid history evidence.')
    if not isinstance(expected_server,str) or not expected_server.strip() or not isinstance(page.server,str) or page.server.casefold()!=expected_server.casefold():
        raise IncrementalError('History server mismatch.')
    if page.complete is not True or page.anchor != previous:
        return PageResult('ANCHOR_OR_COLLECTION_UNVERIFIED')
    if any(type(v) is not int or not previous.position<=v<=2147483647 for v in (page.highest_before,page.highest_after)) or page.highest_before!=page.highest_after:
        return PageResult('SOURCE_CHANGED')
    if not isinstance(page.rows,tuple) or len(page.rows)>MAX_PAGE+1 or any(not _row(r) for r in page.rows):
        raise IncrementalError('Invalid bounded history page.')
    ids=[previous.position]+[r.position for r in page.rows]
    if any(a>=b for a,b in zip(ids,ids[1:])) or ids[-1]>page.highest_before:
        raise IncrementalError('Invalid history ordering.')
    more=len(page.rows)>MAX_PAGE
    if not more and ids[-1]!=page.highest_before:
        return PageResult('TAIL_UNVERIFIED')
    selected=page.rows[:MAX_PAGE]
    return PageResult('DIAGNOSTIC_PAGE',selected[-1] if selected else previous,selected,more)

@dataclass(frozen=True)
class LogObservation:
    server: str
    startup: datetime
    archive_inventory: tuple
    # ordered, multiplicity-preserving fingerprints of complete retained window
    rows: tuple
    complete: bool


def assess_log_overlap(previous, current, *, expected_server):
    """Compare exact retained-window prefixes. Never equate zero with coverage.
    Caller must independently establish identical window and full result sets.
    Archive inventory contains stable generation evidence, not growing sizes.
    """
    for obs in (previous,current):
        if not isinstance(obs,LogObservation) or not isinstance(expected_server,str) or not expected_server.strip() or not isinstance(obs.server,str) or obs.server.casefold()!=expected_server.casefold():
            raise IncrementalError('Log server mismatch.')
        if not isinstance(obs.startup,datetime) or not isinstance(obs.archive_inventory,tuple) or not obs.archive_inventory or any(not _digest(x) for x in obs.archive_inventory) or not isinstance(obs.rows,tuple) or len(obs.rows)>10000 or any(not _digest(x) for x in obs.rows):
            raise IncrementalError('Invalid log evidence.')
    if previous.complete is not True or current.complete is not True:
        return PageResult('INCOMPLETE_LOG_WINDOW')
    if previous.startup!=current.startup or previous.archive_inventory!=current.archive_inventory:
        return PageResult('ROTATION_OR_RESTART_UNVERIFIED')
    if current.rows[:len(previous.rows)]!=previous.rows:
        return PageResult('LOG_PREFIX_CHANGED')
    return PageResult('DIAGNOSTIC_LOG_SUFFIX',rows=current.rows[len(previous.rows):])


def _checked_sets(result_sets, expected_columns, limits):
    """Validate fully consumed result sets from the approved sidecar only.

    Each result set is a (column_names, rows) tuple, in SQL order. A caller
    must discard the entire response if execute/fetch/nextset raises, or if
    result consumption is interrupted. This function never executes SQL.
    """
    if not isinstance(result_sets, tuple) or len(result_sets) != len(expected_columns):
        raise IncrementalError('Missing or extra result sets.')
    output = []
    for result, columns, limit in zip(result_sets, expected_columns, limits):
        if not isinstance(result, tuple) or len(result) != 2:
            raise IncrementalError('Invalid result set.')
        names, rows = result
        if names != columns or not isinstance(rows, tuple) or len(rows) > limit:
            raise IncrementalError('Unexpected result schema or row limit.')
        if any(not isinstance(row, tuple) or len(row) != len(columns) for row in rows):
            raise IncrementalError('Invalid result row.')
        output.append(rows)
    if len(output[0]) != 1 or len(output[-1]) != 1:
        raise IncrementalError('Missing or duplicate evidence header/trailer.')
    return output


def _agent_page(result_sets):
    """Translate the exact Agent-History-Page-Evidence.sql result contract.

    All result sets must have been successfully consumed. No cursor writes,
    automatic checkpoint advance, source access or ingestion is performed.
    """
    header, data, trailer = _checked_sets(result_sets, (
        ('ServerName', 'HighestBefore'), ('Position', 'Fingerprint', 'RunStatus'),
        ('HighestAfter',)), (1, MAX_PAGE + 2, 1))
    if not data:
        raise IncrementalError('Missing retained history anchor.')
    rows = tuple(HistoryRow(*row) for row in data)
    if any(not _row(row) for row in rows):
        raise IncrementalError('Invalid history evidence row.')
    server, highest_before = header[0]
    highest_after, = trailer[0]
    page = HistoryPage(server, rows[0], highest_before, highest_after, rows[1:], True)
    return page


def assess_agent_result_sets(result_sets, previous, *, expected_server):
    return assess_history_page(_agent_page(result_sets), previous, expected_server=expected_server)


def deadlock_result_sets(result_sets, *, expected_server):
    """Translate the exact-file XE sidecar; reject incomplete or mixed files.

    A valid observation is only evidence for the diagnostic DeadlockStore.
    It cannot establish full XE history coverage or authorize ingestion.
    """
    from .deadlocks import FileObservation, EventRow, MAX_ROWS, _buffers
    header, data, trailer = _checked_sets(result_sets, (
        ('ServerName', 'FileName', 'StartupLocal'),
        ('FileName', 'FileOffset', 'EventName', 'EventDigest'),
        ('SourceUnchanged',)), (1, MAX_ROWS, 1))
    server, filename, startup = header[0]
    if (not isinstance(expected_server, str) or not expected_server.strip()
            or not isinstance(server, str) or server.casefold() != expected_server.casefold()):
        raise IncrementalError('Unexpected XE server.')
    flag, = trailer[0]
    if type(flag) is not int or flag != 1:
        raise IncrementalError('XE source changed or stability unverified.')
    if any(row[0] != filename for row in data):
        raise IncrementalError('Unexpected XE filename.')
    observation = FileObservation(server, filename, startup,
                                  tuple(EventRow(*row[1:]) for row in data), True)
    _buffers(observation)  # reuse the diagnostic store validation contract
    return observation


def _consume_event_cursor(cursor, schemas, limits):
    """Consume an already-executed diagnostic cursor; never execute SQL.

    Reject partial results, unexpected sets and overflow. Caller owns the
    connection, authorization, command timeout and disposal on failure.
    """
    results = []
    try:
        for index, (schema, limit) in enumerate(zip(schemas, limits)):
            description = cursor.description
            if description is None or tuple(c[0] for c in description) != schema:
                raise IncrementalError('Unexpected cursor schema.')
            rows = []
            while True:
                batch = cursor.fetchmany(min(128, limit + 1 - len(rows)))
                if not batch:
                    break
                if len(batch) > limit - len(rows):
                    raise IncrementalError('Cursor row limit exceeded.')
                rows.extend(tuple(row) for row in batch)
            results.append((schema, tuple(rows)))
            more = cursor.nextset()
            if bool(more) != (index < len(schemas) - 1):
                raise IncrementalError('Missing or extra cursor result sets.')
    except IncrementalError:
        raise
    except Exception:
        raise IncrementalError('Diagnostic cursor consumption failed.') from None
    return tuple(results)


def assess_agent_cursor(cursor, previous, *, expected_server):
    """Read the already-executed Agent sidecar, returning diagnostic evidence."""
    sets = _consume_event_cursor(cursor, (
        ('ServerName', 'HighestBefore'), ('Position', 'Fingerprint', 'RunStatus'),
        ('HighestAfter',)), (1, MAX_PAGE + 2, 1))
    return assess_agent_result_sets(sets, previous, expected_server=expected_server)


def assess_deadlock_cursor(cursor, *, expected_server):
    """Read the already-executed exact-file XE sidecar, without persistence."""
    from .deadlocks import MAX_ROWS
    sets = _consume_event_cursor(cursor, (
        ('ServerName', 'FileName', 'StartupLocal'),
        ('FileName', 'FileOffset', 'EventName', 'EventDigest'),
        ('SourceUnchanged',)), (1, MAX_ROWS, 1))
    return deadlock_result_sets(sets, expected_server=expected_server)


# The diagnostic sidecars are deliberately separate from the production allowlist.
_SOURCE_HASHES = {
    'COL-11': '94fa606dda3d85d5b2d7d1121e106494b8baa7731a55165038a730b8abfc5548',
    'COL-16': '055274d2cee18ffbc19f8b4e1e00daa903b567389e34741a273d7c5f352a2635',
}


def execute_event_diagnostic(code, source_bytes, target, *, authorized_uat=False,
                             previous=None, driver_name='ODBC Driver 18 for SQL Server',
                             login_timeout=10, command_timeout=30, _driver=None):
    """Explicit, single-use UAT diagnostic; never called by the scheduler.

    Caller must verify the target is nonproduction and use a fresh process
    before any ODBC connection. Authorization is an operator assertion, not
    environment discovery. No checkpoint or repository writes are performed.
    """
    import hashlib
    import importlib
    from ..integration.connections import ApprovedTarget
    from ..scheduler.engine import _endpoint
    if (authorized_uat is not True or not isinstance(target, ApprovedTarget)
            or type(target.instance_id) is not int or not 1 <= target.instance_id <= 2147483647
            or not _endpoint(target.server, True) or not _endpoint(target.endpoint)):
        raise IncrementalError('Explicit approved UAT target required.')
    if (not isinstance(code, str) or code not in _SOURCE_HASHES
            or not isinstance(source_bytes, bytes) or len(source_bytes) > 16384
            or hashlib.sha256(source_bytes).hexdigest() != _SOURCE_HASHES[code]):
        raise IncrementalError('Unapproved diagnostic source.')
    if (driver_name not in ('ODBC Driver 17 for SQL Server', 'ODBC Driver 18 for SQL Server')
            or type(login_timeout) is not int or not 1 <= login_timeout <= 30
            or type(command_timeout) is not int or not 1 <= command_timeout <= 60):
        raise IncrementalError('Invalid diagnostic connection policy.')
    sql = source_bytes.decode('utf-8')
    if code == 'COL-16':
        if not _row(previous):
            raise IncrementalError('Retained Agent anchor required.')
        marker = 'DECLARE @Anchor int = NULL;'
        if sql.count(marker) != 1:
            raise IncrementalError('Invalid anchor marker.')
        sql = sql.replace(marker, 'DECLARE @Anchor int = ?;', 1)
    elif previous is not None:
        raise IncrementalError('Unexpected Agent anchor for XE diagnostic.')
    connection = cursor = None
    try:
        driver = _driver if _driver is not None else importlib.import_module('pyodbc')
        if driver_name not in driver.drivers():
            raise IncrementalError('Approved ODBC driver unavailable.')
        driver.pooling = False
        connection = driver.connect('DRIVER={' + driver_name + '};SERVER=' + target.endpoint
            + ';DATABASE=master;Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=no;APP=SQL-Server-Monitoring-Diagnostic',
            timeout=login_timeout, autocommit=True)
        connection.timeout = command_timeout
        cursor = connection.cursor()
        cursor.execute("SELECT CONVERT(nvarchar(128),SERVERPROPERTY('ServerName')), DB_NAME(), TRY_CONVERT(int,SERVERPROPERTY('ProductMajorVersion')), TRY_CONVERT(int,SERVERPROPERTY('EngineEdition'));")
        row = cursor.fetchone()
        if (row is None or len(row) != 4 or not isinstance(row[0], str)
                or row[0].casefold() != target.server.casefold() or row[1] != 'master'
                or type(row[2]) is not int or row[2] not in (13,14,15,16)
                or row[3] not in (2,3,4) or cursor.fetchone() is not None or cursor.nextset()):
            raise IncrementalError('Diagnostic source identity or platform mismatch.')
        if code == 'COL-16':
            cursor.execute(sql, previous.position)
            return assess_agent_cursor(cursor, previous, expected_server=target.server)
        cursor.execute(sql)
        return assess_deadlock_cursor(cursor, expected_server=target.server)
    except IncrementalError:
        raise
    except Exception:
        raise IncrementalError('Diagnostic execution failed; inspect locally.') from None
    finally:
        failed = False
        for resource in (cursor, connection):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    failed = True
        if failed:
            raise IncrementalError('Diagnostic cleanup failed; stop this process.') from None


class AgentEvidenceStore:
    """Durable local diagnostic evidence, NOT the central collection checkpoint.

    Explicit retained-anchor enrollment; compare-and-swap on every page.
    A changed/purged anchor blocks progress. No automatic re-enrollment.
    Use an ACL-protected local directory, not a network share. Never commit DB.
    """
    def __init__(self, path, deployment):
        from pathlib import Path
        from .deadlocks import _text
        self.path = Path(path).absolute()
        self.deployment = _text(deployment, 128)

    def initialize(self, *, authorized=False):
        import sqlite3
        from contextlib import closing
        if authorized is not True or not self.path.parent.is_dir():
            raise IncrementalError('Explicit local store authorization required.')
        try:
            with self.path.open('xb'):
                pass
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                db.execute('CREATE TABLE metadata (version INTEGER, deployment TEXT)')
                db.execute('INSERT INTO metadata VALUES (1,?)', (self.deployment,))
                db.execute('CREATE TABLE source (instance_id INTEGER PRIMARY KEY, server TEXT NOT NULL, position INTEGER NOT NULL, fingerprint TEXT NOT NULL, status INTEGER NOT NULL)')
                db.execute('CREATE TABLE evidence (instance_id INTEGER NOT NULL, position INTEGER NOT NULL, fingerprint TEXT NOT NULL, status INTEGER NOT NULL, PRIMARY KEY(instance_id,position))')
        except (OSError, sqlite3.Error):
            raise IncrementalError('Agent store initialization failed; inspect local file before retry.') from None

    def _transaction(self):
        from contextlib import contextmanager, closing
        import sqlite3
        @contextmanager
        def transaction():
            try:
                if self.path.is_symlink():
                    raise IncrementalError('Redirected Agent store.')
                with closing(sqlite3.connect(self.path.as_uri()+'?mode=rw', uri=True, timeout=5)) as db, db:
                    db.execute('PRAGMA synchronous=FULL')
                    db.execute('BEGIN IMMEDIATE')
                    if db.execute('SELECT version,deployment FROM metadata').fetchall() != [(1,self.deployment)]:
                        raise IncrementalError('Agent deployment or schema mismatch.')
                    yield db
            except sqlite3.Error:
                raise IncrementalError('Agent evidence transaction failed.') from None
        return transaction()

    @staticmethod
    def _identity(instance_id, server):
        from .deadlocks import _text
        if type(instance_id) is not int or not 1 <= instance_id <= 2147483647:
            raise IncrementalError('Invalid registered instance ID.')
        return _text(server,128).casefold()

    def enroll(self, instance_id, anchor, *, expected_server, authorized=False):
        server = self._identity(instance_id, expected_server)
        if authorized is not True or not _row(anchor):
            raise IncrementalError('Explicit retained-anchor enrollment required.')
        with self._transaction() as db:
            if db.execute('SELECT 1 FROM source WHERE instance_id=?',(instance_id,)).fetchone():
                raise IncrementalError('Agent source already enrolled; no automatic reset.')
            db.execute('INSERT INTO source VALUES (?,?,?,?,?)', (instance_id,server,anchor.position,anchor.fingerprint,anchor.status))

    @staticmethod
    def _anchor(db, instance_id, server):
        row = db.execute('SELECT server,position,fingerprint,status FROM source WHERE instance_id=?',(instance_id,)).fetchone()
        if row is None or row[0] != server or not _row(HistoryRow(*row[1:])):
            raise IncrementalError('Agent source missing or mismatched.')
        return HistoryRow(*row[1:])

    def anchor(self, instance_id, *, expected_server):
        server = self._identity(instance_id, expected_server)
        with self._transaction() as db:
            return self._anchor(db,instance_id,server)

    def observe_result_sets(self, instance_id, result_sets, *, expected_server):
        """Persist only fully consumed diagnostic result sets; validate again under lock."""
        return self.observe(instance_id, _agent_page(result_sets), expected_server=expected_server)

    def observe(self, instance_id, page, *, expected_server):
        """Revalidate original evidence under lock, atomically save rows and anchor.

        Stale/replayed pages cannot advance. Local evidence is not certified
        coverage, nor permission to ingest centrally. Errors roll back both.
        """
        server = self._identity(instance_id, expected_server)
        with self._transaction() as db:
            previous = self._anchor(db,instance_id,server)
            result = assess_history_page(page,previous,expected_server=server)
            if result.status != 'DIAGNOSTIC_PAGE':
                return result
            db.executemany('INSERT INTO evidence VALUES (?,?,?,?)',
                           [(instance_id,r.position,r.fingerprint,r.status) for r in result.rows])
            anchor = result.next_anchor
            db.execute('UPDATE source SET position=?,fingerprint=?,status=? WHERE instance_id=?',
                       (anchor.position,anchor.fingerprint,anchor.status,instance_id))
            return result
