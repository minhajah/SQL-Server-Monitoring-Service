"""Dedicated encrypted pilot sessions. No automatic connection or retries.
Not wired to CLI until durable recovery and live pilot gates are implemented.
"""
from dataclasses import dataclass
import importlib
from ..database.connection import _validate
from ..scheduler.engine import Candidate, ELIGIBLE, _endpoint
from ..config.models import Settings

class PilotConnectionError(RuntimeError):
    pass

@dataclass(frozen=True)
class ApprovedTarget:
    instance_id: int
    server: str
    endpoint: str

class PilotFactories:
    def __init__(self, settings, expected_repository, target, *, authorized=False, driver=None):
        if (authorized is not True or not isinstance(settings, Settings)
                or settings.monitoring_enabled is not True or settings.pilot_mode_enabled is not True
                or settings.production_collection_enabled is not False or settings.email_enabled is not False
                or settings.maximum_concurrent_connections != 2):
            raise PilotConnectionError('Explicit restricted pilot authorization required.')
        if (not isinstance(target, ApprovedTarget) or type(target.instance_id) is not int
                or not 1 <= target.instance_id <= 2147483647 or not _endpoint(target.server, True)
                or not _endpoint(target.endpoint)):
            raise PilotConnectionError('One approved non-production target required.')
        try:
            _validate(settings.repository, expected_repository)
        except Exception:
            raise PilotConnectionError('Invalid repository configuration.') from None
        self.settings = settings
        self.expected_repository = expected_repository
        self.target = target
        self._driver = driver
        self._poisoned = False

    def _open(self, endpoint, database, login_timeout, command_timeout):
        if self._poisoned:
            raise PilotConnectionError('Connection factory halted; inspect before restart.')
        connection = None
        try:
            driver = self._driver if self._driver is not None else importlib.import_module('pyodbc')
            name = self.settings.repository.driver
            if name not in driver.drivers():
                raise PilotConnectionError('Approved ODBC driver unavailable.')
            # Caller must use a dedicated fresh process, before any ODBC connection.
            driver.pooling = False
            connection = driver.connect('DRIVER={' + name + '};SERVER=' + endpoint +
                ';DATABASE=' + database + ';Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=no;APP=SQL-Server-Monitoring-Service',
                timeout=login_timeout, autocommit=True)
            connection.timeout = command_timeout
            return connection
        except BaseException as exc:
            self._poisoned = True
            if connection is not None:
                try:
                    connection.close()
                except BaseException:
                    pass
            if not isinstance(exc, Exception):
                raise
            raise PilotConnectionError('Connection preparation failed; inspect locally.') from None

    def repository(self):
        r = self.settings.repository
        return self._open(r.server, 'DBA_Monitoring', r.connection_timeout_seconds, r.command_timeout_seconds)

    def remote(self, candidate):
        t = self.target
        if (not isinstance(candidate, Candidate) or candidate.instance_id != t.instance_id
                or candidate.server != t.server or candidate.endpoint != t.endpoint
                or candidate.code not in ELIGIBLE
                or type(candidate.login_timeout) is not int or not 1 <= candidate.login_timeout <= 300
                or type(candidate.command_timeout) is not int or not 1 <= candidate.command_timeout <= 600):
            raise PilotConnectionError('Target or collector not approved for pilot.')
        return self._open(t.endpoint, 'master', candidate.login_timeout, candidate.command_timeout)
