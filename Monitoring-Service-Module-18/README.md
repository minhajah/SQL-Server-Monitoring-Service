# Module 18 – Windows Service (lifecycle foundation)

Version: 0.18.0. This increment overlays Modules 01–17 in ascending order. Do not rename or modify previous module folders.

## Scope

`monitoring_service.service.ServiceHost` wraps Module 11 `LoggedSupervisor` and Module 12 `HealthMonitor`. Explicit caller authorization is required; the caller must construct an already authorized non-production pilot and use the existing repository/remote connection budget. The host runs one polling tick at a time, records heartbeat only after a completed tick, supports cooperative stop and bounded test runs, and is single-use. Exceptions propagate (including reconciliation tokens); no automatic restart, retry, SQL cancellation or additional sessions are introduced. Module 11 currently logs START/STOP per invocation, so those events represent individual wrapped ticks here, not Windows service startup/shutdown. No new dependencies.

## Target environment

Windows Server 2022, 8 logical processors, 12 GB RAM, SQL Server 2019 with configured max memory 9088 MB, Python 3.13.15 x64, pip 26.2.1, ODBC Driver 17 x64 installed, Driver 18 preferred but absent. 25 instances planned; initially one worker and two application-owned SQL connections. The existing inventory application must remain untouched. Python is currently installed under an individual user profile; a service account may not be able to access it.

## Not a native Windows service yet

This module is a foreground lifecycle library, not an SCM-compatible executable. It does not register a service, run at boot, expose a command-line activation path, or install software. Do not use `sc.exe create` with a plain Python script. A native service adapter or approved offline service wrapper is still required. Select and validate it during deployment; no extra dependency is chosen here. Do not activate the current loader's deliberately blocked monitoring mode by bypassing validation. Existing CLI Python 3.12 gate and ODBC Driver 18 assumptions must be corrected and regression-tested for the confirmed target (3.13 and approved encrypted Driver 17/18) in final integration. Persistent halt/reconciliation state, startup guard, exclusive process ownership, heartbeat persistence/watchdog, service-control reporting and account ACLs are deployment blockers. Do not configure automatic restart until unresolved transactions can be reconciled. Use an approved dedicated least-privilege Windows identity, service-accessible Python/venv and runtime directory, trusted SQL TLS certificates, and separate permissions from the inventory application. Stop waits for active work to return; bound actual query and connection timeouts and validate SCM stop behavior. Do not forcibly terminate active work as routine shutdown.

## Tests

Combine modules in a temporary directory and run `python -m unittest discover -s tests -v`. 224 tests passed on Python 3.13.5 Linux (215 existing + 9 new). No Windows, SQL Server, SMTP or actual service installation was tested. This module does not release the six restricted collectors. Modules 19–21 and outstanding partial modules remain pending. Production deployment is not authorized.
