# SQL-Server-Monitoring-Service

Lightweight centralized SQL Server monitoring service designed for offline enterprise environments. Independent of any existing inventory application.

**Status:** Modules 01–03 foundation, configuration and repository connectivity probe implemented; SQL integration and deployment validation pending. Not production-ready.

## Architecture and scope

- Target: Windows Server 2022, Python 3.12, central SQL Server 2019 or later.
- Planning capacity: 25 monitored instances on a host with 4 vCPU and 16 GB RAM; capacity must be tested.
- Central repository: `DBA_Monitoring`.
- SQL source: [SQL-Server-Production-Optimization](https://github.com/minhajah/SQL-Server-Production-Optimization), Modules 26 and 30. Use a pinned, reviewed SQL snapshot for integration; do not fetch scripts at runtime.
- Offline installation and runtime; no automatic remediation; no production details or credentials in GitHub.
- Initial pilot candidates exclude COL-11, COL-12 and COL-16 until incremental collection validation passes.

## Integrated application structure

This folder is a development increment, not a standalone application. Keep `Monitoring-Service-Module-01`, `Monitoring-Service-Module-02` and `Monitoring-Service-Module-03` as siblings in GitHub. For local testing only, copy their contents into a separate clean staging directory in numerical order, allowing later modules to replace earlier files. Do not merge or overwrite the original module folders. The tree below describes the resulting staging directory.

```text
monitoring_service/
  __init__.py
  __main__.py
  config/
    __init__.py
    models.py
    loader.py
  database/
    __init__.py
    connection.py
config/
  .gitignore
  settings.example.json
tests/
  test_foundation.py
  test_config.py
  test_database.py
requirements.txt
README.md
.gitignore       # existing GitHub file; retain
LICENSE          # existing GitHub file; retain
```

## Local development checks

From the integrated staging directory on a development workstation with Python 3.12:

```powershell
py -3.12 -m monitoring_service --version
py -3.12 -m monitoring_service --check
py -3.12 -m unittest discover -s tests -v
```

No packages need to be installed for local checks or mocked tests. The runtime check exits with code 1 on Python versions other than 3.12. The foundation and configuration checks never attempt a network or database connection. Running without arguments displays help only.

## Development roadmap

| Module | Name | Status |
|---|---|---|
| 01 | Project Foundation | Implemented; target runtime validation pending |
| 02 | Configuration Management | Implemented; target validation pending |
| 03 | Database Connectivity | Implemented; live connectivity pending |
| 04 | Collector Execution | Engine implemented; live execution pending |
| 05 | Metric Validation | Implemented; runtime validation pending |
| 06 | Repository Integration | Next |
| 07 | Collection Scheduler | Planned |
| 08 | Concurrency Management | Planned |
| 09 | Error Handling | Planned |
| 10 | Incremental Collection | Planned |
| 11 | Application Logging | Planned |
| 12 | Health Monitoring | Planned |
| 13 | Alert Management | Planned |
| 14 | Email Notifications | Planned |
| 15 | HTML Reporting | Planned |
| 16 | Monitoring Dashboard | Planned |
| 17 | Repository Maintenance | Planned |
| 18 | Windows Service | Planned |
| 19 | Offline Deployment | Planned |
| 20 | Testing and Validation | Planned throughout development |

## Safety and validation

Monitoring remains disabled until explicit authorization and non-production testing. SQL compilation, permissions, ingestion consistency, scheduling overhead, rollback and recovery must be validated before a pilot. The application has an explicit repository identity probe only; collector execution and credential resolution are not implemented. Keep the existing inventory application untouched.

## Module 02 — Configuration

```powershell
py -3.12 -m monitoring_service --validate-config config/settings.example.json
```

This command only validates JSON; it does not connect or create directories. The example endpoint is a placeholder, not a verified server. Actual settings belong in `config/settings.local.json` (ignored by Git); never store credentials in JSON. SQL authentication accepts a reference identifier only; credential resolution is not implemented. Windows authentication is the default. ODBC Driver 18 is the proposed driver and is not required for these checks.

Safety flags are locked to disabled monitoring/production/email and enabled pilot mode in Module 02. The local concurrency cap is two; future execution must also obey central repository limits and switches, with either disabled switch preventing execution. Collector intervals and assignments remain in DBA_Monitoring. Relative output paths are resolved from the settings file directory (for the example, `config/runtime/`); no directories are created. Configuration validation is independent of the runtime compatibility check. Run both checks before future execution.

Version 0.5.0 adds an optional-at-import-time pyodbc dependency for explicit connectivity checks. Windows/Python 3.12 target testing and SQL connectivity are pending.

## Module 03 — Database connectivity

The explicit read-only repository probe requires Python 3.12, an approved endpoint, a trusted SQL Server TLS certificate, Microsoft ODBC Driver 18 and the pinned pyodbc dependency. No certificate bypass is supported. Install approved dependencies from offline wheels later; the release wheel and hash have not yet been validated.

After DBA authorization and repository deployment in a test environment, copy the example settings into the ignored local settings file and enter the approved endpoint. The expected server is the actual SQL instance name returned by SERVERPROPERTY('ServerName'), which may differ from its DNS alias. Example (fictional):

```powershell
py -3.12 -m monitoring_service --check-repository config/settings.local.json --expected-server SQL-LAB
```

The command uses Windows integrated authentication, one short-lived autocommit connection, separate login and query timeouts, and a fixed metadata SELECT. It verifies instance identity, database context, engine edition and SQL Server major version. It does not verify repository schema completeness, effective collector permissions or execute remote collectors. SQL authentication remains disabled until credential resolution exists. Pooling is disabled for the dedicated probe process. Do not invoke the probe from a shared process with existing ODBC connections. No automatic retry or network access occurs on normal startup.

## Reporting roadmap additions

Module 15 will support standalone, Always On (per AG and replica), and consolidated daily reports, with collection coverage, backup compliance, disk and file utilization, service/job health and performance summaries. Module 14 will provide optional email delivery. Use independently implemented generic reporting, not employer-specific shared procedures.

## Module 04 — Collector execution

This increment includes all 16 unmodified SQL collectors from commit c887c6d5cc63949e33e2f25d45f1d1db48f74b94. The engine pins SHA-256 hashes and accepts only approved IDs. COL-11, COL-12 and COL-16 are blocked until incremental reliability is resolved. Only the two frozen GO-delimited batches are supported; this is not a general SQL parser.

Overlay modules 01–04 in order in a separate working directory, preserving relative paths. Run `python -m unittest discover -s tests -v` there. Module 04 is a library only: no live collection CLI, no scheduler, no connection creation or persistence. The future caller must enforce local and repository authorization gates, verify an approved endpoint, set timeouts, use a dedicated unpooled autocommit connection and always close it. The engine checks identity, version, result schema and bounded row count; Module 05 will validate metric values. No production execution authorized.

42 mocked/local unit tests passed on Python 3.13.5; Windows Python 3.12, ODBC, SQL compilation and actual execution are pending.

## Module 05 — Metric validation

Overlay modules 01–05 in order in a separate staging directory. This increment does not replace previous repository folders. The generated catalog contains 327 keys from frozen Script 11, checked against literal IDs in all 16 bundled collector scripts. Metadata and storage policies are candidate definitions, not verified live results.

`validate_metrics(code, rows, expected_server=...)` accepts Module 04 raw tuples and returns immutable validated 12-field tuples. It rejects the entire batch on any invalid row. It checks identity, module, UTC capture time (5-minute future tolerance, millisecond precision), SQL field lengths, catalog category/resource/unit, status, decimal precision, successful nulls, negative successful DELTA values, duplicates and row bounds. TMP-012 accepts MB or Percent. The incoming metric name is length checked but not compared to the catalog because SQL ingestion uses the registered label. Naive datetime2 timestamps are interpreted as UTC. VARCHAR fields are conservatively ASCII-only; NVARCHAR lengths use UTF-16 units. No generic nonnegative or percentage rule is imposed because sentinel and metric-specific semantics differ.

COL-11, COL-12 and COL-16 remain blocked. Validation does not decide overall collection health, counter epochs, event identity, checkpoint advancement or closed-hour acceptance. Module 06 must enforce the repository transaction contract and live catalog checks; SQL ingestion remains authoritative. A malformed batch must never be partly inserted. No network access, database calls, new dependencies or CLI changes.

Tests: 68 cumulative local/mocked tests passed on Python 3.13.5, including synthetic rows for every active catalog entry. SQL Server output metadata and Windows Python 3.12 remain untested. The synthetic tests do not prove that every actual collector path matches the catalog.
