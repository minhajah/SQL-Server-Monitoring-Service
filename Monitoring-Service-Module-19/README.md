# Module 19 – Offline Deployment foundation

Version 0.19.0. Keep Modules 01–18 unchanged. This increment supplies explicit compatibility overrides for the cumulative application: Python 3.13, Driver 17 or 18 (Windows authentication, Encrypt=yes, TrustServerCertificate=no), and a pinned pyodbc 5.2.0 dependency. Example defaults to Driver 17 because it is installed on the target. Driver 18 remains supported. Monitoring and email activation remain blocked.

## Build on an approved workstation

Extract the repository with all 19 module folders. Run from its root (destination must be new and outside repository):

```powershell
python Monitoring-Service-Module-19/deployment/assemble.py . ../Monitoring-Service-0.19.0
cd ../Monitoring-Service-0.19.0
python -m unittest discover -s tests -v
python -m monitoring_service --check
python -m monitoring_service --validate-config config/settings.example.json
```

Assembler copies only manifest-listed files in module order and verifies SHA-256 against the prepared packages. It ignores unrelated files and per-module README files. It refuses existing destinations and missing/changed sources. Review any mismatch rather than bypassing checks. Manifest is not a cryptographic signature; verify source provenance separately. Module 19 deployment utilities and documentation are distributed separately from the assembled runtime.

## Offline dependency preparation (approved internet-connected workstation only)

```powershell
python -m pip download --only-binary=:all: --platform win_amd64 --python-version 3.13 --implementation cp --abi cp313 --dest wheels pyodbc==5.2.0
Get-FileHash wheels/*.whl -Algorithm SHA256
```

Obtain and independently verify the wheel hash against trusted PyPI release metadata, and record it in a requirements lock file using `pyodbc==5.2.0 --hash=sha256:<verified hash>` (replace placeholder). Transfer only approved versioned files through approved channels. Do not publish real configuration or logs on public GitHub. Wheel and verified lock are not included in this package. On the target only after approval, use a service-accessible Python 3.13 x64 installation and new dedicated venv; run `python -m venv .venv` in the assembled release and `.venv/Scripts/python.exe -m pip install --no-index --only-binary=:all: --find-links=./wheels --require-hashes -r requirements.lock`. Verify with `.venv/Scripts/python.exe -m pip check` and `.venv/Scripts/python.exe -c "import pyodbc; print(pyodbc.version); print(pyodbc.drivers())"`. Do not alter global Python packages or the inventory application's environment. Local preflight: `powershell -File deployment/preflight.ps1` from Module 19 (or copy utility separately). SQL TLS certificates must be trusted by the approved account; never bypass validation.

## Release and rollback

Use separate versioned release directories, dedicated account and runtime paths with restricted ACLs. Preserve old release, config, logs and reconciliation evidence. Stop any future approved service cooperatively and reconcile unfinished runs before switching releases. Roll back by selecting the previous validated release, not by deleting repository data. No service registration, auto-start, SQL execution or production activation is provided here. Python under personal profile may be inaccessible to the service account. Native SCM integration, persistent recovery, restricted collectors, actual SQL/Windows tests and approved wheel transfer are outstanding. This is a development assembly, not an installable production release.

## Development verification

Python 3.13.5 on Linux: 226 cumulative unit tests passed (224 previous and two new compatibility tests; foundation runtime assertion updated for 3.13). Assembler succeeded against original module packages, refused an existing destination and rejected a deliberately modified source without creating the destination. Local runtime and configuration checks passed, with zero database connections. PowerShell, Windows wheel installation and actual ODBC connection remain untested.
