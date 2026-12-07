"""Strict offline evidence audit. Never computes or authorizes persisted deltas."""
from dataclasses import dataclass
from decimal import Decimal
from .preview import compare_counters
from .state import IncrementalError
from ..validation.metrics import validate_metrics

REQUIRED = {
    'COL-04': {'MEM-018', 'MEM-019'},
    'COL-05': {'STG-008', 'STG-009', 'STG-010', 'STG-011', 'STG-012', 'STG-013', 'STG-016', 'STG-017'},
    'COL-13': {'WAI-001', 'WAI-002', 'WAI-003', 'WAI-004'},
}

@dataclass(frozen=True)
class ContinuityAudit:
    status: str
    reasons: tuple[str, ...]
    ingestion_allowed: bool = False


def audit_continuity(code, previous, current, *, expected_server, max_rows=20000):
    """Inspect complete metric groups and available reset signals; no epoch claims.

    Even unchanged metadata and monotonic counters cannot prove no intervening reset.
    Resource names in the existing export are not durable file generation identifiers.
    """
    if code not in REQUIRED:
        raise IncrementalError('Unsupported counter collector.')
    a = validate_metrics(code, previous, expected_server=expected_server, max_rows=max_rows)
    b = validate_metrics(code, current, expected_server=expected_server, max_rows=max_rows)
    comparison = compare_counters(code, a, b, expected_server=expected_server, max_rows=max_rows)
    def extract(rows):
        groups = {}
        startup = []
        counts = []
        for r in rows:
            metric = r[3]
            if metric not in REQUIRED[code] and metric not in {'WAI-010', 'WAI-006'}:
                continue
            if r[10] != 'SUCCESS' or not isinstance(r[8], Decimal) or r[8] < 0:
                raise IncrementalError('Required evidence unavailable.')
            if metric == 'WAI-010':
                startup.append(r[8]); continue
            if metric == 'WAI-006':
                counts.append(r[8]); continue
            key = (r[5], r[6].rstrip(' '))
            groups.setdefault(key, {})[metric] = r[8]
        if not groups or any(set(v) != REQUIRED[code] for v in groups.values()):
            raise IncrementalError('Incomplete resource metric group.')
        if code == 'COL-04' and len(groups) != 1:
            raise IncrementalError('Ambiguous memory instance identity.')
        if code == 'COL-13' and (len(startup) != 1 or len(counts) != 1 or counts[0] != len(groups)):
            raise IncrementalError('Wait inventory or startup evidence incomplete.')
        return groups, startup
    old, old_start = extract(a)
    new, new_start = extract(b)
    reasons = []
    if comparison.decreased: reasons.append('COUNTER_DECREASE')
    if comparison.added or comparison.missing: reasons.append('RESOURCE_SET_CHANGED')
    if code == 'COL-05':
        for key in old.keys() & new.keys():
            if new[key]['STG-016'] <= old[key]['STG-016']:
                reasons.append('FILE_SAMPLE_CLOCK_NOT_ADVANCING')
            if new[key]['STG-017'] != old[key]['STG-017']:
                reasons.append('FILE_TYPE_CHANGED')
    if code == 'COL-13' and old_start != new_start:
        reasons.append('STARTUP_TICK_CHANGED')
    return ContinuityAudit('DISCONTINUITY_SUSPECTED' if reasons else 'CONTINUITY_UNPROVEN', tuple(sorted(set(reasons))))
