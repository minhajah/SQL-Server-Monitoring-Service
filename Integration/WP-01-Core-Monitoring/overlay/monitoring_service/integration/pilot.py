"""Explicit single-target non-production pilot entry point (not production release)."""
import argparse
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import struct
import sys
from uuid import UUID
from .connections import ApprovedTarget, PilotFactories
from .bound_journal import BoundJournal, exclusive_lease
from .journal import RecoveryBlocked
from ..config.loader import load_settings
from ..collectors.runner import PINNED
from ..scheduler.engine import ELIGIBLE
from ..scheduler.polling import PilotPoller
from ..scheduler.recovery import SupervisedPoller
from ..app_logging.events import EventLog, LoggedSupervisor
from ..health.status import HealthMonitor
from ..service.host import ServiceHost
import hashlib


def verify_collectors(directory):
    directory = Path(directory).resolve(strict=True)
    if not directory.is_dir(): raise ValueError('Collector directory required.')
    if {p.name for p in directory.glob('*.sql')} != {x['file'] for x in PINNED.values()}:
        raise ValueError('Collector inventory mismatch.')
    for item in PINNED.values():
        p = directory / item['file']
        if p.is_symlink() or not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != item['sha256']:
            raise ValueError('Collector checksum mismatch.')
    return directory


def pilot_context(config, expected_repository, target, *, authorized=False, driver=None):
    if authorized is not True: raise ValueError('Explicit non-production pilot authorization required.')
    settings = replace(load_settings(config), monitoring_enabled=True)
    factories = PilotFactories(settings, expected_repository, target, authorized=True, driver=driver)
    identity = (settings.repository.server, expected_repository, target.instance_id, target.server, target.endpoint)
    return settings, factories, identity


def run_pilot(settings, factories, identity, journal_path, directory, *, max_ticks, interval_seconds=5, authorized=False):
    if authorized is not True or type(max_ticks) is not int or not 1 <= max_ticks <= 1000:
        raise ValueError('Explicit authorization and bounded tick limit required.')
    if (not isinstance(factories, PilotFactories) or settings != factories.settings or
            identity != (settings.repository.server, factories.expected_repository,
                         factories.target.instance_id, factories.target.server, factories.target.endpoint)):
        raise ValueError('Pilot factory and journal binding must agree.')
    if type(interval_seconds) is not int or not 1 <= interval_seconds <= 300:
        raise ValueError('Invalid polling interval.')
    directory = verify_collectors(directory)
    with exclusive_lease(journal_path):
        journal = BoundJournal(journal_path, identity)
        if journal.pending(): raise RecoveryBlocked('Pending recovery; inspect before running.')
        poller = PilotPoller(settings, factories.repository, factories.remote, directory,
            expected_repository=factories.expected_repository, authorized=True,
            journal=journal, target=factories.target, interval_seconds=interval_seconds)
        supervisor = SupervisedPoller(poller, interval_seconds=interval_seconds)
        logged = LoggedSupervisor(supervisor, EventLog(settings.log_directory), interval_seconds=interval_seconds)
        health = HealthMonitor(settings.log_directory)
        host = ServiceHost(logged, health, authorized=True, interval_seconds=interval_seconds)
        result = host.run(max_ticks=max_ticks)
        return {'ticks': result, 'active_sessions': poller.budget.counts[0],
                'peak_sessions': poller.budget.counts[1], 'eligible_collectors': len(ELIGIBLE),
                'restricted_collectors': sorted(set(PINNED)-ELIGIBLE)}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['init','inspect','run','reconcile','ack-failures'])
    for arg in ('config','expected-repository','target-server','target-endpoint','journal'):
        parser.add_argument('--'+arg, required=True)
    parser.add_argument('--target-id',type=int,required=True)
    parser.add_argument('--authorize-nonproduction',action='store_true')
    parser.add_argument('--collectors',default='sql/collectors')
    parser.add_argument('--max-ticks',type=int,default=1)
    parser.add_argument('--interval',type=int,default=5)
    parser.add_argument('--tick')
    parser.add_argument('--operator')
    parser.add_argument('--reason')
    a=parser.parse_args(argv)
    try:
        if a.command in ('run','reconcile') and (sys.platform!='win32' or sys.version_info[:2]!=(3,13) or struct.calcsize('P')!=8):
            raise ValueError('Live pilot operations require Windows Python 3.13 x64.')
        settings,factories,identity=pilot_context(a.config,a.expected_repository,ApprovedTarget(a.target_id,a.target_server,a.target_endpoint),authorized=a.authorize_nonproduction)
        if a.command=='run':
            result=run_pilot(settings,factories,identity,a.journal,a.collectors,max_ticks=a.max_ticks,interval_seconds=a.interval,authorized=True)
        else:
            with exclusive_lease(a.journal):
                if a.command=='init':
                    BoundJournal.initialize(a.journal,identity,authorized=True)
                    result={'status':'INITIALIZED'}
                else:
                    journal=BoundJournal(a.journal,identity)
                    if a.command=='inspect': result={'pending':journal.pending(),'audit':journal.audit()}
                    elif a.command=='ack-failures':
                        journal.acknowledge_failures(operator=a.operator,reason=a.reason,authorized=True)
                        result={'status':'ACKNOWLEDGED'}
                    else:
                        tick=UUID(a.tick)
                        matches=[r for r in journal.pending() if r[0]==str(tick)]
                        if len(matches)!=1: raise RecoveryBlocked('Unresolved tick required.')
                        kwargs=dict(expected_server=a.expected_repository,operator=a.operator,reason=a.reason,authorized=True)
                        journal._operator(a.operator,a.reason,True)
                        if matches[0][2] is None: observed=journal.reconcile(tick,None,**kwargs)
                        else:
                            with closing(factories.repository()) as conn:
                                observed=journal.reconcile(tick,conn,**kwargs)
                        result={'status':'RESOLVED','observed':observed}
        print(json.dumps(result,indent=2)); return 0
    except Exception:
        print('Pilot operation stopped; inspect local journal, logs and approved configuration. No automatic retry.',file=sys.stderr)
        return 2

if __name__=='__main__': raise SystemExit(main())
