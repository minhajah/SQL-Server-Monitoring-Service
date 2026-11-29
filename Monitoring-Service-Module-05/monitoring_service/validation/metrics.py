"""Fail-closed validation of Module 04 tuples; no database calls or persistence."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
from .catalog import CATALOG
from ..collectors.runner import PINNED, DEFERRED

STATUSES = frozenset({"SUCCESS", "UNKNOWN", "FAILED", "STALE", "NOT APPLICABLE"})
LIMIT = Decimal("1e24")

class ValidationError(ValueError):
    """Safe diagnostic containing no raw observation values."""


def _utc(value):
    if not isinstance(value, datetime):
        raise ValidationError("Expected datetime UTC.")
    if value.tzinfo is not None:
        if value.utcoffset() != timedelta(0):
            raise ValidationError("Non-UTC timestamp.")
        value = value.replace(tzinfo=None)
    return value


def _text(value, limit, *, ascii_only=False, nullable=False):
    if value is None and nullable:
        return None
    if not isinstance(value, str) or (not nullable and not value.strip()) or "\x00" in value:
        raise ValidationError("Invalid text field.")
    try:
        size = len(value.encode("ascii")) if ascii_only else len(value.encode("utf-16-le")) // 2
    except UnicodeError:
        raise ValidationError("Unsupported text encoding.") from None
    if size > limit:
        raise ValidationError("Text field exceeds SQL limit.")
    return value


def _decimal(value):
    if value is None:
        return None
    if type(value) is int:
        value = Decimal(value)
    if not isinstance(value, Decimal) or not value.is_finite() or value.copy_abs() >= LIMIT:
        raise ValidationError("Invalid DECIMAL(28,4) value.")
    with localcontext() as ctx:
        ctx.prec = 32
        rounded = value.quantize(Decimal("0.0001"))
    if rounded != value:
        raise ValidationError("Metric precision exceeds four decimal places.")
    return rounded


def validate_metrics(code, rows, *, expected_server, now_utc=None, max_rows=10000):
    """Return validated immutable 12-field tuples ready for later TVP binding.

    Naive SQL datetime2 values are UTC by the collector contract. All-or-nothing
    validation; no health threshold classification or checkpoint decisions here.
    The repository still must enforce its own active catalog and time policy.
    """
    if not isinstance(code, str) or code not in PINNED or code in DEFERRED:
        raise ValidationError("Collector unavailable or deferred.")
    _text(expected_server, 128)
    if expected_server.upper().startswith("REPLACE_"):
        raise ValidationError("Approved server identity required.")
    if type(max_rows) is not int or not 1 <= max_rows <= 20000:
        raise ValidationError("Invalid row limit.")
    now = _utc(now_utc if now_utc is not None else datetime.now(timezone.utc))
    if not isinstance(rows, (list, tuple)) or not 1 <= len(rows) <= max_rows:
        raise ValidationError("Empty or oversized collector result.")
    validated, seen = [], set()
    for index, row in enumerate(rows, 1):
        try:
            if not isinstance(row, (list, tuple)) or len(row) != 12:
                raise ValidationError("Unexpected row shape.")
            dt, server, module, mid, cat, rt, rn, name, value, unit, status, error = row
            dt = _utc(dt)
            if dt.microsecond % 1000 or dt - now > timedelta(minutes=5):
                raise ValidationError("Invalid capture timestamp precision or future skew.")
            _text(server,128); _text(module,10,ascii_only=True)
            if server.casefold() != expected_server.casefold() or module != "26":
                raise ValidationError("Server or module mismatch.")
            for field, length in ((mid,30),(cat,50),(rt,30),(name,100),(unit,30),(status,20)):
                _text(field,length,ascii_only=True)
            _text(rn,256); _text(error,2048,nullable=True)
            definition = CATALOG.get((code,mid))
            if definition is None:
                raise ValidationError("Metric not registered for collector.")
            canonical_name, category, resource_type, default_unit, behavior, policy = definition
            if (cat,rt) != (category,resource_type):
                raise ValidationError("Metric category or resource type mismatch.")
            if unit != default_unit and not (code == "COL-14" and mid == "TMP-012" and default_unit == "MB" and unit == "Percent"):
                raise ValidationError("Metric unit mismatch.")
            # SQL ingestion uses the registered name, not the incoming label. Preserve
            # the input label for diagnostics; do not falsely reject alternate labels.
            if status not in STATUSES:
                raise ValidationError("Unknown collection status.")
            value = _decimal(value)
            if status == "SUCCESS" and (value is None or (policy == "DELTA" and value < 0)):
                raise ValidationError("Invalid successful metric value.")
            key = (rt,rn.rstrip(" "),mid)
            if key in seen:
                raise ValidationError("Duplicate resource metric.")
            seen.add(key)
            validated.append((dt,server,module,mid,cat,rt,rn,name,value,unit,status,error))
        except ValidationError as exc:
            raise ValidationError(f"Row {index}: {exc}") from None
    return tuple(validated)
