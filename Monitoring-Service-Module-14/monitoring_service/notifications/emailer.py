"""Explicit SMTP delivery; no network activity during import or preview."""
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import make_msgid
from datetime import timedelta
import os
import re
import ssl
import smtplib
from ..alerts.rules import AlertEvent

_ADDR = re.compile(r'[A-Za-z0-9.!#$%&\'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}\Z')
_HOST = re.compile(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}\Z')
_ENV = re.compile(r'[A-Z][A-Z0-9_]{0,127}\Z')

def _address(value):
    return isinstance(value,str) and len(value)<=254 and _ADDR.fullmatch(value) is not None

@dataclass(frozen=True)
class SMTPSettings:
    host: str
    port: int
    sender: str
    recipients: tuple[str, ...]
    security: str = 'STARTTLS'
    timeout: int = 15
    enabled: bool = False
    username_env: str | None = None
    password_env: str | None = None

    def __post_init__(self):
        if (not isinstance(self.host,str) or not _HOST.fullmatch(self.host)
            or type(self.port) is not int or not 1<=self.port<=65535
            or not _address(self.sender) or not isinstance(self.recipients,tuple)
            or not 1<=len(self.recipients)<=50 or not all(_address(a) for a in self.recipients)
            or len({a.casefold() for a in self.recipients})!=len(self.recipients)
            or self.security not in ('STARTTLS','TLS') or type(self.timeout) is not int
            or not 1<=self.timeout<=60 or type(self.enabled) is not bool
            or (self.username_env is None)!=(self.password_env is None)
            or any(x is not None and (not isinstance(x,str) or not _ENV.fullmatch(x)) for x in (self.username_env,self.password_env))):
            raise ValueError('Invalid SMTP settings.')

@dataclass(frozen=True)
class DeliveryResult:
    status: str
    message_id: str | None


def preview(settings: SMTPSettings, events):
    """Fixed subject; plain text only; no raw SQL or exception strings."""
    events=tuple(events)
    if not 1<=len(events)<=100: raise ValueError('Expected 1 to 100 alert events.')
    lines=['SQL Server Monitoring Service — alert summary','']
    for e in events:
        if (not isinstance(e,AlertEvent) or e.severity not in ('WARNING','CRITICAL','OK')
            or e.transition not in ('OPEN','CHANGED','REMINDER','RECOVERED')
            or (e.severity=='OK')!=(e.transition=='RECOVERED')
            or e.observed_at.utcoffset()!=timedelta(0) or len(e.key)!=5
            or any(not isinstance(s,str) or not s or len(s)>256 or any(ord(c)<32 or ord(c)==127 for c in s) for s in e.key)):
            raise ValueError('Invalid alert event.')
        server,collector,metric,resource_type,resource=e.key
        lines.extend([f'{e.severity} / {e.transition} | {e.observed_at.isoformat()}',
                      f'Server: {server} | Collector: {collector} | Metric: {metric}',
                      f'Resource: {resource_type} / {resource}',''])
    msg=EmailMessage(); msg['Subject']='SQL Server monitoring alert summary'
    msg['From']=settings.sender; msg['To']=', '.join(settings.recipients)
    msg['Message-ID']=make_msgid(domain=settings.sender.split('@')[1]); msg.set_content('\n'.join(lines))
    return msg


def deliver(settings: SMTPSettings, events, *, authorized=False, application_email_enabled=False):
    """One explicit attempt. Never retry after SMTP DATA might have started."""
    if not (settings.enabled is True and authorized is True and application_email_enabled is True):
        return DeliveryResult('DISABLED',None)
    msg=preview(settings,events); mid=str(msg['Message-ID']); client=None; started=False
    try:
        credentials=None
        if settings.username_env:
            credentials=(os.environ.get(settings.username_env),os.environ.get(settings.password_env))
            if not all(credentials): return DeliveryResult('CONFIGURATION_ERROR',mid)
        context=ssl.create_default_context()
        if settings.security=='TLS':
            client=smtplib.SMTP_SSL(settings.host,settings.port,timeout=settings.timeout,context=context)
        else:
            client=smtplib.SMTP(settings.host,settings.port,timeout=settings.timeout)
            client.ehlo(); client.starttls(context=context); client.ehlo()
        if credentials: client.login(*credentials)
        started=True
        refused=client.send_message(msg,from_addr=settings.sender,to_addrs=settings.recipients)
        return DeliveryResult('PARTIAL_ACCEPTANCE' if refused else 'ACCEPTED',mid)
    except smtplib.SMTPRecipientsRefused:
        return DeliveryResult('REJECTED',mid)
    except (OSError,smtplib.SMTPException,ValueError):
        return DeliveryResult('UNKNOWN' if started else 'FAILED_BEFORE_SEND',mid)
    finally:
        if client is not None:
            try: client.close()
            except (OSError,smtplib.SMTPException): pass
