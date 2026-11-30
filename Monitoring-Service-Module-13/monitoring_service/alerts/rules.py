"""Explicit, opt-in evaluation of validated collector snapshots. No SQL or I/O."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Lock
from ..validation.catalog import CATALOG
from ..validation.metrics import validate_metrics
from ..health.status import LocalHealth, RepositoryHealth

@dataclass(frozen=True)
class Rule:
    collector: str
    metric: str
    direction: str
    warning: Decimal
    critical: Decimal
    max_age_seconds: int = 300

    def __post_init__(self):
        definition = CATALOG.get((self.collector, self.metric))
        if (not definition or definition[4] not in ('GAUGE','STATE')
                or self.direction not in ('HIGH','LOW')
                or any(not isinstance(x, Decimal) or not x.is_finite() for x in (self.warning,self.critical))
                or not (self.warning < self.critical if self.direction=='HIGH' else self.warning > self.critical)
                or type(self.max_age_seconds) is not int or not 1 <= self.max_age_seconds <= 86400):
            raise ValueError('Invalid alert rule.')

# Candidate thresholds, not enabled automatically. Backup rules require per-DB
# policy approval; DB state rules require knowledge of intended offline states.
def default_rules():
    return tuple(Rule(c,m,d,Decimal(w),Decimal(k),a) for c,m,d,w,k,a in (
        ('COL-03','CPU-003','HIGH','80','95',180),
        ('COL-04','MEM-003','HIGH','90','98',300),
        ('COL-05','STG-004','LOW','15','5',900),
        ('COL-09','BLK-005','HIGH','60','300',180),
        ('COL-08','JOB-007','HIGH','1','5',900),
        ('COL-07','HA-011','LOW','1','0',180),
    ))

@dataclass(frozen=True)
class AlertEvent:
    key: tuple[str, str, str, str, str]
    severity: str
    transition: str
    observed_at: datetime

@dataclass(frozen=True)
class _State:
    severity: str
    notified: datetime | None
    captured: datetime


def _time(value):
    if not isinstance(value,datetime) or value.utcoffset()!=timedelta(0):
        raise ValueError('Aware UTC evaluation timestamp required.')
    return value.astimezone(timezone.utc)

class AlertEngine:
    """One process only. Unknown observations never resolve an active alert.
    Repeated or out-of-order snapshots never generate notifications. A fresh
    healthy observation is required for recovery. No automatic remedial action.
    """
    def __init__(self, rules, *, cooldown_seconds=900, max_keys=100000):
        rules=tuple(rules)
        self._rules={(r.collector,r.metric):r for r in rules}
        if (len(self._rules)!=len(rules) or type(cooldown_seconds) is not int
                or not 1<=cooldown_seconds<=86400 or type(max_keys) is not int or max_keys<1):
            raise ValueError('Invalid alert configuration.')
        self._cooldown=timedelta(seconds=cooldown_seconds)
        self._max=max_keys
        self._states={}
        self._lock=Lock()

    def evaluate(self, code, rows, *, expected_server, now, authorized=False):
        if authorized is not True:
            raise ValueError('Explicit alert evaluation authorization required.')
        now=_time(now)
        rows=validate_metrics(code,rows,expected_server=expected_server,now_utc=now,max_rows=20000)
        pending=[]
        for dt,server,_,mid,_,rt,rn,_,value,unit,status,_ in rows:
            rule=self._rules.get((code,mid))
            if rule is None: continue
            captured=dt.replace(tzinfo=timezone.utc)
            if (status!='SUCCESS' or value is None or captured>now
                    or now-captured>timedelta(seconds=rule.max_age_seconds)):
                continue
            if unit=='Percent' and not 0<=value<=100: continue
            if mid=='HA-011' and value not in (0,1,2): continue
            if value<0: continue
            high=rule.direction=='HIGH'
            level=('CRITICAL' if (value>=rule.critical if high else value<=rule.critical) else
                   'WARNING' if (value>=rule.warning if high else value<=rule.warning) else 'OK')
            pending.append(((server.casefold(),code,mid,rt,rn.rstrip(' ')),level,captured))
        with self._lock:
            if len(self._states.keys() | {p[0] for p in pending})>self._max:
                raise ValueError('Alert state capacity reached; operator review required.')
            events=[]
            for key,level,captured in pending:
                old=self._states.get(key)
                if old and captured<=old.captured: continue
                sent=old.notified if old else None
                transition=None
                if level=='OK':
                    if old and old.severity!='OK': transition='RECOVERED'
                elif not old or old.severity=='OK': transition='OPEN'
                elif old.severity!=level: transition='CHANGED'
                elif sent is None or now-sent>=self._cooldown: transition='REMINDER'
                if transition:
                    events.append(AlertEvent(key,level,transition,now)); sent=now
                self._states[key]=_State(level,sent,captured)
            return tuple(events)

    def active(self):
        with self._lock:
            return tuple((key,s.severity) for key,s in sorted(self._states.items()) if s.severity!='OK')


def health_findings(local: LocalHealth, repository: RepositoryHealth | None):
    """Stateless findings, separate from metric alert lifecycle."""
    findings=[]
    if local.heartbeat_status!='CURRENT':
        findings.append(('HEARTBEAT','WARNING' if local.heartbeat_status=='STALE' else 'UNKNOWN'))
    if local.disk_status!='OK':
        findings.append(('LOG_VOLUME','WARNING' if local.disk_status=='LOW SPACE' else 'UNKNOWN'))
    if repository is None:
        findings.append(('REPOSITORY','UNKNOWN'))
    else:
        for status,count in repository.status_counts:
            if count and status in ('RUN OVERDUE','COLLECTION ISSUES','STALE','REVIEW REQUIRED','NOT YET COLLECTED'):
                findings.append((status,'WARNING'))
    return tuple(findings)
