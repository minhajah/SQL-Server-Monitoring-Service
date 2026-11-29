"""Execute only pinned Module 26 scripts on an authorized dedicated connection.
No connection creation, scheduling, persistence or retry in this module.
"""
import hashlib
import json
import re
from pathlib import Path

COLUMNS = ("CaptureDateUTC", "ServerName", "ModuleID", "MetricID", "Category", "ResourceType", "ResourceName", "MetricName", "MetricValue", "MetricUnit", "CollectionStatus", "ErrorMessage")
DEFERRED = frozenset({"COL-11", "COL-12", "COL-16"})
# Trusted digests generated from the frozen SQL repository, not from local settings.
PINNED = {'COL-01': {'file': '01-Instance-Health-Collector.sql', 'sha256': '600c9f493e244cb2a1be04e557b689ed6fb1dc7eaff649de82375d947e542a4b'}, 'COL-02': {'file': '02-Database-Health-Collector.sql', 'sha256': '12bf98f0558ea0894ba7ce02fac99e99d605ade6765f189704339e7be981e4df'}, 'COL-03': {'file': '03-CPU-Collector.sql', 'sha256': '17053c66c2f4f6545332a1fe1d787d1a32d78866abf21fe575b894e304d53275'}, 'COL-04': {'file': '04-Memory-Collector.sql', 'sha256': 'adad9b1f3ba0e759101211c1eef2a1b94cde2b8749bb2a020be1bcbd82a64702'}, 'COL-05': {'file': '05-Storage-Collector.sql', 'sha256': '6a647b55646628ec4d7286a8c6d84fbc1acd6caff8e87985addbc17455f89ae9'}, 'COL-06': {'file': '06-Backup-Collector.sql', 'sha256': '2dc20b4fa5bfad211e3dc1297aafc691f490d2915d039476957a2191edb635fe'}, 'COL-07': {'file': '07-HA-Health-Collector.sql', 'sha256': '5162b7ee5437c84cfc0a3f49136d36525be2f1035fd6f4026d5523b248f1a45d'}, 'COL-08': {'file': '08-SQL-Agent-Collector.sql', 'sha256': '7766123cb7f48600a6c9e597220c78694369b8df6a1492370bb6aa682b9fbdca'}, 'COL-09': {'file': '09-Blocking-Collector.sql', 'sha256': 'd37823924e81bf78b01e23cb10e0856f1dc9dbf96c71f9087a84be04fd0bca8d'}, 'COL-10': {'file': '10-Transaction-Log-Collector.sql', 'sha256': 'ac36e49ba4c8742b36c85dfe90cf1e86ac26c68701352476be8f7d2e8071fee7'}, 'COL-11': {'file': '11-Deadlock-Collector.sql', 'sha256': '0468ba4db5aa39b617267b086cbcbe1f54f6c424e644dc2f8969d97e65c0b0ac'}, 'COL-12': {'file': '12-Error-Log-Collector.sql', 'sha256': '020ce8b3385203fcc290c7112f7bb6d74467b5eb0f6fd575469a8e7cb8b85afd'}, 'COL-13': {'file': '13-Wait-Statistics-Collector.sql', 'sha256': '34393476510882669e9b6c6d9ddd5921ede495bce512a2b46c23ead6f6855f7a'}, 'COL-14': {'file': '14-TempDB-Collector.sql', 'sha256': '3e83f981c31a5fca574a648692de20cd840e088f3e17f3f2c1dbc4d33ae7fe59'}, 'COL-15': {'file': '15-Long-Running-Query-Collector.sql', 'sha256': '3ce1b766be77095c3f22860d9ee16c702ab06c913d5b371c7125c569703032d6'}, 'COL-16': {'file': '16-SQL-Agent-History-Collector.sql', 'sha256': '305fed58965f7ee65191580ef306a6f64aeea0f5d784ed420c3bcba04ec90336'}}

class CollectorError(RuntimeError):
    pass


def load_batches(code, directory):
    if code not in PINNED:
        raise CollectorError("Unknown collector.")
    if code in DEFERRED:
        raise CollectorError("Incremental collector is deferred.")
    entry = PINNED[code]
    try:
        data = (Path(directory) / entry["file"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise CollectorError("Collector checksum mismatch.")
        text = data.decode("utf-8-sig")
    except (OSError, UnicodeError):
        raise CollectorError("Collector file unavailable.") from None
    # Frozen scripts have exactly two standalone GO lines: context and final.
    batches = re.split(r"(?im)^\s*GO[ \t]*\r?$", text)
    if len(batches) != 3 or batches[2].strip() or not all(x.strip() for x in batches[:2]):
        raise CollectorError("Unexpected collector batch layout.")
    return tuple(batches[:2])


def run_collector(connection, code, directory, *, expected_server, authorized=False, max_rows=10000):
    """Consume one dedicated autocommit connection; caller must close it even on failure.

    Not exposed by CLI. Future scheduler must verify repository gates and reserve a run
    before authorizing this call. Caller sets login/query timeouts and disables pooling.
    Returns raw tuples; semantic validation and ingestion belong to Modules 05–06.
    """
    if authorized is not True:
        raise CollectorError("Collection is not authorized.")
    if not isinstance(expected_server, str) or not expected_server.strip() or expected_server.upper().startswith("REPLACE_"):
        raise CollectorError("Approved instance identity required.")
    if type(max_rows) is not int or not 1 <= max_rows <= 20000:
        raise CollectorError("Invalid output limit.")
    batches = load_batches(code, directory)
    cursor = None
    try:
        if connection.autocommit is not True:
            raise CollectorError("Dedicated autocommit connection required.")
        cursor = connection.cursor()
        cursor.execute("SELECT CONVERT(nvarchar(128), SERVERPROPERTY('ServerName')), TRY_CONVERT(int, SERVERPROPERTY('ProductMajorVersion')), TRY_CONVERT(int, SERVERPROPERTY('EngineEdition'));")
        identity = cursor.fetchone()
        if not identity or not isinstance(identity[0], str) or identity[0].casefold() != expected_server.casefold() or type(identity[1]) is not int or identity[1] < 15 or identity[2] not in (2,3,4):
            raise CollectorError("Instance identity or version mismatch.")
        if cursor.fetchone() is not None or cursor.nextset():
            raise CollectorError("Unexpected identity result.")
        result = None
        for batch in batches:
            cursor.execute(batch)
            while True:
                if cursor.description is not None:
                    if result is not None or tuple(c[0] for c in cursor.description) != COLUMNS:
                        raise CollectorError("Unexpected collector result schema.")
                    result = []
                    while True:
                        rows = cursor.fetchmany(min(256, max_rows + 1 - len(result)))
                        if not rows:
                            break
                        result.extend(tuple(row) for row in rows)
                        if len(result) > max_rows:
                            raise CollectorError("Collector output limit exceeded.")
                if not cursor.nextset():
                    break
        if result is None or not result:
            raise CollectorError("Collector returned no observations.")
        return tuple(result)
    except CollectorError:
        raise
    except Exception:
        raise CollectorError("Collector execution failed; investigate locally.") from None
    finally:
        if cursor is not None:
            try:
                cursor.close()
            except Exception:
                raise CollectorError("Collector cursor cleanup failed.") from None
