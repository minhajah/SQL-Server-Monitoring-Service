# WP-01 / PY-005 increment 2
Copy both Integration folders from this ZIP into the existing repository, replacing matching files only. Delete the four placeholder files named `test` under PY-005 (root, overlay, overlay/monitoring_service, overlay/monitoring_service/incremental) if still present. Do not remove real test files. PY-004 and PY-007 must already be present as in main (5). No new numbered module.

Run from repository root in a development environment with an unused destination:

```powershell
python Integration/WP-01-Core-Monitoring/assemble_core.py . ../Monitoring-Core-Development
cd ../Monitoring-Core-Development
python -m unittest discover -s tests -q
python -m monitoring_service --check
```

This is an offline diagnostic increment, not a release or collector activation. Six restricted collectors remain disabled. The new audit is not wired into the scheduler. No SQL schema or monitored-server changes. Retain other previously documented acceptance gates.

Test result: 276 runtime tests passed, including seven added tests. Live SQL and Windows remain untested. Security, utilization scripts 67–70 and 81–87 remain backlog for integration; Script 55 and Excel unchanged.
