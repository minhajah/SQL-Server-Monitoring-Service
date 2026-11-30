"""Offline, read-only dashboard over existing reporting and health snapshots."""
from html import escape
from ..reporting.html import Report, SECTIONS, _table
from ..health.status import LocalHealth, RepositoryHealth
from ..alerts.rules import AlertEvent


def _safe(value):
    return escape('UNKNOWN' if value is None else str(value), quote=True)


def render_dashboard(report, *, local=None, repository=None, events=(), instance_id=None,
                     collector=None):
    """Render supplied snapshots only. No SQL, files, network or execution controls.
    Events are transitions, not a complete list of active alerts.
    """
    if not isinstance(report, Report) or report.mode not in ('CONSOLIDATED','STANDALONE','ALWAYS ON') or report.period:
        raise ValueError('Daily snapshot required.')
    if instance_id is not None and (type(instance_id) is not int or instance_id<1):
        raise ValueError('Invalid instance filter.')
    if collector is not None and collector not in SECTIONS:
        raise ValueError('Invalid collector filter.')
    if local is not None and not isinstance(local,LocalHealth):
        raise ValueError('Invalid local health snapshot.')
    if repository is not None and not isinstance(repository,RepositoryHealth):
        raise ValueError('Invalid repository health snapshot.')
    if len(report.overview)>1000 or len(report.rows)>20000:
        raise ValueError('Snapshot exceeds dashboard limits.')
    events=tuple(events)
    if len(events)>1000 or any(not isinstance(e,AlertEvent) for e in events):
        raise ValueError('Invalid or excessive alert events.')
    overview=tuple(r for r in report.overview if instance_id is None or r[0]==instance_id)
    rows=tuple(r for r in report.rows if (instance_id is None or r[0]==instance_id) and (collector is None or r[1]==collector))
    parts=['<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'"><title>SQL Server Monitoring Dashboard</title><style>body{font:15px Arial,sans-serif;background:#eef2f7;color:#172b42;margin:0}header{background:#1c478b;color:white;padding:24px}main{max-width:1400px;margin:auto;padding:20px}nav,section{background:white;padding:16px;margin-bottom:16px;border:1px solid #d6e0eb;border-radius:8px;overflow:auto}a{color:#1c478b;margin-right:16px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}.cards div{background:#f2f6fb;padding:16px;border-radius:6px}.cards strong{display:block;font-size:26px}.notice{color:#9b321a;font-weight:bold}td{vertical-align:top}h2{margin-top:0}</style></head><body><header><h1>SQL Server Monitoring Dashboard</h1><p>Offline snapshot | Read-only</p></header><main>']
    parts.append('<nav><a href="#inventory">Inventory</a><a href="#metrics">Metrics</a><a href="#service">Service health</a><a href="#alerts">Alert events</a><a href="#library">Script library</a></nav>')
    parts.append('<p>Snapshot UTC: '+_safe(report.generated.isoformat())+' | Instance filter: '+_safe(instance_id if instance_id is not None else 'All')+' | Collector: '+_safe(collector or 'All')+'</p>')
    parts.append('<p>Collection coverage is not server health. Missing and stale readings are not healthy. This page does not refresh automatically.</p>')
    if report.truncated: parts.append('<p class="notice">TRUNCATED: source snapshot incomplete; counts are not fleet totals.</p>')
    parts.append('<section id="inventory"><h2>Instance inventory and coverage</h2><div class="cards">')
    for title,value in [('Instances shown',len(overview)),('Current coverage',sum(r[-1]=='CURRENT COVERAGE' for r in overview)),('Other coverage',sum(r[-1]!='CURRENT COVERAGE' for r in overview)),('Metric rows shown',len(rows))]:
        parts.append('<div>'+_safe(title)+'<strong>'+_safe(value)+'</strong></div>')
    parts.append('</div>'+_table(('ID','Instance','Environment','Assigned','Current','Issues','Stale','Disabled','Last success UTC','Coverage'),overview)+'</section>')
    parts.append('<section id="metrics"><h2>Database and performance metrics</h2>')
    for code,title in SECTIONS.items():
        if collector is not None and collector!=code: continue
        subset=tuple((*r[:7],r[7] if r[9]=='SUCCESS' and r[10]=='CURRENT' else None,*r[8:]) for r in rows if r[1]==code)
        parts.append('<h3>'+_safe(title)+'</h3>'+_table(('Instance','Collector','Metric ID','Metric','Resource type','Resource','Captured UTC','Value','Unit','Status','Freshness'),subset))
    parts.append('</section><section id="service"><h2>Monitoring service health (unfiltered)</h2>')
    if local is None: parts.append('<p>Local health not supplied.</p>')
    else: parts.append(_table(('Indicator','Value'),(('Monitor uptime seconds',local.uptime_seconds),('Heartbeat',local.heartbeat_status),('Heartbeat age seconds',local.heartbeat_age_seconds),('Process CPU seconds',local.process_cpu_seconds),('Log volume free bytes',local.disk_free_bytes),('Disk status',local.disk_status),('Active connections',local.active_connections),('Peak connections',local.peak_connections),('Connection limit',local.connection_limit))))
    if repository is None: parts.append('<p>Repository health not supplied.</p>')
    else: parts.append(_table(('Coverage status','Assignments'),repository.status_counts)+_table(('Latest run status','Assignments'),repository.last_run_counts))
    parts.append('</section><section id="alerts"><h2>Recent alert transitions (unfiltered)</h2><p>Supplied events only; not an active-alert inventory.</p>')
    parts.append(_table(('Server / collector / metric / resource','Severity','Transition','Observed UTC'),tuple((' / '.join(e.key),e.severity,e.transition,e.observed_at) for e in events)))
    parts.append('</section><section id="library"><h2>SQL Script Library</h2><p>Planned Module 21. No script execution is available.</p></section><section><h2>Reports and logs</h2><p>Generate HTML reports using Module 15. Structured application logs remain in Module 11; log browsing is not yet integrated.</p></section></main></body></html>')
    return ''.join(parts)
