import json
import shutil
import tempfile
import unittest
from pathlib import Path
from uuid import UUID, uuid4
from unittest.mock import Mock, patch
from monitoring_service.integration.bound_journal import BoundJournal, exclusive_lease
from monitoring_service.integration.journal import RecoveryBlocked
from monitoring_service.integration.connections import ApprovedTarget
from monitoring_service.integration import pilot
from monitoring_service.scheduler import engine
from monitoring_service.scheduler.recovery import RunInspection

ROOT = Path(__file__).resolve().parents[1]
IDENTITY=('repo','repo',1,'uat','uat,1433')
TARGET=ApprovedTarget(1,'uat','uat,1433')

class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.path=self.root/'journal.db'
        self.config=self.root/'settings.json'
        config=json.loads((ROOT/'config/settings.example.json').read_text()); config['repository']['server']='repo'
        self.config.write_text(json.dumps(config))
        self.driver=Mock(); self.driver.drivers.return_value=[config['repository']['driver']]
        self.settings,self.factories,self.identity=pilot.pilot_context(self.config,'repo',TARGET,authorized=True,driver=self.driver)
        self.j=BoundJournal.initialize(self.path,self.identity,authorized=True)
    def test_wrong_binding(self):
        with self.assertRaises(RecoveryBlocked): BoundJournal(self.path,('repo','repo',2,'uat2','uat2'))
    def test_lease_exclusive(self):
        with exclusive_lease(self.path):
            with self.assertRaises(RecoveryBlocked):
                with exclusive_lease(self.path): pass
        with exclusive_lease(self.path): pass
    def test_unauthorized_context(self):
        with self.assertRaises(ValueError): pilot.pilot_context(self.config,'repo',TARGET)
        self.driver.connect.assert_not_called()
    def test_pending_blocks_before_connection(self):
        self.j.begin()
        with self.assertRaises(RecoveryBlocked):
            pilot.run_pilot(self.settings,self.factories,self.identity,self.path,ROOT/'sql/collectors',max_ticks=1,authorized=True)
        self.driver.connect.assert_not_called()
    def test_pretoken_resolution_audited(self):
        tick=self.j.begin()
        with self.assertRaises(RecoveryBlocked): self.j.reconcile(tick,None,expected_server='repo',operator='DBA',reason='reviewed')
        self.assertEqual(self.j.reconcile(tick,None,expected_server='repo',operator='DBA',reason='reviewed',authorized=True),'PRE_TOKEN')
        self.assertFalse(self.j.pending()); self.assertEqual(self.j.audit()[0][1],'RECONCILE')
    def test_terminal_resolution(self):
        tick=self.j.begin(); token=uuid4(); self.j.record_token(tick,token)
        with patch('monitoring_service.integration.bound_journal.inspect_run',return_value=RunInspection(token,42,'SUCCESS')) as check:
            self.assertEqual(self.j.reconcile(tick,Mock(),expected_server='repo',operator='DBA',reason='verified terminal run',authorized=True),'SUCCESS:42')
            self.assertEqual(check.call_args.args[1],token)
        self.assertFalse(self.j.pending()); self.assertEqual(self.j.audit()[0][4],'SUCCESS:42')
    def test_missing_or_running_remains_pending(self):
        tick=self.j.begin(); token=uuid4(); self.j.record_token(tick,token)
        for status,run_id in [('NOT FOUND',None),('RUNNING',1),('SUCCESS',None)]:
            with patch('monitoring_service.integration.bound_journal.inspect_run',return_value=RunInspection(token,run_id,status)):
                with self.assertRaises(RecoveryBlocked): self.j.reconcile(tick,Mock(),expected_server='repo',operator='DBA',reason='reviewed',authorized=True)
        self.assertEqual(self.j.pending()[0][2],str(token)); self.assertFalse(self.j.audit())
    def test_failure_acknowledgment(self):
        for i in range(3):
            tick=self.j.begin(); self.j.record_token(tick,uuid4()); self.j.finish(tick,'FAILED')
        with self.assertRaises(RecoveryBlocked): self.j.begin()
        self.j.acknowledge_failures(operator='DBA',reason='incident resolved',authorized=True)
        self.assertEqual(self.j.audit()[0][1],'ACK_FAILURE_LIMIT')
        BoundJournal(self.path,self.identity).begin()
    def test_verify_all_collectors(self):
        directory=self.root/'collectors'; shutil.copytree(ROOT/'sql/collectors',directory)
        pilot.verify_collectors(directory)
        f=next(directory.glob('*.sql')); f.write_bytes(f.read_bytes()+b' ')
        with self.assertRaises(ValueError): pilot.verify_collectors(directory)
    def test_scope_discovery(self):
        repo=Mock(); cursor=repo._cursor.return_value
        cursor.fetchone.side_effect=[(1,2,'COL-01','uat','uat,1433',15,30,100),None]; cursor.nextset.return_value=False
        self.assertEqual(engine.discover(repo,TARGET).instance_id,1)
        self.assertIn('AND S.InstanceID=? ORDER BY',cursor.execute.call_args.args[0]); self.assertEqual(cursor.execute.call_args.args[-1],1)
    def test_scope_rejects_identity_before_reservation(self):
        repo=Mock(); cursor=repo._cursor.return_value
        cursor.fetchone.side_effect=[(1,2,'COL-01','other','other',15,30,100),None]; cursor.nextset.return_value=False
        with self.assertRaises(engine.SchedulerError): engine.discover(repo,TARGET)
        repo.reserve.assert_not_called()
    def test_composed_runtime_idle(self):
        self.driver.connect.return_value=Mock()
        with patch.object(engine,'Repository') as repo, patch.object(engine,'discover',return_value=None) as discover:
            result=pilot.run_pilot(self.settings,self.factories,self.identity,self.path,ROOT/'sql/collectors',max_ticks=1,authorized=True)
        self.assertEqual(result['ticks'],{'IDLE':1}); self.assertEqual(result['active_sessions'],0); self.assertEqual(result['peak_sessions'],1)
        self.assertEqual(result['eligible_collectors'],10); self.assertEqual(len(result['restricted_collectors']),6)
        self.assertEqual(discover.call_args.args[1],TARGET); self.assertFalse(self.j.pending()); self.assertEqual(self.driver.connect.call_count,1)
    def test_wrong_runtime_binding_rejected(self):
        with self.assertRaises(ValueError): pilot.run_pilot(self.settings,self.factories,('repo','repo',2,'uat','uat,1433'),self.path,ROOT/'sql/collectors',max_ticks=1,authorized=True)
        self.driver.connect.assert_not_called()
    def test_composed_runtime_success(self):
        central=Mock(); remote=Mock(); self.driver.connect.side_effect=[central,remote]
        item=engine.Candidate(1,2,'COL-01','uat','uat,1433',15,30,100)
        repo=Mock(); repo.reserve.return_value=Mock(server='uat',max_rows=100); repo.persist.return_value=('SUCCESS',1,1)
        row=(None,)*10+('SUCCESS',None)
        with patch.object(engine,'Repository',return_value=repo), patch.object(engine,'discover',return_value=item),patch.object(engine,'recheck'),patch.object(engine,'run_collector',return_value=(row,)),patch.object(engine,'validate_metrics',return_value=(row,)):
            result=pilot.run_pilot(self.settings,self.factories,self.identity,self.path,ROOT/'sql/collectors',max_ticks=1,authorized=True)
        self.assertEqual(result['ticks'],{'SUCCESS':1}); self.assertEqual(result['peak_sessions'],2); self.assertEqual(result['active_sessions'],0)
        repo.reserve.assert_called_once(); repo.persist.assert_called_once(); central.close.assert_called_once(); remote.close.assert_called_once()
        self.assertFalse(self.j.pending())
    def test_composed_unknown_preserves_token(self):
        self.driver.connect.return_value=Mock(); repo=Mock(); repo.reserve.side_effect=RuntimeError('unknown')
        item=engine.Candidate(1,2,'COL-01','uat','uat,1433',15,30,100)
        with patch.object(engine,'Repository',return_value=repo),patch.object(engine,'discover',return_value=item):
            with self.assertRaises(engine.ReconciliationRequired): pilot.run_pilot(self.settings,self.factories,self.identity,self.path,ROOT/'sql/collectors',max_ticks=1,authorized=True)
        self.assertEqual(self.j.pending()[0][2],str(repo.reserve.call_args.args[-1])); repo.persist.assert_not_called()
