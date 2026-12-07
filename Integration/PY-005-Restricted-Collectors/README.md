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
