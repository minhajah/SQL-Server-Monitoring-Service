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
        repo=Mock(spec=Repository); repo._active=None; c=repo._cursor.return_value
        row=dict(InstanceID=1,CollectorID=16,CheckpointKey=KEYS['COL-16'],CheckpointStatus='AVAILABLE',CheckpointExists=True,CheckpointRowVersion=b'12345678',NumericCheckpoint=10,TextCheckpoint=None,DateCheckpointUTC=None,CheckpointID=5,LastCollectionRunID=123)
        with patch('monitoring_service.incremental.state._one',side_effect=[{'CollectorCode':'COL-16','ServerName':'REMOTE'},row]):
            self.assertEqual(read_checkpoint(repo,1,16,'COL-16',expected_server='REMOTE'),self.checkpoint(server='REMOTE',last_run_id=123))
        self.assertEqual(c.execute.call_count,2);repo._close.assert_called_once_with(c)
    def test_assignment_mismatch(self):
        repo=Mock(spec=Repository); repo._active=None
        with patch('monitoring_service.incremental.state._one',return_value={'CollectorCode':'COL-11'}):
            with self.assertRaises(IncrementalError): read_checkpoint(repo,1,16,'COL-16',expected_server='REMOTE')
        self.assertEqual(repo._cursor.return_value.execute.call_count,1)
    def test_missing_version(self):
        repo=Mock(spec=Repository); repo._active=None
        row=dict(InstanceID=1,CollectorID=16,CheckpointKey=KEYS['COL-16'],CheckpointStatus='AVAILABLE',CheckpointExists=True,CheckpointRowVersion=None,NumericCheckpoint=10,TextCheckpoint=None,DateCheckpointUTC=None,CheckpointID=5,LastCollectionRunID=123)
        with patch('monitoring_service.incremental.state._one',side_effect=[{'CollectorCode':'COL-16','ServerName':'REMOTE'},row]):
            with self.assertRaises(IncrementalError): read_checkpoint(repo,1,16,'COL-16',expected_server='REMOTE')

    def test_source_identity_mismatch(self):
        repo=Mock(spec=Repository); repo._active=None
        with patch('monitoring_service.incremental.state._one',return_value={'CollectorCode':'COL-16','ServerName':'OTHER'}):
            with self.assertRaises(IncrementalError): read_checkpoint(repo,1,16,'COL-16',expected_server='REMOTE')
        self.assertEqual(repo._cursor.return_value.execute.call_count,1)
        self.assertTrue(repo._broken)

    def test_active_repository_rejected(self):
        repo=Mock(spec=Repository); repo._active=object()
        with self.assertRaises(IncrementalError): read_checkpoint(repo,1,16,'COL-16',expected_server='REMOTE')
        repo._cursor.assert_not_called()

    def test_invalid_run_reference(self):
        repo=Mock(spec=Repository); repo._active=None
        row=dict(InstanceID=1,CollectorID=16,CheckpointKey=KEYS['COL-16'],CheckpointStatus='AVAILABLE',CheckpointExists=True,CheckpointRowVersion=b'12345678',NumericCheckpoint=10,TextCheckpoint=None,DateCheckpointUTC=None,CheckpointID=5,LastCollectionRunID=None)
        with patch('monitoring_service.incremental.state._one',side_effect=[{'CollectorCode':'COL-16','ServerName':'REMOTE'},row]):
            with self.assertRaises(IncrementalError): read_checkpoint(repo,1,16,'COL-16',expected_server='REMOTE')
        self.assertTrue(repo._broken)

    def test_position_comparison_never_authorizes(self):
        cp=self.checkpoint(server='REMOTE',last_run_id=123)
        for n,status in ((9,'CENTRAL_AHEAD'),(10,'POSITION_MATCH_CONTINUITY_UNPROVEN'),(11,'LOCAL_AHEAD')):
            result=compare_agent_checkpoint(cp,n,instance_id=1,expected_server='remote')
            self.assertEqual(result.status,status)
            self.assertFalse(result.ingestion_allowed)

    def test_reset_and_uninitialized_comparison(self):
        for status in ('RESET','NOT INITIALIZED'):
            result=compare_agent_checkpoint(self.checkpoint(server='REMOTE',status=status,numeric=None),10,instance_id=1,expected_server='REMOTE')
            self.assertFalse(result.ingestion_allowed)
            self.assertIsNone(result.central_position)

    def test_comparison_identity_mismatch(self):
        cp=self.checkpoint(server='REMOTE')
        for instance,server,position in ((2,'REMOTE',10),(1,'OTHER',10),(1,'REMOTE',True),(1,'REMOTE',0)):
            with self.assertRaises(IncrementalError): compare_agent_checkpoint(cp,position,instance_id=instance,expected_server=server)
