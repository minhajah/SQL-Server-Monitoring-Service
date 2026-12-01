# Module 20 – Testing and Validation

Development validation tooling for the Module 01–19 baseline (runtime v0.19.0). This is an additive module; no existing module or assembly manifest is changed. Run from the trusted GitHub repository root with Python 3.13 x64:

```powershell
python Monitoring-Service-Module-20/validation/validate.py .
python -m unittest discover -s Monitoring-Service-Module-20/tests -v
```

The validator invokes Module 19's checksum-verifying assembler in a temporary directory, verifies all 16 collector checksums, checks safe example settings, compiles Python, runs the cumulative tests and executes only the local CLI checks. It exits nonzero on a failed check. Temporary assembly is removed on exit. Run only reviewed code, since unit tests execute Python. No SQL probe, installation, SMTP connection or service registration is requested. A successful result is a development gate, not approval for deployment. Module 20 utilities remain outside the runtime assembly; the runtime version stays 0.19.0 until a later integrated release.

Observed development results: Python 3.13.5 on Linux, 226 baseline tests and 6 validator tests passed. All 16 collector checksums verified. Live SQL and Windows tests not run. Latest GitHub uploads beyond the previously uploaded snapshot are not independently verified; validation used the original prepared module packages.

See Validation-Checklist.md before any pilot.
