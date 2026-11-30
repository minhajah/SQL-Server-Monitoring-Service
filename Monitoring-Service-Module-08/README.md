# Module 08 – Concurrency Management

Version 0.8.0. Additive increment; preserve Modules 01–07. Overlay modules in numerical order into a separate integration directory, not into the existing GitHub folders.

## Scope
The Module 02 configuration caps total application-owned connections at two. Module 07 retains its central connection while executing a remote collector, so one worker consumes both slots. This increment deliberately provides bounded sequential polling rather than parallel SQL workers. A single connection configuration cannot run this workflow and is rejected before connecting. The budget is local to one poller, not a distributed connection limiter. SQL reservation remains authoritative for per-instance and central scheduling limits. No automatic startup, no production/DR activation, no retries, no changes to SQL scripts. The six existing collector holds remain in effect. A real connection factory must return a fresh dedicated encrypted connection or clean up internally on failure; pooling must be assessed separately.

Import `PilotPoller` from `monitoring_service.scheduler.polling`. Supply the same approved factories and settings as Module 07, explicitly authorize, and use `run(max_ticks=1)` for a bounded test. `stop()` interrupts idle waits and prevents subsequent ticks; it does not forcibly interrupt an active SQL operation. Exceptions stop polling; reconcile unknown run tokens before resuming. The configuration loader still rejects monitoring activation; this is a library/test contract, not an operational command. Parallel execution requires a later approved change to the connection lifecycle, configuration cap, due discovery and cross-worker reconciliation.

## Tests
From the merged integration directory: `python -m unittest discover -s tests -v`. Mock tests only; Windows/Python 3.12, ODBC, live SQL and shutdown latency require non-production testing.

## Roadmap addition: Module 21 – SQL Script Library (proposed)
Maintain a searchable offline catalog of approved scripts from the DBA Toolkit, Production Optimization and Monitoring Service repositories. Keep source paths, versions/checksums, categories, descriptions, prerequisites, permissions, supported versions and execution-risk labels. Initial scope is view/search/copy/export for SSMS, not arbitrary SQL execution. Separate reference scripts from checksum-pinned automated collectors; do not publish third-party or organization-specific scripts without authorization. Integrate navigation with Module 16 and offline packaging with Module 19. No existing module numbers change. This is a requirement, not an implemented library.
