# Module 21 — SQL Script Library

Offline reference add-on. No SQL connection, execution, service registration or additional dependency. Existing Modules 01–20 are untouched. The runtime remains 0.19.0. The Module 19 assembler deliberately does not include this independent module; final release integration is pending.

## Contents
44 byte-identical scripts from the supplied SQL-Server-Production-Optimization snapshot c887c6d5cc63949e33e2f25d45f1d1db48f74b94: 8 inventory, 8 configuration, 16 collectors and 12 central repository deployment scripts. Collector duplicates are reference copies only, not runnable collector registration. The private reference reports are excluded. The DBA Toolkit snapshot was unavailable; import of its reviewed scripts is pending. Do not publish production-specific data or third-party scripts without permission.

## Usage
From this module folder open `SQL-Script-Library.html` in a browser. Search by name, purpose, category or risk. Expand a script and select/copy its text. Original bytes are available under `library/scripts`. CLI commands (Python 3.13 x64):

```powershell
python -m script_library.library verify
python -m script_library.library search "CPU"
python -m script_library.library view OPT-26-03
python -m script_library.library export OPT-26-03 CPU.sql
python -m script_library.library html New-Library.html
python -m unittest discover -s tests -v
```

Exports and HTML generation do not overwrite existing files. HTML is a static snapshot; regenerate after any approved catalog change. CLI verifies script hashes on read/export/render. Hashes detect changes against a trusted manifest, not malicious edits to both manifest and scripts. The HTML is not a security boundary. No live dashboard integration or bulk automatic import. Use the registration command below to add reviewed scripts. Review all SQL before SSMS execution. Risk labels are conservative group-level labels, not production approval or a complete permissions analysis. Central deployment scripts must never be run on monitored servers; preserve all original guards. Six collector restrictions remain in effect in the monitoring engine. No code from the private health reports is included.

## Enhanced search and contributions (Module 21 revision 2)
Use the search box, clickable tags, category, risk and source filters together. Hyphens and spaces are interchangeable in search. The original file link works when the HTML is opened inside the extracted module; the standalone HTML supports viewing and copying. Tags are descriptive aids, not safety certifications.

### Adding a script (maintainers and contributors)
Review and sanitize the SQL, confirm redistribution permission, and use a stable unique ID. Save the SQL as UTF-8. Example (replace metadata with actual reviewed information):

```powershell
python -m script_library.add register .\New-CPU-Check.sql --id DBA-CPU-001 --title "CPU investigation" --category "Performance" --description "Inspect CPU-heavy queries" --source "DBA Toolkit reviewed revision" --risk UNREVIEWED --prerequisites "Confirm SQL version and DMV permissions" --tags "cpu,high-cpu,query-performance,performance" --approved-for-library
python -m script_library.library verify
python -m script_library.add rebuild
python -m unittest discover -s tests -v
```

Registration copies exact bytes, computes SHA-256, rejects duplicate IDs/content and validates tags. Rebuild intentionally replaces only the generated HTML. Use one maintainer at a time in a clean Git working tree; review the diff and commit the SQL, catalog and generated HTML together. Never register credentials, production output, server identifiers or private employer code. Risk UNREVIEWED is not permission to execute. No SQL is executed by registration or rebuild. Do not directly edit the generated HTML. For updates to an existing script, use a reviewed versioned ID and document the superseding relationship in the description. No automated remote publishing or source synchronization is included.

### CLI filters
```powershell
python -m script_library.library search "high CPU" --tag cpu
python -m script_library.library search --risk "CENTRAL DEPLOYMENT"
```

GitHub displays the HTML as source rather than an interactive site in its normal file view. Users can download the HTML or clone/download the module and open it locally. Publishing a dedicated GitHub Pages site is optional and not configured here.
