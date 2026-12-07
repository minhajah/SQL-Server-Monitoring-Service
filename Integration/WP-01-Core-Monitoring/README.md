# Work Package 01 – Core Monitoring Integration

**Status: partial implementation; not a production release.** This cumulative integration package preserves all 21 numbered modules. It includes the original PY-004, PY-007 and PY-005 overlays unchanged, plus this work package. The runtime version remains `0.19.0`. No SQL scripts or repository schema are changed.

## Build and offline verification

From the root of the corrected repository (Modules 01–21), copy the four folders from the ZIP's `Integration/` into the existing `Integration/` directory. Do not replace unrelated files. If a previous overlay has local modifications, compare it before copying. The builder uses the Module 19 pinned baseline and checks the inventory and SHA-256 of every overlay file. Review all source and manifests before trusting them; these checksums are not signatures.

```powershell
python Integration/WP-01-Core-Monitoring/assemble_core.py . ../Monitoring-Core-Development
cd ../Monitoring-Core-Development
python -m unittest discover -s tests -q
python -m monitoring_service --check
python -m monitoring_service.integration.pilot --help
```

No SQL or SMTP connections are needed for these commands. The standard configuration loader still refuses activation. The separate pilot CLI requires explicit non-production authorization, one registered UAT/TEST/DEVELOPMENT target and Windows Python 3.13 x64 for live operations. Do not run the pilot on any server until infrastructure approval, TLS validation, SQL permissions, ACLs and resource checks are completed.

## New core integration

- Approved target ID is included in scheduling discovery before reservation; endpoint and SQL identity must match, then assignment is rechecked after reservation.
- The pilot composes the existing secure connection factories, scheduler, two-session budget, supervisor, persistent recovery, logging and lifecycle host. One worker; 1–1000 ticks per explicitly authorized foreground invocation. It does not register a Windows service.
- The bound journal stores repository endpoint and expected server plus approved target ID, server and endpoint. It requires fresh initialization; do not migrate or delete an existing recovery journal to bypass unresolved records. The OS lease serializes operations using the same protected journal path; one approved journal per deployment is required. It does not enforce fleet-wide ownership. Windows filesystem lock behavior is untested.
- `init`, `inspect`, `run`, `reconcile` and `ack-failures` are separate commands. Keep credentials and incident-sensitive details out of operator reason fields. SQL reconciliation reads the original run token; terminal status can be recorded locally by an authorized operator. `RUNNING` or `NOT FOUND` remains blocked. Pre-token local resolution requires explicit operator review. Failure threshold acknowledgment is audited and retains previous tick history. No automatic SQL retry, deletion, cancellation or recovery reset.
- All 16 collector hashes are checked before the pilot. Only ten are eligible. No production or DR activation.

## Outstanding work / acceptance criteria

| Finding | Status | Required acceptance evidence |
|---|---|---|
| PY-004 | Partial | Live Windows/ODBC and SQL pilot, multi-target runtime and approved production policy; separate permissions and resource validation. |
| PY-005 | Partial | Enable all six remaining collectors only after revised collector/repository contracts and SQL tests. |
| PY-006 | Partial | One worker and two-session cap composed and mocked; benchmark 25-instance workload, fairness, resource ceilings and scheduling under real load. |
| PY-007 | Partial | Bound journal, operator audit and read-only reconciliation added; test Windows locking/ACL, actual SQL crash/commit failures, retention, recovery from SQL RUNNING/missing tokens and repository identity after restore. |

| Restricted collector | Blocker identified from actual source |
|---|---|
| COL-04 Memory | Performance-counter DELTA fields need generation/reset evidence. |
| COL-05 Storage | Virtual file stats can reset for individual files; server-start epoch alone is insufficient. |
| COL-11 Deadlocks | Existing script deliberately defers event collection; implement file/offset checkpoint and rollover contract. |
| COL-12 Error log | Existing script reads error log via xp_readerrorlog; bound source scan and establish rollover/position continuity before activation. |
| COL-13 Wait stats | Wait counters can be cleared independently of SQL startup. Offline comparison cannot prove continuity. |
| COL-16 Agent history | Last-processed ID must be supplied from the durable checkpoint; verify history generation and commit checkpoint and event ingestion atomically. |

Do not lift restrictions by simply editing the allowlist or passing an invented epoch. No automatic mutation of monitored instances. The full v1.0.0 remains the single release target; this is an intermediate development artifact, not a separate release.

## Test evidence

Python 3.13.5 on Linux: 269 runtime/integration tests (254 previous + 15 new); 6 Module 20 tests and 12 Module 21 tests executed independently; 287 total. All passed. 44 library scripts verified. The composed success, idle and unknown-outcome tests use mocked database interactions, not a live SQL instance. No production connectivity, actual SQL ingestion, Windows lock behavior, parallel workload or real deployment was tested.
