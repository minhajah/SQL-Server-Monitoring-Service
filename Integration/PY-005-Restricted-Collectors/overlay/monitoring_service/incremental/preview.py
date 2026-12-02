"""Offline comparison of validated counter snapshots; never authorizes ingestion.
A monotonic counter is not proof that a reset did not happen between samples.
"""
from dataclasses import dataclass
from decimal import Decimal
from ..validation.metrics import validate_metrics
from ..validation.catalog import CATALOG
from .state import COUNTER_CODES, IncrementalError

@dataclass(frozen=True)
class CounterComparison:
    status: str
    decreased: tuple
    added: tuple
    missing: tuple


def compare_counters(code, previous, current, *, expected_server, max_rows=20000):
    """Compare two complete validated batches; results are diagnostic only.
    No deltas, epoch claims, checkpoint updates, or SQL connections.
    """
    if code not in COUNTER_CODES:
        raise IncrementalError('Not a restricted counter collector.')
    def snapshot(rows):
        valid = validate_metrics(code, rows, expected_server=expected_server, max_rows=max_rows)
        if any(r[10] not in ('SUCCESS','NOT APPLICABLE') for r in valid):
            raise IncrementalError('Incomplete snapshot.')
        if len({r[0] for r in valid}) != 1:
            raise IncrementalError("Mixed snapshot timestamps.")
        counters = {}
        for r in valid:
            if CATALOG[(code,r[3])][-1] != 'DELTA':
                continue
            if r[10] != 'SUCCESS' or not isinstance(r[8], Decimal) or r[8] < 0:
                raise IncrementalError('Unavailable counter observation.')
            counters[(r[5],r[6].rstrip(" "),r[3])] = r[8]
        if not counters:
            raise IncrementalError('No counter observations.')
        return valid[0][0], counters
    t0,a = snapshot(previous)
    t1,b = snapshot(current)
    if t1 <= t0:
        raise IncrementalError('Snapshots are not in chronological order.')
    decreased = tuple(sorted(k for k in a.keys() & b.keys() if b[k] < a[k]))
    added = tuple(sorted(b.keys()-a.keys()))
    missing = tuple(sorted(a.keys()-b.keys()))
    status = 'DISCONTINUITY_SUSPECTED' if decreased or added or missing else 'CONTINUITY_UNPROVEN'
    return CounterComparison(status,decreased,added,missing)
