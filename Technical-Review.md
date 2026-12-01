# SQL Server Monitoring Service — Master Technical Findings Register

Review date: 1 December 2026. Source: corrected supplied repository `SQL-Server-Monitoring-Service-main (3).zip` (SHA-256 `5dbd6eb2310c08e3079040859498de5b7c990e9dafb0757dfe961003674abe52`). Runtime v0.19.0; Modules 20–21 independent. This register consolidates prior findings and module READMEs plus Module 20's validation checklist. It is not an exhaustive code/security audit. Earlier PY IDs retained from the final repository review; additional items appended.

## Evidence and status definitions

Fresh local validation: Module 20 validator returned PASS, 226 runtime tests passed, 16 collectors verified, configuration activation disabled. Six validator tests and 12 library tests passed separately; 44 library scripts verified. Python 3.13.5 on Linux. No live SQL, Windows, SMTP or service installation test performed. `PASS` applies only to the tested scope. `OPEN` means evidence or work remains; `PREPARED` means a change has been supplied but not verified in GitHub; `CLOSED (snapshot)` means resolved in the supplied snapshot only. Priorities reflect proposed deployment order, not measured severity.

| ID | Area | Priority | Status | Required action and closure evidence |
|---|---|---|---|---|
| PY-001 | Master README | Medium | PREPARED | Upload root README and this register; verify links and commands from final repository. |
| PY-002 | Module 13/14 uploads | Immediate | CLOSED (snapshot) | Corrected baseline assembles and passes tests; retain manifest verification at every release. |
| PY-003 | Release assembly | High | OPEN | Integrate Modules 20/21 into a versioned distribution without adding reference SQL to collector execution paths; verify complete release manifest and rollback. |
| PY-004 | Controlled activation | High | OPEN | Implement real dedicated connection factories, explicit local and repository pilot gates, single-process ownership and configuration validation. Do not bypass current blocked loader. Verify unauthorized execution cannot connect. |
| PY-005 | Restricted collectors | High | OPEN | Per-resource counter epochs/resets for 04/05/13; XE rollover for 11; bounded rotation-aware log reads for 12; parameterized history checkpoint and gap detection for 16. Event generation, ingestion and checkpoint save must be atomic with successful completion; partial never advances. Test rollover, restore, reset, precision, duplicates and rollback. Keep holds until each passes. |
| PY-006 | Concurrency and capacity | High | OPEN | Retain two total sessions/one worker initially; measure backlog, fairness, memory, IO and query duration. Parallelism optional if measured capacity sufficient. Test stop latency and connection cleanup. |
| PY-007 | Persistent recovery | High | OPEN | Durable original run-token journal, restart guard, authorized inspection, reconciliation and failure injection. Never blind retry. Test uncertain reservation/commit, crash and logging failure. |
| PY-008 | Windows and SQL integration | High | OPEN | Validate 3.13.15 x64, ODBC17/18 TLS, identity, schema 1.0.8, role permissions, result shapes, staged TVP binding, counts and transaction commit/rollback on non-production. |
| PY-009 | Native service | High | OPEN | Choose approved SCM adapter/wrapper; service-accessible Python, dedicated account, ACLs, exclusive process ownership, reboot and stop testing. No automatic restart before recovery gate. Plain Python script is not SCM-compatible. |
| PY-010 | Offline dependencies | High | OPEN | Acquire approved Windows cp313 x64 pyodbc 5.2.0 wheel, independently verify hash, lock and test isolated offline venv; no global installs. Confirm approved transfer process. |
| PY-011 | Alerts and email persistence | Medium | OPEN | Durable alert state/delivery acknowledgments, deduplication across restart, policy overrides, sustained thresholds and approved relay tests; no blind resend. Candidate thresholds not approved SLAs. |
| PY-012 | Reports and dashboard | Medium | OPEN | Daily event coverage, service details, user/system file usage, complete disk coverage, per-AG summaries, backup SLA reconciliation, weekly/monthly trends, HTML mail, scheduling and authenticated refresh. Distinguish collection coverage from health and visibly flag truncation. |
| PY-013 | Maintenance | High | OPEN | Benchmark capacity/retention previews; validate closed-hour aggregation, late observations, verified-hour deletion, policy and maintenance locks before any approved execution. Retention remains disabled. |
| PY-014 | DBA Toolkit import | Medium | OPEN | Obtain current reviewed snapshot; check provenance, permission, metadata, tags, duplicate hashes and risk before importing. Verify and regenerate library. |
| PY-015 | GitHub Pages | Enhancement | OPEN | Publish only sanitized static reference library after approval; validate links, rendering and contribution workflow. Never publish runtime reports or secrets. |
| PY-016 | Health and log lifecycle | Medium | OPEN | Durable heartbeat/watchdog, Windows process memory and CPU utilization, historical collection rates, log quota and archival, service-level event semantics (current START/STOP may represent ticks). Test disk-full and rollover. |
| PY-017 | Permissions and identity | High | OPEN | Review repository operator SELECT for run inspection, collector/reporting/maintenance roles and remote DMV rights; validate real connection factories with Driver 17 or 18, trusted certificates and pooling disabled. No blanket sysadmin grant. |
| PY-018 | Target resource baseline | High | OPEN | Confirm actual free RAM, SQL process memory, disk capacity, existing inventory workload, pyodbc availability and service account access. Record baseline and pilot impact; 9088 MB SQL cap is not actual memory usage. |

## Integration sequence

1. Publish documentation and verify corrected baseline. No new numbered modules.
2. Complete controlled activation, connection factory, durable recovery and permission design (PY-004/007/017). Keep monitoring disabled while implementing.
3. Assemble a bounded foreground non-production pilot; prepare offline dependency and target prerequisites (PY-003/008/010/018). Verify transaction and failure behavior before allowing collection. Ten candidates only; enable one approved instance gradually.
4. Resolve held collectors individually (PY-005). Validate workload and scheduling (PY-006). A sequential pilot need not wait for optional parallelism.
5. Complete reporting, alerting and health integrations (PY-011/012/016). Optional features may remain disabled with documented scope. Validate maintenance (PY-013) separately before enabling any deletion.
6. Complete Windows service integration and controlled restart (PY-009); package and validate a versioned release. Import approved Toolkit scripts and publish library separately if desired (PY-014/015).
7. Obtain explicit change approval, rollback plan and signed-off mandatory gates before any staged production rollout. Do not infer readiness from a unit-test count.

## Evidence template

For each closure record: finding ID; release/commit/hash; tester; UTC date; environment (sanitized); exact test; expected result; actual result; evidence location (private if sensitive); approval; rollback action. Never upload secrets or production output. Module 20's existing `Validation-Checklist.md` remains authoritative for its individual validation utility; use this register for cross-module tracking. No SQL or Python changes are included in this documentation package.
