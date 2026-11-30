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
