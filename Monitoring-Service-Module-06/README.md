# Module 06 – Repository Integration (v0.6.0)

Development increment. Keep this folder alongside Modules 01–05; overlay their contents in numeric order in a separate test directory. No changes to earlier folders. Run `python -m unittest discover -s tests -v` from that directory.

## Scope

Library adapter for the frozen DBA_Monitoring procedures `usp_CollectionRunStart`, `usp_IngestMetricSamples`, and `usp_CollectionRunComplete`. Caller supplies a dedicated, encrypted, identity-approved autocommit connection, with pooling disabled, configured timeouts, Windows authentication, and explicit authorization. This module does not open connections or expose write commands via CLI. The SQL reservation procedure enforces database scheduling gates; application configuration gates and connection orchestration must be enforced by the future scheduler. No production deployment is authorized.

Use a caller-generated UUID per reservation. Only a newly confirmed reservation permits remote execution. Validate observations again before ingestion. Within an explicit SQL transaction, insert parameterized rows into a local temporary table, populate the native SQL TVP, invoke ingestion, verify returned counts, complete the run, then commit. No direct persistent table writes. Zero historical rows is valid. Partial status is used for mixed success and non-success observations other than NOT APPLICABLE; all-non-success results require separate failure handling. This is a provisional classification rule; collector-specific coverage must be tested.

Counter epochs must be supplied by the caller when successful DELTA metrics occur. Epoch derivation/reset handling remains open; do not schedule cumulative collectors until validated. COL-11/12/16 and checkpoint advancement remain deferred to Module 10. The other collectors are testing candidates, not approved for production.

On any database error discard the connection. Unknown reservation or commit outcomes require reconciliation by original UUID before retry or failure finalization; no automatic replay. A confirmed rollback still requires reconciliation of the reserved run. Recovery/reconciliation orchestration remains pending. Do not reuse a connection with an unknown transaction state. Caller must close the connection, including when cleanup fails.

## Validation limitations

Mock ODBC tests validate Python control flow only. Actual SQL Server 2019+ execution, temporary-table parameter binding (including NULL/decimal/datetime), TVP permissions, result schemas, transaction handling, network interruption and performance remain mandatory non-production tests. The staged-TVP approach avoids relying on direct driver TVP type inference; it introduces round trips and requires benchmarking. No extra dependency beyond existing pyodbc pin.

Next: Module 07 – Collection Scheduler. Keep application startup disabled until all applicable authorization and runtime gates are implemented and tested.
