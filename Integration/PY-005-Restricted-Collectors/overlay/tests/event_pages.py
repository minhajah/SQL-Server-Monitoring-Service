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


def assess_agent_result_sets(result_sets, previous, *, expected_server):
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
    return assess_history_page(page, previous, expected_server=expected_server)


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
