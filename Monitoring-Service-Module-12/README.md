# Module 12 – Health Monitoring

Version 0.12.0. Incremental overlay on Modules 01–11; keep previous folders unchanged.

## Scope
- `HealthMonitor(log_directory)` tracks monitor-object uptime, explicit heartbeat age, process CPU time since construction, free bytes on the log volume, and caller-supplied connection budget counts (`PilotPoller.budget.counts`). Defaults: 120-second heartbeat warning, 1 GiB disk warning, two sessions. Missing log directory reports UNKNOWN, never healthy.
- Call `heartbeat()` after a completed polling tick, including IDLE. Call `snapshot(connection_counts=poller.budget.counts)` to obtain an immutable result. Do not treat heartbeat freshness as proof of successful collection.
- `inspect_repository(connection, expected_server=..., authorized=True)` uses the existing repository identity guard and `dbo.vw_CollectionHealth` to summarize assignment freshness and latest run statuses. It uses a dedicated autocommit session with SELECT on the view (existing collector/reporting roles). Acquire within the existing connection budget; caller closes/discards the session. Execute only when explicitly authorized, preferably between ticks. No new database objects or permissions. SQL lock timeout 5 seconds; caller configures command timeout. A failure raises sanitized HealthError, not a healthy result. Empty assignments are not evidence of health.
- The counts include disabled/paused assignments, as identified by the SQL view. Latest-run counts are not historical success rates. CPU seconds are not CPU utilization. No raw SQL errors, credentials or instance names in returned health objects.

## Deferred
Automatic heartbeat wiring, durable heartbeat and external watchdog, Windows process memory and CPU utilization, historical success rates, per-metric freshness, repository schema/capacity assessment, aggregate alert classification and dashboard integration. No automatic polling or SQL connections are introduced. All six restricted collectors remain blocked; Module 10 remains partial. Existing activation guards unchanged.

## Testing
Overlay module folders in numeric order into a temporary directory and run `python -m unittest discover -s tests -q`. 153 tests passed (141 previous + 12 new) on Linux Python 3.13.5. Repository health tests mock the adapter; live SQL Server, Windows Python 3.12, permission and load tests remain pending. No production connections performed.

Next: Module 13 – Alert Management. Module 21 – SQL Script Library remains planned.
