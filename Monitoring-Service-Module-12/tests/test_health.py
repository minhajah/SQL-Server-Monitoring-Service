import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from monitoring_service.health import HealthMonitor, HealthError, inspect_repository


class HealthTests(unittest.TestCase):
    def test_initial(self):
        with tempfile.TemporaryDirectory() as d:
            s = HealthMonitor(d).snapshot(connection_counts=(0,0))
            self.assertEqual(s.heartbeat_status,'NOT YET OBSERVED')
            self.assertIsNone(s.heartbeat_age_seconds)
            self.assertGreaterEqual(s.uptime_seconds,0)

    @patch('monitoring_service.health.status.monotonic', side_effect=[10,20,21,150])
    def test_heartbeat(self, clock):
        h = HealthMonitor('.', heartbeat_limit=120)
        h.heartbeat()
        self.assertEqual(h.snapshot(connection_counts=(1,2)).heartbeat_status,'CURRENT')
        self.assertEqual(h.snapshot(connection_counts=(0,2)).heartbeat_status,'STALE')

    def test_bad_counts(self):
        for counts in [(2,1),(-1,0),(0,3),(True,1)]:
            with self.assertRaises(ValueError):
                HealthMonitor('.').snapshot(connection_counts=counts)

    def test_bad_settings(self):
        with self.assertRaises(ValueError): HealthMonitor('.',heartbeat_limit=0)
        with self.assertRaises(ValueError): HealthMonitor('.',connection_limit=3)

    def test_missing_disk(self):
        with tempfile.TemporaryDirectory() as d:
            s=HealthMonitor(Path(d)/'missing').snapshot(connection_counts=(0,0))
            self.assertEqual(s.disk_status,'UNKNOWN')
            self.assertIsNone(s.disk_free_bytes)

    def test_low_disk(self):
        s=HealthMonitor('.',disk_warning_bytes=10**30).snapshot(connection_counts=(0,0))
        self.assertEqual(s.disk_status,'LOW SPACE')

    def test_requires_authorization(self):
        c=MagicMock()
        with self.assertRaises(HealthError): inspect_repository(c,expected_server='SQL')
        c.cursor.assert_not_called()

    @patch('monitoring_service.health.status.Repository')
    def test_repository_counts(self, repo):
        cursor=repo.return_value._cursor.return_value
        cursor.__iter__.return_value=iter([('CURRENT','SUCCESS',3),('STALE','SUCCESS',2),('RUN OVERDUE','RUNNING',1)])
        cursor.nextset.return_value=False
        s=inspect_repository(object(),expected_server='SQL',authorized=True)
        self.assertEqual(s.assignment_count,6)
        self.assertEqual(dict(s.last_run_counts),{'SUCCESS':5,'RUNNING':1})
        self.assertEqual(dict(s.status_counts)['STALE'],2)
        cursor.close.assert_called_once()

    @patch('monitoring_service.health.status.Repository')
    def test_empty(self, repo):
        c=repo.return_value._cursor.return_value
        c.__iter__.return_value=iter([])
        c.nextset.return_value=False
        self.assertEqual(inspect_repository(object(),expected_server='SQL',authorized=True).assignment_count,0)

    @patch('monitoring_service.health.status.Repository')
    def test_bad_result(self, repo):
        c=repo.return_value._cursor.return_value
        c.__iter__.return_value=iter([('CURRENT','SUCCESS',-1)])
        with self.assertRaises(HealthError): inspect_repository(object(),expected_server='SQL',authorized=True)
        c.close.assert_called_once()

    @patch('monitoring_service.health.status.Repository')
    def test_sanitized_failure(self, repo):
        repo.side_effect=RuntimeError('secret')
        with self.assertRaises(HealthError) as e: inspect_repository(object(),expected_server='SQL',authorized=True)
        self.assertNotIn('secret',str(e.exception))

    @patch('monitoring_service.health.status.Repository')
    def test_additional_result(self, repo):
        c=repo.return_value._cursor.return_value
        c.__iter__.return_value=iter([])
        c.nextset.return_value=True
        with self.assertRaises(HealthError): inspect_repository(object(),expected_server='SQL',authorized=True)
