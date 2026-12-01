import unittest
from unittest.mock import patch
from dataclasses import replace
from datetime import datetime,timezone
from monitoring_service.alerts.rules import AlertEvent
from monitoring_service.notifications import SMTPSettings,preview,deliver
import smtplib

class EmailTests(unittest.TestCase):
    def setUp(self):
        self.s=SMTPSettings('smtp.example.invalid',587,'dba@example.invalid',('ops@example.invalid',))
        self.e=AlertEvent(('sql01','COL-03','CPU-003','INSTANCE','sql01'),'WARNING','OPEN',datetime.now(timezone.utc))
    def test_preview(self):
        self.assertIn('CPU-003',preview(self.s,[self.e]).get_content())
    def test_disabled(self):
        with patch('smtplib.SMTP') as m:
            self.assertEqual(deliver(self.s,[self.e],authorized=True,application_email_enabled=True).status,'DISABLED'); m.assert_not_called()
    def test_app_gate(self):
        self.assertEqual(deliver(replace(self.s,enabled=True),[self.e],authorized=True).status,'DISABLED')
    def test_authorization(self):
        self.assertEqual(deliver(replace(self.s,enabled=True),[self.e],application_email_enabled=True).status,'DISABLED')
    def test_injection(self):
        with self.assertRaises(ValueError): replace(self.s,sender='x@example.invalid\nBcc: evil@example.invalid')
    def test_duplicate(self):
        with self.assertRaises(ValueError): replace(self.s,recipients=('ops@example.invalid','OPS@example.invalid'))
    def test_no_plaintext(self):
        with self.assertRaises(ValueError): replace(self.s,security='NONE')
    def test_empty(self):
        with self.assertRaises(ValueError): preview(self.s,[])
    def send(self): return deliver(replace(self.s,enabled=True),[self.e],authorized=True,application_email_enabled=True)
    @patch('smtplib.SMTP')
    def test_starttls(self,m):
        c=m.return_value;c.send_message.return_value={};self.assertEqual(self.send().status,'ACCEPTED');c.starttls.assert_called_once();c.close.assert_called_once()
    @patch('smtplib.SMTP')
    def test_partial(self,m):
        m.return_value.send_message.return_value={'x':(550,b'private')};self.assertEqual(self.send().status,'PARTIAL_ACCEPTANCE')
    @patch('smtplib.SMTP')
    def test_unknown(self,m):
        m.return_value.send_message.side_effect=OSError('private');self.assertEqual(self.send().status,'UNKNOWN');m.return_value.send_message.assert_called_once()
    @patch('smtplib.SMTP')
    def test_tls_failure(self,m):
        m.return_value.starttls.side_effect=smtplib.SMTPException('private');self.assertEqual(self.send().status,'FAILED_BEFORE_SEND');m.return_value.send_message.assert_not_called()
    @patch('smtplib.SMTP_SSL')
    def test_implicit_tls(self,m):
        m.return_value.send_message.return_value={};self.assertEqual(deliver(replace(self.s,enabled=True,security='TLS',port=465),[self.e],authorized=True,application_email_enabled=True).status,'ACCEPTED')
    @patch('smtplib.SMTP')
    def test_missing_credentials(self,m):
        s=replace(self.s,enabled=True,username_env='DBA_TEST_MISSING_USER',password_env='DBA_TEST_MISSING_PASSWORD')
        with patch.dict('os.environ',{},clear=True): self.assertEqual(deliver(s,[self.e],authorized=True,application_email_enabled=True).status,'CONFIGURATION_ERROR')
        m.assert_not_called()
