# SQL Server Monitoring Service

Lightweight, offline-first SQL Server monitoring, reporting and DBA script reference framework using Python and a centralized SQL Server repository.

**Development status:** All 21 planned modules have been started. Assembled runtime: `0.19.0`. Modules 20 and 21 are independent add-ons. Development validation passed; production deployment is **blocked** pending integration and target-environment testing.

## Features

- Centralized SQL Server inventory, health and performance metric collection using 16 versioned SQL collectors (10 initial pilot candidates, six restricted).
- Catalog-based validation, transactional repository ingestion, sequential polling, connection budgets and failure supervision.
- Structured application logging, heartbeat and repository health inspection.
- In-memory alert evaluation and optional TLS SMTP alert delivery; automatic delivery is not wired yet.
- Offline HTML daily health reports (standalone, Always On and consolidated), historical reporting foundations and static dashboard.
- Repository capacity and retention previews; no automated deletion or remediation.
- Searchable, tagged offline SQL Script Library containing 44 reference scripts, with registration, copy and export support. No direct execution.

## Architecture

```mermaid
flowchart TD
    A[Approved SQL instances] --> B[Collector runner]
    B --> C[Metric validation]
    C --> D[DBA_Monitoring repository]
    E[Scheduler and connection budget] --> B
    F[Failure supervision and logging] --> E
    D --> G[Health inspection and reports]
    G --> H[Offline HTML dashboard]
    C --> I[Alert evaluation]
    I -. future integration .-> J[SMTP delivery]
    K[SQL Script Library] -. independent add-on .-> H
```

This diagram describes component relationships, not a fully wired running service. No live startup path is enabled. The existing inventory application is independent and must remain unaffected.

## Target environment

| Item | Target |
|---|---|
| OS | Windows Server 2022 |
| Reference sizing | 8 logical processors, 12 GB RAM; capacity testing required |
| Central SQL Server | SQL Server 2019; repository schema 1.0.8 |
| Python | 3.13 x64 (reference target 3.13.15) |
| SQL driver | Microsoft ODBC Driver 17 or 18 x64; 17 is example default |
| Dependency | pyodbc 5.2.0; verified offline wheel still required |
| Authentication | Windows, encrypted connections with certificate validation |
| Initial connection budget | Two total application-owned SQL sessions, one worker |
| Planning scope | 25 instances, gradual rollout after pilot |

Reference host has SQL max server memory configured at 9088 MB; this is not a universal recommendation or proof of available RAM. Confirm actual CPU, memory and disk headroom before deployment. Use a dedicated virtual environment and approved service-accessible Python installation.

## Related projects

- [SQL-Server-Production-Optimization](https://github.com/minhajah/SQL-Server-Production-Optimization): Modules 26 (collectors) and 30 (central SQL repository). Library source snapshot: `c887c6d5cc63949e33e2f25d45f1d1db48f74b94`.
- [SQL-Server-DBA-Toolkit](https://github.com/minhajah/SQL-Server-DBA-Toolkit): additional troubleshooting scripts; reviewed import pending.

## Module structure and roadmap

Keep `Monitoring-Service-Module-01` through `Monitoring-Service-Module-21` as sibling folders. Modules 01–19 are cumulative development increments, not separate standalone applications. The assembler applies approved overrides in order into a NEW staging directory. Older module READMEs describe their historical development state; the current target and status are documented here.

| Module | Name | Current scope |
|---|---|---|
| [01](Monitoring-Service-Module-01/README.md) | Project Foundation | CLI and runtime guard |
| [02](Monitoring-Service-Module-02/README.md) | Configuration Management | Strict settings and disabled defaults |
| [03](Monitoring-Service-Module-03/README.md) | Database Connectivity | Encrypted repository probe |
| [04](Monitoring-Service-Module-04/README.md) | Collector Execution | Checksum-verified SQL batch runner |
| [05](Monitoring-Service-Module-05/README.md) | Metric Validation | Metric catalog and observation validation |
| [06](Monitoring-Service-Module-06/README.md) | Repository Integration | Reservation and transactional ingestion adapter |
| [07](Monitoring-Service-Module-07/README.md) | Collection Scheduler | Sequential pilot orchestration |
| [08](Monitoring-Service-Module-08/README.md) | Concurrency Management | Bounded polling; parallel execution pending |
| [09](Monitoring-Service-Module-09/README.md) | Error Handling | Circuit breaker; durable reconciliation pending |
| [10](Monitoring-Service-Module-10/README.md) | Incremental Collection | Checkpoint inspection; atomic advancement pending |
| [11](Monitoring-Service-Module-11/README.md) | Application Logging | JSONL logging and manual retention |
| [12](Monitoring-Service-Module-12/README.md) | Health Monitoring | Heartbeat and repository health |
| [13](Monitoring-Service-Module-13/README.md) | Alert Management | In-memory rules; persistent state pending |
| [14](Monitoring-Service-Module-14/README.md) | Email Notifications | TLS SMTP adapter; delivery wiring pending |
| [15](Monitoring-Service-Module-15/README.md) | HTML Reporting | Latest metrics HTML and historical foundations |
| [16](Monitoring-Service-Module-16/README.md) | Monitoring Dashboard | Static HTML; live authenticated interface pending |
| [17](Monitoring-Service-Module-17/README.md) | Repository Maintenance | Inspection and preview only |
| [18](Monitoring-Service-Module-18/README.md) | Windows Service | Foreground lifecycle; native SCM pending |
| [19](Monitoring-Service-Module-19/README.md) | Offline Deployment | Assembly and compatibility overrides; wheel pending |
| [20](Monitoring-Service-Module-20/README.md) | Testing and Validation | Development validation; live gates open |
| [21](Monitoring-Service-Module-21/README.md) | SQL Script Library | Tagged reference catalog; release integration and Toolkit import pending |

## Development quick start (no SQL connection)

On a trusted development workstation with Python 3.13 x64, from the extracted repository root:

```powershell
python Monitoring-Service-Module-20/validation/validate.py .
python -m unittest discover -s Monitoring-Service-Module-20/tests -v
python Monitoring-Service-Module-19/deployment/assemble.py . ../Monitoring-Service-0.19.0
```

The destination must not exist. The assembler checks manifest hashes and copies only listed files. A checksum is not a signature; verify source provenance independently. Do not bypass a mismatch. The validation command uses temporary assembly and local tests; run only trusted code.

From the newly assembled directory:

```powershell
python -m monitoring_service --version
python -m monitoring_service --check
python -m monitoring_service --validate-config config/settings.example.json
python -m unittest discover -s tests -v
```

These commands do not activate monitoring. See [Module 19](Monitoring-Service-Module-19/README.md) for offline wheel acquisition, hash locking and rollback guidance. The wheel is not supplied yet. Do not install into the existing inventory application's Python environment.

## Collector coverage and restrictions

| Collector | Function | Initial pilot status |
|---|---|---|
| COL-01 | Instance health | Candidate |
| COL-02 | Database health | Candidate |
| COL-03 | CPU | Candidate |
| COL-04 | Memory | Held: counter generation |
| COL-05 | Storage | Held: counter generation |
| COL-06 | Backup | Candidate |
| COL-07 | HA health | Candidate |
| COL-08 | SQL Agent | Candidate |
| COL-09 | Blocking | Candidate |
| COL-10 | Transaction log | Candidate |
| COL-11 | Deadlocks | Held: XE checkpoint |
| COL-12 | Error log | Held: rotation and checkpoint |
| COL-13 | Wait statistics | Held: counter generation |
| COL-14 | TempDB | Candidate |
| COL-15 | Long-running queries | Candidate |
| COL-16 | Agent history | Held: history checkpoint |

Candidates are not approved for live production execution. Module 10 does not yet release any hold. Monitor every AG replica; a primary role is not proof of synchronization health. Missing/stale observations are not healthy readings. Daily reports represent latest observations, not complete 24-hour event history. Backup SLA and external backup-tool coverage require validation.

## SQL Script Library

Download or open [the offline HTML file](Monitoring-Service-Module-21/SQL-Script-Library.html) locally from the extracted module. Normal GitHub file view does not run the interactive page. Search by name, description, category, source, risk and tags. 44 original reference scripts are included; the 16 collector copies are not additional runnable collector registrations.

From `Monitoring-Service-Module-21`:

```powershell
python -m script_library.library verify
python -m script_library.library search "high CPU" --tag cpu
python -m unittest discover -s tests -v
```

To add approved scripts, use the registration command documented in [Module 21](Monitoring-Service-Module-21/README.md), then run `python -m script_library.add rebuild`. Commit SQL, catalog and generated HTML together. Use stable unique IDs, consistent tags, verified source provenance, prerequisites and conservative risk labels. Review licenses and redistribution permission. Never register private employer code, production output or credentials. GitHub Pages and DBA Toolkit import remain pending.

## Validation and release gates

Corrected supplied repository snapshot reviewed on 1 December 2026: Python 3.13.5 Linux, 226 assembled runtime tests + 6 validator tests + 12 library tests = **244 passed**. Validator verified 16 collector files and safe example configuration; library verification checked 44 scripts. No live SQL, SMTP, Windows installation or browser deployment testing was performed. These are development tests, not proof of production readiness.

See [Technical Review](Technical-Review.md) and [Module 20 validation checklist](Monitoring-Service-Module-20/Validation-Checklist.md) for required evidence. Do not activate monitoring, install a service or enable cleanup until applicable gates pass.

## Safety and contribution policy

- No production credentials, hostnames, query output, logs or generated reports in public GitHub.
- No arbitrary SQL execution from the script library, automated remediation, automatic retention deletion or database shrinking.
- Use least privilege, trusted TLS, explicit non-production authorization and original run-token reconciliation; never blindly replay uncertain writes.
- Keep prior numbered folders unchanged unless an approved fix requires a versioned override. Review all changes and rerun validation before release.
- Private reference health report procedures are not redistributed; generic reporting requirements are independently implemented.

## License

[MIT](LICENSE). Contributions must be authorized for redistribution and respect the licenses of imported material.
