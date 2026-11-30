"""Bounded, read-only reporting against existing repository views."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from contextlib import closing
from html import escape
from ..repository.store import Repository

class ReportError(RuntimeError):
    pass

SECTIONS = {
    'COL-01':'Instance health', 'COL-02':'Database status', 'COL-03':'CPU',
    'COL-04':'Memory', 'COL-05':'Storage', 'COL-06':'Backup',
    'COL-07':'Always On / HA', 'COL-08':'SQL Agent', 'COL-09':'Blocking',
    'COL-10':'Transaction log', 'COL-11':'Deadlocks', 'COL-12':'Error log',
    'COL-13':'Wait statistics', 'COL-14':'TempDB', 'COL-15':'Query performance',
    'COL-16':'SQL Agent history',
}
OVERVIEW = '''SELECT TOP (?) InstanceID, InstanceName, Environment,
AssignedCollectors, CurrentCollectors, IssueCollectors, StaleCollectors,
DisabledCollectors, LastSuccessfulCollectionUTC, MonitoringCoverageStatus
FROM dbo.vw_InstanceOverview'''
METRICS = '''SELECT TOP (?) InstanceID, CollectorCode, MetricID, MetricName,
ResourceType, ResourceName, CaptureDateUTC, MetricValue, MetricUnit,
CollectionStatus, DataFreshnessStatus FROM dbo.vw_LatestMetrics'''
HISTORY = '''SELECT TOP (?) InstanceID, CollectorCode, MetricID, ResourceName,
HourStartUTC, AggregationType, SampleCount, MinimumValue, MaximumValue,
AverageValue, TotalIntervalDelta, ReportingMetricUnit
FROM dbo.vw_HourlyPerformance WHERE HourStartUTC >= ? AND HourEndUTC <= ?'''
@dataclass(frozen=True)
class Report:
    mode: str
    generated: datetime
    overview: tuple
    rows: tuple
    truncated: bool
    period: tuple = ()


def _read(connection, expected_server, authorized, queries):
    if authorized is not True:
        raise ReportError('Explicit reporting authorization required.')
    try:
        repo = Repository(connection, expected_server=expected_server, authorized=True)
        with closing(repo._cursor()) as cur:
            cur.execute('SET LOCK_TIMEOUT 5000; SET DEADLOCK_PRIORITY LOW;')
            output=[]
            for sql, params, cap in queries:
                cur.execute(sql, *params)
                rows=tuple(tuple(r) for r in cur.fetchmany(cap+1))
                output.append((rows[:cap], len(rows)>cap))
            return output
    except Exception:
        raise ReportError('Repository report read failed; discard session.') from None


def _limit(value, maximum):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError('Invalid report row limit.')


def read_daily(connection, *, expected_server, authorized=False, mode='CONSOLIDATED', instance_id=None, max_rows=10000):
    """Daily latest snapshot, not a 24-hour event history. Caller owns session.
    Mode is an operator-selected report label, not topology autodetection.
    Include HA data in every mode; never infer healthy from replica role.
    """
    _limit(max_rows, 20000)
    if mode not in ('STANDALONE','ALWAYS ON','CONSOLIDATED'):
        raise ValueError('Invalid daily report mode.')
    if mode=='CONSOLIDATED':
        if instance_id is not None: raise ValueError('Consolidated scope takes no instance ID.')
        where=''; args=()
    else:
        if type(instance_id) is not int or not 1<=instance_id<=2147483647:
            raise ValueError('Instance ID required.')
        where=' WHERE InstanceID = ?'; args=(instance_id,)
    (overview, a),(rows,b)=_read(connection,expected_server,authorized,[
        (OVERVIEW+where+' ORDER BY InstanceID', (1001,*args),1000),
        (METRICS+where+' ORDER BY InstanceID, CollectorCode, MetricDefinitionID, ResourceID',(max_rows+1,*args),max_rows)])
    return Report(mode,datetime.now(timezone.utc),overview,rows,a or b)


def read_history(connection, *, expected_server, start, end, authorized=False, mode='WEEKLY', max_rows=10000):
    """Closed hourly aggregate detail only; no inferred completeness or rollups."""
    _limit(max_rows,20000)
    days={'WEEKLY':7,'MONTHLY':31}.get(mode)
    if (days is None or any(not isinstance(t,datetime) or t.utcoffset()!=timedelta(0) for t in (start,end))
        or not timedelta(0)<end-start<=timedelta(days=days) or end>datetime.now(timezone.utc)
        or any(t.minute or t.second or t.microsecond for t in (start,end))):
        raise ValueError('Invalid closed-hour UTC reporting window.')
    [(rows, truncated)]=_read(connection,expected_server,authorized,[(HISTORY+' ORDER BY HourStartUTC, InstanceID, CollectorCode, MetricID, ResourceID, MetricUnit, AggregationType',
        (max_rows+1,start.replace(tzinfo=None),end.replace(tzinfo=None)),max_rows)])
    return Report(mode,datetime.now(timezone.utc),(),rows,truncated,(start,end))


def _cell(value):
    return escape('UNKNOWN' if value is None else str(value),quote=True)


def _table(headers, rows):
    if not rows: return '<p>No rows available. Coverage not established.</p>'
    return ('<table style="border-collapse:collapse;width:100%;font-size:13px"><thead><tr>'+''.join(
        '<th style="background:#1C478B;color:white;border:1px solid #ccc;padding:6px;text-align:left">'+_cell(h)+'</th>' for h in headers)+
        '</tr></thead><tbody>'+''.join('<tr>'+''.join('<td style="border:1px solid #ccc;padding:6px;overflow-wrap:anywhere">'+_cell(c)+'</td>' for c in row)+'</tr>' for row in rows)+'</tbody></table>')


def render(report):
    """Self-contained HTML; no file/network operations or external resources."""
    if not isinstance(report,Report): raise ValueError('Report required.')
    parts=['<!doctype html><html><head><meta charset="utf-8"><title>SQL Server health report</title></head><body style="font-family:Arial,sans-serif;color:#222">',
        '<h1 style="background:#1C478B;color:white;padding:15px">SQL Server '+_cell(report.mode)+' report</h1>',
        '<p>Generated UTC: '+_cell(report.generated.isoformat())+'</p>']
    if report.truncated: parts.append('<p style="color:#a12622;font-weight:bold">TRUNCATED — row limit reached; report is incomplete.</p>')
    if report.period:
        parts.append('<p>Hourly aggregate window (UTC): '+_cell(report.period[0])+' to '+_cell(report.period[1])+' (end exclusive). Missing hours are not zero; completeness not established.</p>')
        parts.append(_table(('Instance ID','Collector','Metric','Resource','Hour UTC','Type','Samples','Min','Max','Average','Delta total','Unit'),report.rows))
    else:
        parts.append('<p>Latest collected snapshot, not a 24-hour event report. Collection coverage is not database health. Topology label is operator-selected. Stale or missing data is not healthy.</p><h2>Instance coverage</h2>')
        parts.append(_table(('ID','Instance','Environment','Assigned','Current','Issues','Stale','Disabled','Last success UTC','Coverage'),report.overview))
        parts.append('<h2>Priority coverage findings</h2>')
        findings=tuple((r[0],r[1],r[-1]) for r in report.overview if r[-1]!='CURRENT COVERAGE')
        parts.append(_table(('ID','Instance','Coverage'),findings) if findings else '<p>No coverage findings returned; this does not establish healthy servers.</p>')
        for code,title in SECTIONS.items():
            parts.append('<h2>'+_cell(title)+'</h2>')
            rows=tuple((*r[:7],r[7] if r[9]=='SUCCESS' and r[10]=='CURRENT' else None,*r[8:]) for r in report.rows if r[1]==code)
            parts.append(_table(('Instance ID','Collector','Metric ID','Metric','Resource type','Resource','Capture UTC','Value','Unit','Collection status','Freshness'),rows))
    parts.append('<p>SQL Server Monitoring Service | Read-only repository report</p></body></html>')
    return ''.join(parts)
