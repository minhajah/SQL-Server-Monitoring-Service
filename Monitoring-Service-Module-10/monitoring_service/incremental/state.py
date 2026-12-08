"""Read-only checkpoint contract and conservative generation helpers.
No collector activation, checkpoint writes, or automatic reset.
"""
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from types import MappingProxyType
import json
from ..repository.store import Repository, _one

KEYS = MappingProxyType({'COL-11':'XE_FILE_POSITION', 'COL-12':'ERROR_LOG_POSITION', 'COL-16':'JOB_HISTORY_INSTANCE_ID'})
COUNTER_CODES = frozenset({'COL-04','COL-05','COL-13'})

class IncrementalError(RuntimeError):
    pass

def _integer(v, maximum=2**63-1, minimum=0):
    return type(v) is int and minimum <= v <= maximum

@dataclass(frozen=True)
class Checkpoint:
    instance_id: int
    collector_id: int
    code: str
    status: str
    numeric: int | None
    text: str | None
    date: datetime | None
    rowversion: bytes | None
    server: str | None = None
    last_run_id: int | None = None


def read_checkpoint(repository, instance_id, collector_id, code, *, expected_server):
    """Use existing authorized repository session and verify registered assignment."""
    if not isinstance(repository, Repository) or code not in KEYS or not all(_integer(v,2**31-1,1) for v in (instance_id,collector_id)):
        raise IncrementalError('Invalid checkpoint request.')
    if (not isinstance(expected_server,str) or not expected_server.strip()
        or expected_server.upper().startswith('REPLACE_') or '\x00' in expected_server
        or len(expected_server.encode('utf-16-le')) > 256):
        raise IncrementalError('Approved checkpoint source identity required.')
    if repository._active is not None:
        raise IncrementalError('Use a dedicated repository session without an active run.')
    c = repository._cursor()
    try:
        c.execute('SELECT S.CollectorCode, I.ServerName FROM dbo.vw_CollectionSchedule S JOIN dbo.MonitoredInstances I ON I.InstanceID=S.InstanceID WHERE S.InstanceID=? AND S.CollectorID=?;',instance_id,collector_id)
        assignment = _one(c)
        if (assignment.get('CollectorCode') != code or not isinstance(assignment.get('ServerName'),str)
            or assignment['ServerName'].casefold() != expected_server.casefold()):
            raise IncrementalError('Checkpoint assignment mismatch.')
        c.execute('EXEC dbo.usp_CollectionCheckpointGet @InstanceID=?, @CollectorID=?, @CheckpointKey=?;',instance_id,collector_id,KEYS[code])
        r = _one(c)
        if (r.get('InstanceID'),r.get('CollectorID'),r.get('CheckpointKey')) != (instance_id,collector_id,KEYS[code]):
            raise IncrementalError('Checkpoint identity mismatch.')
        status=r['CheckpointStatus']; exists=r['CheckpointExists']; version=r['CheckpointRowVersion']
        numeric,text,date=(r[k] for k in ('NumericCheckpoint','TextCheckpoint','DateCheckpointUTC'))
        if status not in ('NOT INITIALIZED','RESET','AVAILABLE') or type(exists) not in (bool,int) or exists not in (0,1):
            raise IncrementalError('Invalid checkpoint status.')
        if bool(exists) != (status!='NOT INITIALIZED') or (exists and (not isinstance(version,bytes) or len(version)!=8)) or (not exists and version is not None):
            raise IncrementalError('Invalid checkpoint version.')
        if numeric is not None and not _integer(numeric): raise IncrementalError('Invalid checkpoint number.')
        if text is not None and (not isinstance(text,str) or '\x00' in text or len(text.encode('utf-16-le'))>8000): raise IncrementalError('Invalid checkpoint text.')
        if date is not None and not isinstance(date,datetime): raise IncrementalError('Invalid checkpoint date.')
        if (status=='AVAILABLE') != any(v is not None for v in (numeric,text,date)):
            raise IncrementalError('Inconsistent checkpoint state.')
        checkpoint_id, last_run = r['CheckpointID'], r['LastCollectionRunID']
        if (exists and not _integer(checkpoint_id,minimum=1)) or (not exists and checkpoint_id is not None):
            raise IncrementalError('Invalid checkpoint identity.')
        if (status=='AVAILABLE' and not _integer(last_run,minimum=1)) or (status!='AVAILABLE' and last_run is not None):
            raise IncrementalError('Invalid checkpoint run reference.')
        return Checkpoint(instance_id,collector_id,code,status,numeric,text,date,version,assignment['ServerName'],last_run)
    except Exception:
        repository._broken=True
        raise IncrementalError('Checkpoint inspection failed; discard repository session.') from None
    finally:
        repository._close(c)


@dataclass(frozen=True)
class AgentCheckpointComparison:
    status: str
    central_position: int | None
    local_position: int
    ingestion_allowed: bool = False


def compare_agent_checkpoint(checkpoint, local_position, *, instance_id, expected_server):
    """Compare positions from an identity-bound read and local evidence only.

    Equal positions do not prove identical events or source generation. Never
    use this result to reset, advance, ingest, or authorize a collector.
    """
    if (not isinstance(checkpoint,Checkpoint) or checkpoint.code!='COL-16'
        or not _integer(instance_id,2**31-1,1) or checkpoint.instance_id != instance_id
        or not isinstance(expected_server,str) or not expected_server.strip()
        or not isinstance(checkpoint.server,str) or checkpoint.server.casefold()!=expected_server.casefold()
        or not _integer(local_position,2**31-1,1)):
        raise IncrementalError('Invalid Agent checkpoint comparison identity or position.')
    if checkpoint.status in ('NOT INITIALIZED','RESET'):
        if checkpoint.numeric is not None:
            raise IncrementalError('Inconsistent Agent checkpoint state.')
        return AgentCheckpointComparison('CENTRAL_'+checkpoint.status.replace(' ','_'),None,local_position)
    if checkpoint.status!='AVAILABLE' or not _integer(checkpoint.numeric,2**31-1,1):
        raise IncrementalError('Central Agent numeric position unavailable.')
    central=checkpoint.numeric
    status=('LOCAL_AHEAD' if local_position>central else 'CENTRAL_AHEAD' if local_position<central
            else 'POSITION_MATCH_CONTINUITY_UNPROVEN')
    return AgentCheckpointComparison(status,central,local_position)


def propose_history_position(checkpoint, proposed, highest, *, complete=False, continuity_verified=False):
    """Validate an externally verified proposal; NEVER advance a checkpoint.
    Bootstrap, reset, gaps, partial collections and unknown continuity require review.
    """
    if (not isinstance(checkpoint,Checkpoint) or checkpoint.code!='COL-16' or checkpoint.status!='AVAILABLE'
        or not isinstance(checkpoint.rowversion,bytes) or len(checkpoint.rowversion)!=8
        or complete is not True or continuity_verified is not True
        or not all(_integer(x) for x in (checkpoint.numeric,proposed,highest))
        or not checkpoint.numeric <= proposed <= highest):
        raise IncrementalError('History position cannot be safely proposed.')
    return proposed


def counter_epoch(code, server, generation, *, continuity_verified=False):
    """Hash caller-verified generation evidence, not a reset detector.
    Generation must cover resource resets; server startup alone is insufficient.
    """
    if code not in COUNTER_CODES or continuity_verified is not True or any(not isinstance(v,str) or not v.strip() or len(v)>256 or '\x00' in v for v in (server,generation)):
        raise IncrementalError('Verified counter generation required.')
    payload=json.dumps([code,server.casefold(),generation],ensure_ascii=True,separators=(',',':'))
    return sha256(payload.encode('ascii')).hexdigest()
