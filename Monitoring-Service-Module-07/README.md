# Module 07 – Collection Scheduler (v0.7.0)

Development increment; preserve Modules 01–06. Overlay contents of modules in numeric order into a separate test directory, then run `python -m unittest discover -s tests -v`.

## Scope

Sequential single-tick orchestration of the existing repository adapter, collector runner and metric validator. Read one due candidate from `dbo.vw_CollectionSchedule`, joining only approved connection metadata columns from `dbo.MonitoredInstances`. Prefer oldest due date, then execution priority (lower is earlier). SQL reservation is authoritative. Recheck pilot metadata after reservation, execute remote read-only collector, validate results and persist through the existing repository transaction adapter. Close dedicated connections. Fail a confirmed run on remote or validation failure; halt on uncertain repository outcomes and expose the original UUID for manual reconciliation. No automatic replay. Concurrent ticks on the same scheduler object are rejected.

## Safety and limitations

- Explicit authorization, local monitoring enabled, pilot mode enabled and production disabled are required. Only UAT/TEST/DEVELOPMENT pilot assignments using Windows authentication are selected. The existing configuration loader intentionally rejects activation, so this module is a library for simulated integration only; no live CLI or service loop is provided.
- Caller-supplied connection factories must enforce ODBC Driver 18, trusted TLS, Windows authentication, pooling disabled, fresh autocommit sessions and the applicable connection/command timeouts. A reusable real connection factory and operational activation path are not implemented here.
- COL-11/12/16 remain deferred. COL-04/05/13 are also held until reliable counter epochs/reset detection are implemented. Ten collectors are candidates for testing, not approved for production.
- Repository permissions, SQL view result contracts, race conditions with administrative changes, query cancellation, fairness under sustained load and real ODBC execution need non-production validation. Administrators must stop the scheduler before changing registration or authorization policy. Connection concurrency and continuous polling are deferred to Module 08; recovery, retry and reconciliation to Module 09. No new dependencies.
