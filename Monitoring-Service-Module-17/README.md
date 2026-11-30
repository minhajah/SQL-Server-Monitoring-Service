# Module 17 – Repository Maintenance
Version 0.17.0. Overlay in numeric order with Modules 01–16. No earlier files need replacing in GitHub.

Inspection-only adapter for the frozen Module 30 SQL repository. Uses a dedicated authorized autocommit connection, validated by Module 06. Existing maintenance role/permissions must be reviewed by a DBA. No permissions or SQL objects are created. No automatic aggregation, retention deletion, shrink or retry. The caller owns the connection and must discard it on errors.

Functions: `storage` (table capacity, not total database or disk usage), `retention_preview` (age-eligible counts only), `aggregation_preview` (one closed UTC hour with 15-minute grace), `retention_history` (bounded returned rows, raw errors and operator identity omitted from execution history). All use `expected_server` and explicit `authorized=True`. History accepts 1–365 days. Results contain columns, rows and truncation flag. Queries can still scan substantial data; row caps are not server workload caps. Run during approved low-load windows with a dedicated connection and command timeout. Never publish production results.

The existing SQL procedures implement actual aggregation and controlled deletion; their invocation remains a manual DBA task pending nonproduction verification and maintenance orchestration. Retention stays disabled. Review PY-004 through PY-009 before pilot. No change to six restricted collectors.

Updated target: Windows Server 2022, 8 logical processors, 12 GB RAM, SQL 2019, max memory 9088 MB, Python 3.13.15 x64, ODBC 17 available; Driver 18 preferred subject to approval. Existing inventory application remains untouched. Runtime compatibility guard and driver configuration still need updating at integration; pyodbc, actual memory availability and disk capacity pending. Tests use mock SQL sessions on Linux, not live SQL Server.
