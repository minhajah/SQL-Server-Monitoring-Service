"""Repository maintenance inspection only. No mutation or automatic retries."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from contextlib import closing
from ..repository.store import Repository

class MaintenanceError(RuntimeError):
    pass

@dataclass(frozen=True)
class Result:
    columns: tuple
    rows: tuple
    truncated: bool

# These fixed statements intentionally expose no execution flag or arbitrary SQL.
_STORAGE = 'SELECT SchemaName, TableName, TableRows, ReservedSpaceMB, UsedSpaceMB, CaptureDateUTC FROM dbo.vw_RepositoryHealth ORDER BY ReservedSpaceMB DESC, SchemaName, TableName;'
_RETENTION = 'EXEC dbo.usp_DataRetentionPreview;'
_AGGREGATION = 'EXEC dbo.usp_AggregateHourlyMetrics @HourStartUTC=?, @AllowAggregation=0;'
_HISTORY = 'EXEC dbo.usp_DataRetentionSummary @LookbackDays=?;'
_HISTORY_SAFE = ('RetentionRunID','StartDateUTC','EndDateUTC','RunStatus','CompletedBatches','TotalRowsDeleted','DurationMilliseconds','ErrorNumber')

def _read(connection, expected_server, authorized, statement, parameters, expected, cap=1000, history=False):
    if authorized is not True:
        raise MaintenanceError('Explicit maintenance inspection authorization required.')
    try:
        repo=Repository(connection, expected_server=expected_server, authorized=True)
        with closing(repo._cursor()) as c:
            c.execute('SET LOCK_TIMEOUT 5000; SET DEADLOCK_PRIORITY LOW;')
            c.execute(statement,*parameters)
            results=[]
            while True:
                if c.description is not None:
                    if len(results)>=len(expected): raise MaintenanceError('Unexpected result set.')
                    columns=tuple(d[0] for d in c.description)
                    required=expected[len(results)]
                    if len(set(columns))!=len(columns) or not set(required).issubset(columns):
                        raise MaintenanceError('Unexpected result columns.')
                    rows=c.fetchmany(cap+1)
                    if history and not results:
                        indexes=tuple(columns.index(k) for k in _HISTORY_SAFE)
                        rows=[tuple(r[i] for i in indexes) for r in rows]
                        columns=_HISTORY_SAFE
                    results.append(Result(columns,tuple(tuple(r) for r in rows[:cap]),len(rows)>cap))
                if not c.nextset(): break
            if len(results)!=len(expected): raise MaintenanceError('Missing result set.')
            return tuple(results)
    except Exception:
        raise MaintenanceError('Repository inspection failed; discard session. No retry attempted.') from None

def storage(connection, *, expected_server, authorized=False):
    return _read(connection,expected_server,authorized,_STORAGE,(),(('TableName','TableRows','ReservedSpaceMB','UsedSpaceMB'),))[0]

def retention_preview(connection, *, expected_server, authorized=False):
    """Age-eligible counts, not guaranteed deletions. May scan large tables."""
    return _read(connection,expected_server,authorized,_RETENTION,(),(('DataCategory','RetentionDays','CutoffDateUTC','AgeEligibleRows'),('SettingKey','SettingValue','Description')))

def aggregation_preview(connection, *, expected_server, hour, authorized=False):
    if (not isinstance(hour,datetime) or hour.utcoffset()!=timedelta(0) or hour.minute or hour.second or hour.microsecond or hour>datetime.now(timezone.utc)-timedelta(minutes=75)):
        raise ValueError('Specify a UTC hour closed for at least 15 minutes.')
    result=_read(connection,expected_server,authorized,_AGGREGATION,(hour.replace(tzinfo=None),),(('HourStartUTC','HourEndUTC','EligibleHistoricalRows','ExecutionStatus'),))[0]
    if len(result.rows)!=1 or result.rows[0][result.columns.index('ExecutionStatus')]!='PREVIEW ONLY':
        raise MaintenanceError('Unexpected aggregation preview outcome; discard session.')
    return result

def retention_history(connection, *, expected_server, authorized=False, lookback_days=30):
    if type(lookback_days) is not int or not 1<=lookback_days<=365:
        raise ValueError('Lookback must be 1–365 days.')
    return _read(connection,expected_server,authorized,_HISTORY,(lookback_days,),(_HISTORY_SAFE,('RetentionExecutions','SuccessfulExecutions','FailedExecutions'),('ProtectedObject','ProtectedRows')),history=True)
