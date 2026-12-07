"""Offline source identity and observed-change preview, not trusted deltas."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from uuid import UUID
from .continuity import audit_continuity, extract_evidence
from .state import IncrementalError
from ..validation.metrics import validate_metrics
from ..validation.catalog import CATALOG

@dataclass(frozen=True)
class SourceEvidence:
    server: str
    captured_utc: datetime
    startup_local: datetime
    startup_ticks: int
    # (database_id:file_id, database GUID, file GUID, recovery fork GUID)
    files: tuple = ()

@dataclass(frozen=True)
class ChangePreview:
    status: str
    reasons: tuple
    observed_changes: tuple = ()
    ingestion_allowed: bool = False


def _guid(value):
    try:
        guid = UUID(str(value))
        if not guid.int:
            raise ValueError()
        return guid
    except (ValueError, TypeError, AttributeError):
        raise IncrementalError('Missing or invalid source GUID.') from None


def _source(e, capture, server, code, groups, startup):
    if (not isinstance(e, SourceEvidence) or not isinstance(e.server, str)
            or e.server.casefold() != server.casefold()
            or not isinstance(e.captured_utc, datetime) or e.captured_utc.tzinfo is not None
            or not isinstance(e.startup_local, datetime) or e.startup_local.tzinfo is not None
            or type(e.startup_ticks) is not int or e.startup_ticks < 0
            or abs(e.captured_utc - capture) > timedelta(seconds=30)):
        raise IncrementalError('Invalid or stale source evidence.')
    if code == 'COL-13' and startup != [Decimal(e.startup_ticks)]:
        raise IncrementalError('Wait startup evidence mismatch.')
    files = {}
    if code == 'COL-05':
        for entry in e.files:
            if not isinstance(entry, tuple) or len(entry) != 4:
                raise IncrementalError('Invalid file evidence.')
            key, db, file, fork = entry
            if not isinstance(key, str) or key in files:
                raise IncrementalError('Duplicate or invalid file identity.')
            files[key] = (_guid(db), _guid(file), _guid(fork))
        if set(files) != {key[1] for key in groups}:
            raise IncrementalError('File inventory mismatch.')
    return files


def preview_changes(code, previous, current, previous_source, current_source, *, expected_server, max_gap_seconds):
    """Differences are diagnostic only, never rates or ingestion-ready deltas.

    Caller must capture source metadata adjacent to each sample on the same connection.
    Adjacent metadata and monotonic counters cannot exclude intervening resets.
    """
    if type(max_gap_seconds) is not int or not 1 <= max_gap_seconds <= 86400:
        raise IncrementalError('Invalid maximum gap.')
    a = validate_metrics(code, previous, expected_server=expected_server, max_rows=20000)
    b = validate_metrics(code, current, expected_server=expected_server, max_rows=20000)
    audit = audit_continuity(code, a, b, expected_server=expected_server)
    old, os = extract_evidence(code, a); new, ns = extract_evidence(code, b)
    af = _source(previous_source, a[0][0], expected_server, code, old, os)
    bf = _source(current_source, b[0][0], expected_server, code, new, ns)
    reasons = list(audit.reasons)
    if current_source.captured_utc <= previous_source.captured_utc:
        reasons.append('SOURCE_TIME_NOT_ADVANCING')
    if (a[0][0] + timedelta(seconds=max_gap_seconds) < b[0][0]):
        reasons.append('OBSERVATION_GAP')
    if (previous_source.startup_local, previous_source.startup_ticks) != (current_source.startup_local, current_source.startup_ticks):
        reasons.append('SOURCE_STARTUP_CHANGED')
    if af != bf:
        reasons.append('FILE_IDENTITY_CHANGED')
    if reasons:
        return ChangePreview('SUPPRESSED', tuple(sorted(set(reasons))))
    changes = []
    with localcontext() as ctx:
        ctx.prec = 40
        for key in sorted(old):
            for metric in sorted(old[key]):
                if CATALOG[code, metric][-1] == 'DELTA':
                    changes.append((*key, metric, new[key][metric] - old[key][metric]))
    return ChangePreview('OBSERVED_CHANGE_ONLY', ('RESET_CONTINUITY_UNPROVEN',), tuple(changes))
