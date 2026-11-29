import unittest
from dataclasses import replace
from unittest.mock import Mock
from monitoring_service.config.models import RepositorySettings
from monitoring_service.database import check_repository, ConnectionCheckError


class ConnectivityTests(unittest.TestCase):
    def setUp(self):
        self.settings = RepositorySettings('SQL-LAB', 'DBA_Monitoring', 'ODBC Driver 18 for SQL Server', 'WINDOWS', None, 15, 30)
        self.driver = Mock()
        self.driver.drivers.return_value = [self.settings.driver]
        self.conn = self.driver.connect.return_value
        self.cursor = self.conn.cursor.return_value
        self.cursor.fetchone.return_value = ('SQL-LAB', 'DBA_Monitoring', 15, 'Developer Edition', 3)

    def probe(self, settings=None, expected='SQL-LAB'):
        return check_repository(settings or self.settings, expected, _driver=self.driver)

    def test_success(self):
        self.assertEqual(self.probe().major_version, 15)
        args, kwargs = self.driver.connect.call_args
        self.assertIn('Encrypt=yes;TrustServerCertificate=no', args[0])
        self.assertIn('Trusted_Connection=yes', args[0])
        self.assertEqual(kwargs, {'timeout': 15, 'autocommit': True})
        self.assertEqual(self.conn.timeout, 30)
        self.assertFalse(self.driver.pooling)
        self.cursor.close.assert_called_once()
        self.conn.close.assert_called_once()

    def test_placeholder(self):
        with self.assertRaises(ConnectionCheckError):
            self.probe(replace(self.settings, server='REPLACE_WITH_APPROVED_MONITORING_SERVER'))
        self.driver.connect.assert_not_called()

    def test_injection(self):
        with self.assertRaises(ConnectionCheckError):
            self.probe(replace(self.settings, server='SQL-LAB;UID=bad'))
        self.driver.connect.assert_not_called()

    def test_sql_auth_disabled(self):
        with self.assertRaises(ConnectionCheckError):
            self.probe(replace(self.settings, authentication='SQL', credential_reference='test'))
        self.driver.connect.assert_not_called()

    def test_missing_driver(self):
        self.driver.drivers.return_value = []
        with self.assertRaises(ConnectionCheckError): self.probe()
        self.driver.connect.assert_not_called()

    def test_wrong_identity(self):
        with self.assertRaises(ConnectionCheckError): self.probe(expected='OTHER')
        self.conn.close.assert_called_once()

    def test_wrong_database(self):
        self.cursor.fetchone.return_value = ('SQL-LAB', 'master', 15, 'Developer', 3)
        with self.assertRaises(ConnectionCheckError): self.probe()
        self.conn.close.assert_called_once()

    def test_old_version(self):
        self.cursor.fetchone.return_value = ('SQL-LAB', 'DBA_Monitoring', 14, 'Developer', 3)
        with self.assertRaises(ConnectionCheckError): self.probe()

    def test_error_redacted(self):
        self.cursor.execute.side_effect = RuntimeError('private endpoint')
        with self.assertRaises(ConnectionCheckError) as err: self.probe()
        self.assertNotIn('private endpoint', str(err.exception))
        self.conn.close.assert_called_once()

    def test_cleanup_failure_redacted(self):
        self.cursor.close.side_effect = RuntimeError('private endpoint')
        with self.assertRaises(ConnectionCheckError) as err: self.probe()
        self.assertNotIn('private endpoint', str(err.exception))
        self.conn.close.assert_called_once()
