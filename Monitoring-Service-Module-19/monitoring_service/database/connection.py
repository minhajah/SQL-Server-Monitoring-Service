"""Windows-authenticated, encrypted repository probe; no collection or writes."""
from dataclasses import dataclass
import importlib
import re
from ..config.models import RepositorySettings


class ConnectionCheckError(RuntimeError):
    """Sanitized diagnostic, without server or driver exception details."""


@dataclass(frozen=True)
class ServerIdentity:
    server_name: str
    database_name: str
    major_version: int
    edition: str


def _validate(settings: RepositorySettings, expected_server: str) -> None:
    # Allow ordinary host/instance names and optional TCP port only.
    if not re.fullmatch(r'[A-Za-z0-9_.-]+(?:\\[A-Za-z0-9_.-]+)?(?:,[0-9]{1,5})?', settings.server):
        raise ConnectionCheckError('Invalid repository endpoint.')
    if settings.server.upper().startswith('REPLACE_'):
        raise ConnectionCheckError('Configure an approved repository endpoint first.')
    if ',' in settings.server and not 1 <= int(settings.server.rsplit(',', 1)[1]) <= 65535:
        raise ConnectionCheckError('Invalid repository port.')
    if not isinstance(expected_server, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+(?:\\[A-Za-z0-9_.-]+)?', expected_server) or expected_server.upper().startswith('REPLACE_'):
        raise ConnectionCheckError('An explicit expected SQL Server identity is required.')
    if settings.authentication != 'WINDOWS' or settings.credential_reference is not None:
        raise ConnectionCheckError('Only Windows authentication is implemented.')
    if settings.database != 'DBA_Monitoring' or settings.driver not in ('ODBC Driver 17 for SQL Server', 'ODBC Driver 18 for SQL Server'):
        raise ConnectionCheckError('Unsupported repository database or driver.')
    for value, maximum in ((settings.connection_timeout_seconds, 300), (settings.command_timeout_seconds, 600)):
        if type(value) is not int or not 1 <= value <= maximum:
            raise ConnectionCheckError('Invalid connection timeout configuration.')


def check_repository(settings: RepositorySettings, expected_server: str, *, _driver=None) -> ServerIdentity:
    """Probe one explicitly approved endpoint; never retry or change server state.

    The caller supplies the expected SERVERPROPERTY('ServerName'), not an alias.
    Use a dedicated process for the CLI probe. No credentials are accepted here.
    """
    _validate(settings, expected_server)
    try:
        driver = _driver if _driver is not None else importlib.import_module('pyodbc')
    except ImportError:
        raise ConnectionCheckError('pyodbc is unavailable; install the approved offline dependency.') from None
    connection = cursor = None
    try:
        if settings.driver not in driver.drivers():
            raise ConnectionCheckError('Required Microsoft ODBC driver is not installed.')
        # pyodbc pooling is process-wide and must be disabled before the first connection.
        driver.pooling = False
        connection = driver.connect(
            'DRIVER={' + settings.driver + '};SERVER=' + settings.server +
            ';DATABASE=DBA_Monitoring;Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=no;APP=SQL-Server-Monitoring-Service',
            timeout=settings.connection_timeout_seconds, autocommit=True)
        connection.timeout = settings.command_timeout_seconds
        cursor = connection.cursor()
        cursor.execute("SELECT CONVERT(nvarchar(128), SERVERPROPERTY('ServerName')), DB_NAME(), TRY_CONVERT(int, SERVERPROPERTY('ProductMajorVersion')), CONVERT(nvarchar(128), SERVERPROPERTY('Edition')), TRY_CONVERT(int, SERVERPROPERTY('EngineEdition'));")
        row = cursor.fetchone()
        if row is None or not isinstance(row[0], str) or row[0].casefold() != expected_server.casefold():
            raise ConnectionCheckError('SQL Server identity does not match the approved identity.')
        if row[1] != settings.database:
            raise ConnectionCheckError('Repository database context does not match.')
        if type(row[2]) is not int or row[2] < 15 or row[4] not in (2, 3, 4):
            raise ConnectionCheckError('Unsupported SQL Server version or engine edition.')
        return ServerIdentity(row[0], row[1], row[2], str(row[3]))
    except ConnectionCheckError:
        raise
    except Exception:
        raise ConnectionCheckError('Repository probe failed; check connectivity, TLS trust and permissions locally.') from None
    finally:
        cleanup_failed = False
        for resource in (cursor, connection):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    cleanup_failed = True
        if cleanup_failed:
            raise ConnectionCheckError("Repository probe cleanup failed.") from None
