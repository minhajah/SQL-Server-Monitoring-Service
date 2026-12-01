import unittest
from unittest.mock import Mock
from monitoring_service.database import check_repository, ConnectionCheckError
from monitoring_service.config.models import RepositorySettings

class DeploymentCompatibilityTests(unittest.TestCase):
    def test_driver17_encrypted(self):
        driver = Mock()
        driver.drivers.return_value = ['ODBC Driver 17 for SQL Server']
        driver.connect.return_value.cursor.return_value.fetchone.return_value = ('LAB','DBA_Monitoring',15,'Developer',3)
        settings = RepositorySettings('LAB','DBA_Monitoring',driver.drivers.return_value[0],'WINDOWS',None,15,30)
        check_repository(settings,'LAB',_driver=driver)
        self.assertIn('DRIVER={ODBC Driver 17 for SQL Server}',driver.connect.call_args.args[0])
        self.assertIn('Encrypt=yes;TrustServerCertificate=no',driver.connect.call_args.args[0])
    def test_unapproved_driver_rejected(self):
        driver = Mock()
        settings = RepositorySettings('LAB','DBA_Monitoring','SQL Server','WINDOWS',None,15,30)
        with self.assertRaises(ConnectionCheckError):
            check_repository(settings,'LAB',_driver=driver)
        driver.connect.assert_not_called()
