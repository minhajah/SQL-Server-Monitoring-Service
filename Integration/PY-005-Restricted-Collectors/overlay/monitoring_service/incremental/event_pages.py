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
