# Deployment gate and open technical findings

Target: Windows Server 2022, 8 logical processors, 12 GB RAM, SQL Server 2019, max server memory 9088 MB, Python 3.13.15 x64, ODBC Driver 17 x64 (18 optional), 25 target instances. Keep the existing inventory app unchanged.

| Gate | Status | Required evidence |
|---|---|---|
| Development assembly and regression | PASS on Linux | 226 baseline + 6 validator tests; rerun against latest GitHub snapshot |
| Windows runtime and offline installation | OPEN | Approved wheel/hash lock, separate venv, service account access, pip check, local CLI checks |
| SQL connectivity | OPEN | Trusted TLS, Windows authentication, expected instance identity and repository schema 1.0.8 |
| SQL ingestion | OPEN | Non-production test of reservation, TVP, counts, commit/rollback, unknown outcome reconciliation |
| Runtime activation | OPEN | Explicit non-production gates; current config rejects activation; integrate actual connection factories |
| Scheduler | OPEN | Two total connections, sequential worker, bounded shutdown; measure collection duration and backlog |
| Persistent recovery | OPEN | Durable run tokens, restart guards, failure injection and reconciliation |
| Restricted collectors | OPEN | COL-04/05/13 counter reset; COL-11/12/16 event/checkpoint atomicity; keep disabled until validated |
| Alert/email | OPEN | Persistent alert state and delivery history, approved SMTP, no blind retry |
| Reporting/dashboard | OPEN | Coverage and freshness, AG roles, HTML/email rendering, historical trends, access controls |
| Maintenance | OPEN | Storage capacity, aggregation and retention workload; deletion remains disabled |
| Windows service | OPEN | Native SCM registration, dedicated identity, stop/restart and reboot testing |
| Script library | OPEN | Module 21, approved read-only browsing/export, no arbitrary execution |
| Pilot | OPEN | One approved non-production instance, resource baseline, no inventory application regression |
| Production | BLOCKED | Resolve mandatory gates, approved change and rollback, staged rollout |

Do not treat mock tests as live validation. Capture evidence locally without secrets, query text or production data in public GitHub. Record date, tester, release hash, actual result and approval per gate. No automatic production activation, maintenance deletion or service installation is part of Module 20.
