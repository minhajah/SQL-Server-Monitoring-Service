# Module 15 – HTML Reporting

Version 0.15.0. Overlay this module on the assembled Modules 01–14. Do not rename or replace prior module folders. Standard library only; existing pyodbc connection layer required for live repository reads.

## Usage (after authorized non-production integration)

Use a dedicated, autocommit reporting connection within the connection budget, verified against the expected physical SQL Server and DBA_Monitoring database. Caller owns and closes the connection. Use the existing MonitoringReportingRole with approved membership; no new SQL objects or grants are created.

```python
from monitoring_service.reporting import read_daily, read_history, render
# connection and expected_server supplied by authorized caller
report = read_daily(connection, expected_server=expected_server,
                    authorized=True, mode='CONSOLIDATED')
html = render(report)
# Write or distribute only through an approved destination.
```

Standalone and Always On modes require an explicit instance_id. They label a single-instance report, not topology discovery. Always On reporting must include each replica via consolidated mode or individual reports. A primary role is not evidence of health. Daily output is latest observations, not a full 24-hour event report. Coverage status is not operational health. Stale/failed data values are suppressed; missing rows remain unknown. Report SQL queries are parameterized, bounded and use existing views. Separate reads can observe different times; no atomic cross-view snapshot is claimed. The caller must supply a command timeout. Row limits default to 10,000 metrics / 1,000 instances and truncation is visibly flagged.

Weekly/monthly functions read closed-hour aggregate details with explicit UTC hour-aligned windows (up to 7/31 days). Missing aggregates do not mean zero; completeness and trend rollups are not established. No historical retention or aggregation is triggered.

## Coverage and limitations

Instance coverage, database status, CPU, memory, storage, backup, AG, Agent, blocking, transaction log, deadlock, error log, waits, TempDB and query sections use the existing collector catalog and latest-metrics view. Services details, user/system file usage split, complete OS disk coverage, exact last-24-hour failed job and error events, full backup SLA assessment, per-AG consolidated summaries, recommendations, alert summary and historical performance/capacity trends require further integration. The six restricted collectors remain restricted. Module 14 SMTP only sends alert text; HTML delivery, scheduling and persistent delivery status are pending. Report contains operational names; keep private. HTML escaped, no scripts, no external resources. No source from the privately shared procedures is redistributed.

## Tests

Run `python -m unittest discover -s tests` from the assembled tree. 193 tests passed on Python 3.13.5 Linux (12 new); mocked connections only. SQL query execution, permissions, Windows Python 3.12, row counts under load, report rendering in mail clients and actual SMTP remain pending. No live SQL or SMTP operations performed.
