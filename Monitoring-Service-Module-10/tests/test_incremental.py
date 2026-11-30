import unittest
from unittest.mock import Mock, patch
from monitoring_service.incremental.state import *
from monitoring_service.repository.store import Repository

class IncrementalTests(unittest.TestCase):
    def checkpoint(self, **changes):
        data=dict(instance_id=1,collector_id=16,code='COL-16',status='AVAILABLE',numeric=10,text=None,date=None,rowversion=b'12345678');data.update(changes);return Checkpoint(**data)
    def test_proposal(self):
        self.assertEqual(propose_history_position(self.checkpoint(),12,20,complete=True,continuity_verified=True),12)
    def test_no_advance_partial(self):
        with self.assertRaises(IncrementalError): propose_history_position(self.checkpoint(),12,20,continuity_verified=True)
    def test_no_unknown_continuity(self):
        with self.assertRaises(IncrementalError): propose_history_position(self.checkpoint(),12,20,complete=True)
    def test_regression_and_overrun(self):
        for n in (9,21,True):
            with self.assertRaises(IncrementalError): propose_history_position(self.checkpoint(),n,20,complete=True,continuity_verified=True)
    def test_bootstrap_and_reset(self):
        for status in ('RESET','NOT INITIALIZED'):
            with self.assertRaises(IncrementalError): propose_history_position(self.checkpoint(status=status),12,20,complete=True,continuity_verified=True)
    def test_epoch(self):
        a=counter_epoch('COL-04','SQL1','generation-a',continuity_verified=True)
        self.assertEqual(a,counter_epoch('COL-04','sql1','generation-a',continuity_verified=True))
        self.assertNotEqual(a,counter_epoch('COL-04','SQL1','generation-b',continuity_verified=True))
        self.assertEqual(len(a),64)
    def test_epoch_reject(self):
        with self.assertRaises(IncrementalError): counter_epoch('COL-04','SQL1','startup')
    def test_holds_preserved(self):
        from monitoring_service.scheduler.engine import ELIGIBLE
        self.assertFalse(ELIGIBLE & (COUNTER_CODES | set(KEYS)))
    def test_read(self):
        repo=Mock(spec=Repository); c=repo._cursor.return_value
        row=dict(InstanceID=1,CollectorID=16,CheckpointKey=KEYS['COL-16'],CheckpointStatus='AVAILABLE',CheckpointExists=True,CheckpointRowVersion=b'12345678',NumericCheckpoint=10,TextCheckpoint=None,DateCheckpointUTC=None)
        with patch('monitoring_service.incremental.state._one',side_effect=[{'CollectorCode':'COL-16'},row]):
            self.assertEqual(read_checkpoint(repo,1,16,'COL-16'),self.checkpoint())
        self.assertEqual(c.execute.call_count,2);repo._close.assert_called_once_with(c)
    def test_assignment_mismatch(self):
        repo=Mock(spec=Repository)
        with patch('monitoring_service.incremental.state._one',return_value={'CollectorCode':'COL-11'}):
            with self.assertRaises(IncrementalError): read_checkpoint(repo,1,16,'COL-16')
        self.assertEqual(repo._cursor.return_value.execute.call_count,1)
    def test_missing_version(self):
        repo=Mock(spec=Repository)
        row=dict(InstanceID=1,CollectorID=16,CheckpointKey=KEYS['COL-16'],CheckpointStatus='AVAILABLE',CheckpointExists=True,CheckpointRowVersion=None,NumericCheckpoint=10,TextCheckpoint=None,DateCheckpointUTC=None)
        with patch('monitoring_service.incremental.state._one',side_effect=[{'CollectorCode':'COL-16'},row]):
            with self.assertRaises(IncrementalError): read_checkpoint(repo,1,16,'COL-16')
