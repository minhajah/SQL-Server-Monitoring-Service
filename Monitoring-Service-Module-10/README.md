# Module 10 – Incremental Collection (foundation)
Version 0.10.0. Overlay Modules 01–10 in order for local tests; retain numbered repository folders. No new dependencies. No production execution.

Implemented: read-only checkpoint inspection through the existing authorized Repository session, assignment/key validation, checkpoint existence/status and rowversion validation, monotonic SQL Agent position proposal validation, and deterministic hashing of independently verified counter generation evidence. No writes or activation. The helper does not establish continuity itself. All six scheduler holds remain unchanged.

## Remaining integration requirements
- COL-04/05/13: verify per-resource reset/generation evidence; a server restart timestamp alone is insufficient. Existing ingestion accepts one epoch per batch, so conservative grouping/reset policy needs design and runtime verification.
- COL-11: stable XE event identity, file/offset checkpoint, rollover and inaccessible file handling.
- COL-12: bounded log reads and reliable rotation/generation identity.
- COL-16: parameterize the frozen collector's hardcoded zero checkpoint, detect history gaps/restores, validate proposed next position. No automatic bootstrap/reset.
- Extend repository ingestion to pass EventGeneration and invoke usp_CollectionCheckpointSave after ingestion, before SUCCESS completion, in the same explicit transaction, with expected rowversion and validated counts. PARTIAL never advances. Rollback or uncertain commit must halt and reconcile original token; no blind retry.
- Validate SQL permissions, pyodbc, datetime2(7) precision (Python datetime only supports microseconds), and live transactional behavior before enabling. Checkpoint dates are inspection-only; do not round-trip as exact positions.

Module 10 is a partial implementation, not a completed incremental execution engine. Module 21 script library remains on roadmap. No SQL files or previous modules changed.

Tests: python -m unittest discover -s tests -v (from cumulative overlay).

## WP-01 central checkpoint reconciliation update

`read_checkpoint(repository, instance_id, collector_id, code, expected_server=...)`
now requires the approved source identity as a keyword argument. It uses the
existing authorized, dedicated repository connection, verifies the collector
assignment and registered SQL Server name, and validates the returned checkpoint
ID, status, rowversion and last collection run reference. A positive run
reference is only metadata validation, not proof of the run's success. No active
reservation is permitted. Any inspection failure invalidates the session; discard
it. The read is not an atomic snapshot of the source and central repository.

`compare_agent_checkpoint(checkpoint, local_position, instance_id=...,
expected_server=...)` in `monitoring_service.incremental.state` compares an
identity-bound central checkpoint with a locally observed position. The caller
must obtain the local position from the corresponding authorized local evidence
store. It returns CENTRAL_NOT_INITIALIZED, CENTRAL_RESET, LOCAL_AHEAD,
CENTRAL_AHEAD, or POSITION_MATCH_CONTINUITY_UNPROVEN. The comparison never permits
ingestion. No reset, checkpoint save, event write, scheduler activation or SQL
schema change is introduced. Equal numeric history IDs are insufficient to prove
identical history across restore, purge or reseed.

Central atomic ingestion remains blocked. The local diagnostic Agent page retains
position, fingerprint and status for all history rows, including step rows. The
registered JH-005 through JH-009 event metrics require execution-level identity,
status, duration and local start/finish timestamps. Do not invent missing fields,
convert step rows into completed job executions, assume generation from an ID, or
advance the central checkpoint on incomplete evidence. The existing
usp_CollectionCheckpointSave requires validated metric ingestion within a
committable transaction; the existing Python repository and metric validator
also reject deferred event collectors. A complete event source-to-metric contract,
source-generation policy, transaction integration and live SQL acceptance are
needed before enabling writes. Preserve all six scheduler restrictions.

Offline validation: assembled the checksum-verified application from main (7)
plus the latest durable event evidence package and this update; Python 3.13.5,
359 runtime tests passed (six additional), application version 0.19.0, monitoring
false, zero live database connections. No SQL text or event_pages.py changed.
Windows/ODBC, repository permissions and live SQL behavior remain unverified.
