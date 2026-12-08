# PY-005 – Restricted Collector Integration (increment 1)

Status: partial. Apply overlay after PY-004 and PY-007 in a disposable assembled application. Do not modify numbered module folders or deploy to a server. No new dependencies.

## Offline diagnostic
`monitoring_service.incremental.preview.compare_counters(code, previous, current, expected_server=...)` compares two validated 12-field collector batches for memory, storage or waits. It rejects invalid metrics, incomplete observations, mixed timestamps and non-increasing capture times. It reports decreased, added and missing resource/metric keys. `CONTINUITY_UNPROVEN` is deliberately not permission to ingest: resets may occur even when observed values increase. It does not certify that an input batch contains all resources. No SQL connection, epoch creation, delta computation, checkpoint write or runtime activation is performed.

## Remaining acceptance gates
| Collector | Required implementation and tests before enablement |
|---|---|
| COL-04 Memory | Validate per-counter reset evidence and baseline behavior across restart/reset; distinguish gauges from deltas. |
| COL-05 Storage | Track database/file identity and generation, file recreation, disappearance and sample_ms discontinuity; test reset without SQL restart. |
| COL-13 Wait statistics | Detect or operationally control independent wait-stat resets; do not treat startup tick alone as proof. |
| COL-11 Deadlocks | Bounded XE file/offset reading, rollover and gap detection, stable event identity, atomic event/checkpoint persistence. |
| COL-12 Error logs | Bounded reads, archive/rotation identity, duplicate and gap handling; test large logs without unrestricted scans. |
| COL-16 Agent history | Parameterize current hardcoded history position, validate purge/reseed/bootstrap, bounded paging and atomic checkpoint update. |

For events, validate repository rowversion and successful-run identity, commit ingestion/completion/checkpoint together, reconcile unknown outcomes before retry. For counters, validate continuity at resource level and intentionally suppress ambiguous deltas. Live non-production SQL tests and permissions are mandatory before enabling any collector. All six scheduler holds remain unchanged. No automatic resets.

## Tests
From the temporary assembled application: `python -m unittest discover -s tests -q`. Tested Python 3.13.5 Linux: 254 runtime tests passed (244 existing + 10 new). Module 20 and 21 independent suites not rerun. Windows and live SQL execution untested.

## Increment 2 – stricter counter evidence audit

`monitoring_service.incremental.continuity.audit_continuity` accepts two validated batches for one registered server. It checks complete per-resource counter metric groups, storage sample-clock and file-type changes, wait inventory count and startup tick, and observed counter decreases and resource changes. Returns `DISCONTINUITY_SUSPECTED` or `CONTINUITY_UNPROVEN`; `ingestion_allowed` is always false. Invalid or incomplete evidence raises an exception. No SQL, schema, scheduler allowlist or production configuration changes.

Memory reset generation, durable file identity, and independent wait-reset evidence remain unavailable in the existing export. Even a monotonic sample clock or startup tick cannot prove continuity. This audit is deliberately not a production delta pipeline. The next steps are source generation evidence/explicit gap policy, durable baseline persistence with atomic ingestion, and live SQL tests. All six holds remain.

Validation: assembled from main (5) with the core integration upload and updated manifest; 276 runtime unittest tests passed on Linux (7 added). No live SQL or Windows tests.

## Increment 3 – durable diagnostic baseline

`incremental.baseline.BaselineStore(path, deployment)` uses Python's standard SQLite library to retain the latest validated observation per registered instance ID and collector. Explicit `initialize()` creates a new store exclusively; `observe(instance_id, code, rows, expected_server=...)` requires an existing store, verifies deployment and server identity, validates complete evidence groups, and serializes compare-and-replace in a local transaction. First observation returns `BASELINE_INITIALIZED`. Subsequent observations return the existing continuity audit status; suspected discontinuity starts a new diagnostic baseline, never a trusted ingestion epoch. Out-of-order or invalid observations do not advance the baseline. No error text is retained.

Use only an approved, ACL-protected local directory on the inventory server; do not place the database on a network share, commit it to GitHub, or delete it to bypass review. The database contains private instance/resource identifiers and metric values. Deployment binding is caller supplied; registered assignment and filesystem ACL enforcement are not implemented in this offline component. This is a bounded latest-snapshot store, not historical audit retention, repository checkpoint storage, or atomic SQL metric ingestion. Missing resource inventory and independent reset evidence remain unresolved. No scheduler wiring, no automatic delta computation, no collector activation. Existing six holds remain.

Validation: main (6) plus the five confirmed Increment 2 files, followed by Increment 3; checksum-verified assembly and 284 runtime unittest tests passed (8 new) on Python 3.13.5 Linux. `python -m monitoring_service --check` returned READY_FOR_DEVELOPMENT, monitoring disabled, zero database connections. Windows ACL/locking, crash injection, live SQL, source generation and atomic repository ingestion remain pending.

## Increment 4 – source identity and observed-change preview

`Source-Generation-Evidence.sql` is an optional read-only diagnostic sidecar, not a change to the pinned collector SQL. Execute on an approved test instance adjacent to each sample on the same connection. Use result 1 for SourceEvidence server, capture UTC (naive UTC), startup local (naive server time), startup ticks; use result 2 as file tuples for COL-05 only. Convert GUIDs to strings or UUID objects. Missing GUIDs, metadata visibility or inventory mismatches invalidate evidence. SQL Server 2016–2019 requires appropriate VIEW SERVER STATE and metadata visibility; SQL Server 2022 may require VIEW SERVER PERFORMANCE STATE. Confirm least privilege in UAT. No permission grants are included. The sidecar is not automatically called by the runtime.

`incremental.generation.preview_changes` compares two explicit batches and source observations. It validates adjacent timestamps (30 seconds), server identity, startup and file GUID/recovery fork identity, wait startup tick and a caller-specified maximum observation gap (1–86400 seconds). It suppresses all observed changes on detected discontinuity or gap; malformed evidence raises an error. Stable metadata permits only diagnostic arithmetic differences, never rates, trustworthy interval deltas, alerting, or ingestion. Independent wait/memory resets and file counter resets can still occur without a detectable metadata change. Source evidence is caller supplied and is not persisted by BaselineStore. No scheduler, schema, manifest of pinned SQL, or allowlist changes. All six holds remain.

References: https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-master-files-transact-sql and https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-database-recovery-status-transact-sql .

Next: define a reliable interval quality policy and atomic central persistence; do not promote diagnostic differences to trusted deltas. Event collectors remain independent outstanding work.

Validation: Python 3.13.5 Linux, checksum-verified assembly, 294 runtime unittest tests passed (10 new). No live SQL or Windows tests. Baseline reconstructed from main (6) plus confirmed Increment 2 and 3 packages; live GitHub not independently verified.

## Increment 5 – COL-11 exact-file diagnostic checkpoint

The original pinned COL-11 remains unchanged and restricted. Microsoft documents that file_offset identifies a buffer containing potentially multiple events, and initial_offset skips the entire buffer. See https://learn.microsoft.com/en-us/sql/relational-databases/system-functions/sys-fn-xe-file-target-read-file-transact-sql .

`Deadlock-Exact-File-Evidence.sql` is a UAT-only diagnostic sidecar returning identity, all event types (hashes only), and final source stability. Use a client command timeout and approved resource limits; TOP limits returned rows, not physical scan work. Execute on one connection, consume every result set, require final SourceUnchanged=1, <=10000 rows, each returned FileName exactly matching the header, and no errors/truncation. Otherwise do not set complete=True. No automatic ODBC adapter is supplied. SQL 2016 compatibility and SQL 2022 permissions require live verification.

Construct FileObservation with header ServerName, FileName, StartupLocal, tuple of EventRow(FileOffset, EventName, EventDigest), and complete flag after those checks. DeadlockStore(path,deployment) requires exclusive initialize() in an ACL-protected local directory; observe(registered_instance_id, observation, expected_server=...) atomically retains buffer fingerprints and counts. Full-file replay is idempotent; same-offset multiplicity is preserved. Initial retained history is not counted as new interval events. Missing/changed buffers, nonappend offsets, restart or rollover block checkpoint advance. No raw deadlock XML or SQL text is stored. Local database contains private identifiers; never commit it.

This is incremental **local processing**, not an incremental SQL read or production ingestion. Rollover is detected and blocked, not recovered; no operator reset workflow is provided. No coverage claim even on zero newly observed events: event loss, rollover and capture gaps remain possible. A full current file may exceed the row cap; no automatic fallback. Next COL-11 work: bounded complete-buffer reads across retained file chain, reliable rollover/gap handling, source adapter, atomic central ingestion/checkpoint and live SQL tests. No scheduler or allowlist changes.

## WP-01 event collection follow-up (COL-12 and COL-16)

Agent-History-Page-Evidence.sql is an optional SSMS diagnostic for approved UAT only. Set @Anchor to a previously retained history instance_id and retain its fingerprint/status separately. Consume every result set with a client timeout. Build HistoryPage with first row as anchor, remaining rows (up to 501), highest values before/after and complete=True only if all result sets were successfully consumed. assess_history_page returns at most 500 rows and a proposed next anchor; the extra row indicates a further page. Includes step rows, not just job summaries. Do not advance a durable checkpoint based on this result alone. Missing anchors, changed high water, invalid ordering and missing tail block advancement. Identity gaps may be legitimate; concurrent purge/reseed remains unproven even with a retained anchor. No raw job messages are returned. SQL access, performance and permissions remain untested.

For COL-12, assess_log_overlap compares complete same-window ordered fingerprint observations (max 10,000 rows), preserving duplicate multiplicity. Archive inventory must contain independently established stable generation identities, not mutable sizes. Changes in startup, archive identities or prefix block the proposal. This is an offline contract, not a SQL error-log reader: xp_readerrorlog cannot enforce a physical scan bound by TOP alone, and the existing pinned collector stays restricted. Do not set complete=True for truncated or differently scoped windows. No persistent checkpoint writes or repository/scheduler integration. Both results always have coverage_verified=False and ingestion_allowed=False.

Validation: assembled main (6) plus confirmed increments 2–5 and this update; 315 runtime unittest tests passed (10 new), Python 3.13.5 Linux, application --check READY_FOR_DEVELOPMENT, monitoring disabled, zero database connections attempted. No live SQL or Windows tests. Remaining WP-01 blockers: source adapters and generation/rollover guarantees, atomic central event/checkpoint ingestion, safe counter interval semantics, scheduler integration and UAT acceptance. This package is partial, not a completed work package or production release.

## WP-01 follow-up – event result-set validation

Existing `event_pages.py` now exposes `assess_agent_result_sets` and `deadlock_result_sets` to validate the exact result contracts of the existing COL-16 and COL-11 diagnostic sidecars. Supply a tuple of `(column_names, rows)` pairs, where names, rows and individual rows are tuples, only after all SQL result sets have been consumed successfully. Missing or extra sets, unexpected columns, invalid row counts, missing headers/trailers, mixed XE files and unstable XE sources are rejected. Agent anchor and high-water checks are reused. The 501-row Agent lookahead remains diagnostic, and XE observations exceeding 10,000 rows are rejected. No raw XML or job messages are added. This is a pure Python adapter, not a live ODBC reader; callers must discard partial fetches and enforce timeouts and source authorization. COL-12 still lacks independently verified archive generation and a bounded source reader. No permission, SQL, schema, scheduler or allowlist changes; all six holds remain.

Validation: reconstructed main (6) with prior increments 2–5 and event collection update; checksum-verified assembly, 326 runtime unit tests passed (11 added) on Python 3.13.5 Linux. No SQL Server or Windows execution. Next: controlled UAT source adapters and durable central event/checkpoint transaction contract. Do not enable restricted collectors on the strength of these tests.

## WP-01 follow-up – bounded diagnostic cursor consumption

`assess_agent_cursor` and `assess_deadlock_cursor` consume an already-executed approved sidecar cursor in batches of at most 128 requested rows, enforcing exact result-set schemas, row limits and final nextset completion. Missing/extra sets, overflow, and fetch/nextset errors reject the entire response. No SQL is executed by these functions. Caller must authorize the source, configure a command timeout, and dispose of the cursor/connection on failure; driver buffering and server-side scan cost are not bounded by these Python row limits. Results remain diagnostic only. No repository checkpoint, scheduler, SQL or allowlist changes. All six holds remain.

Validation: exact uploaded main (7) plus the compatible event result validation update; checksum-verified assembly, Python compileall, 335 runtime unittest tests passed (9 additional) on Python 3.13.5 Linux; --check READY_FOR_DEVELOPMENT, monitoring disabled, zero database connections. Fake cursor tests only; actual ODBC behavior, SQL execution, Windows and source authorization remain untested. Next: controlled source execution and durable atomic checkpoint/ingestion design.
