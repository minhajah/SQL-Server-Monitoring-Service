# PY-004 — Controlled Runtime Activation: connection preparation

Status: PARTIAL / PREPARED. Baseline: supplied corrected repository (3), runtime v0.19.0. This integration increment does not activate monitoring, change the existing configuration loader, or alter Modules 01–21. No new numbered module.

## Upload
Place this directory under `Integration/PY-004-Controlled-Runtime/` at repository root. Do not replace any existing module. The `overlay/` directory contains additive Python files and tests, not a standalone executable application. Module 19's assembler intentionally does not consume this overlay yet (PY-003 remains open).

## Local development test
Assemble the original modules to a new disposable directory using Module 19's assembler. Copy the *contents* of `overlay/` into that disposable application directory, preserving paths. From there run `python -m unittest discover -s tests -v`. Do not copy into a live installation. No ODBC dependency or SQL connection is required for these mocked tests.

## Scope
`PilotFactories` prepares fresh dedicated autocommit sessions for the central DBA_Monitoring database and one explicitly allowlisted remote instance, using Windows authentication, Driver 17 or 18, mandatory encryption and certificate validation. The scheduler must still verify SQL repository identity, reservation, assignment metadata, and remote identity using its existing checks. The future runtime must use a fresh dedicated process (pooling is process-wide), the existing two-session ConnectionBudget, and close every session. A failed connection preparation poisons the factory. This component is a library, not an authorization boundary against arbitrary Python callers. Do not manually construct enabled Settings to bypass the blocked loader. Tests use synthetic Settings only. Local target approval must be based on independently verified non-production identity, not a hostname convention.

## Remaining mandatory gates
- PY-004: controlled configuration loader, repository settings gates, single-process ownership, and bounded runtime orchestration; no execution CLI supplied.
- PY-007: durable journal written before reservation submission, original run token, restart lock, reconciliation and crash/failure injection tests.
- PY-017/PY-008: approved permissions, Windows 3.13.15 x64, ODBC17/18 TLS and actual identity/transaction tests.
- PY-003: reviewed release overlay integration and manifest updates.
- Existing six collector holds remain; no retries, service registration, email or production activation.

## Validation
Corrected baseline assembled successfully; 226 existing runtime tests passed. With this overlay, 234 runtime tests passed (8 new mocked tests) using Python 3.13.5 on Linux. No SQL connection was attempted. Module 20/21 independent tests were not rerun for this increment. No finding is closed.
