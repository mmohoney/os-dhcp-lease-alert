import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

SOURCE = Path(__file__).resolve().parents[1] / 'src/opnsense/scripts/dhcpleasealert/monitor.py'
spec = importlib.util.spec_from_file_location('monitor', SOURCE)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
NOW = 1800000000
MAC = 'aa:bb:cc:dd:ee:01'
HEADER = 'address,hwaddr,client_id,valid_lifetime,expire,subnet_id,fqdn_fwd,fqdn_rev,hostname,state\n'


def row(mac=MAC, expiry=NOW+3600, state=0, life=3600):
    return f'192.0.2.5,{mac},,{life},{expiry},1,0,0,laptop,{state}\n'


def lease(mac=MAC):
    return m.record('192.0.2.5', mac, 'laptop', 'dnsmasq', NOW+3600)


class MonitorTests(unittest.TestCase):
    def test_dnsmasq_expired_ipv6_infinite(self):
        text = (f'{NOW+30} {MAC} 192.0.2.5 laptop *\n'
                f'{NOW-1} aa:bb:cc:dd:ee:02 192.0.2.6 old *\n'
                '0 aa:bb:cc:dd:ee:03 192.0.2.7 infinite *\n'
                f'{NOW+30} 1234 2001:db8::1 v6 00:01:02\n'
                'duid 00:01:02:03\n')
        self.assertEqual(len(m.dnsmasq(text, NOW)), 2)

    def test_kea_latest_release_wins(self):
        self.assertEqual(m.kea([HEADER+row(), HEADER+row(life=0)], NOW), [])

    def test_kea_declined_expired_ignored(self):
        for text in (row(state=1), row(state=2), row(expiry=NOW-1)):
            self.assertEqual(m.kea([HEADER+text], NOW), [])

    def test_kea_rotated_files_and_completed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)/'leases.csv'
            base.write_text(HEADER)
            Path(str(base)+'.2').write_text(HEADER+row())
            self.assertEqual(len(m.read_source('kea', str(base), NOW)), 1)
            Path(str(base)+'.1').write_text(HEADER+row(life=0))
            self.assertEqual(m.read_source('kea', str(base), NOW), [])
            Path(str(base)+'.completed').write_text(HEADER+row(mac='aa:bb:cc:dd:ee:09'))
            self.assertEqual(m.read_source('kea', str(base), NOW)[0]['mac'], 'aa:bb:cc:dd:ee:09')

    def test_isc_latest_state_and_nested_handlers(self):
        block = f'''lease 192.0.2.5 {{
          ends never; binding state active; next binding state free;
          hardware ethernet {MAC}; client-hostname "a}}b";
          on expiry {{ execute("ignored"); }}
        }}'''
        self.assertEqual(m.isc(block, NOW)[0]['hostname'], 'a}b')
        self.assertEqual(m.isc(block+'lease 192.0.2.5 { binding state free; }', NOW), [])

    def test_isc_utc_and_epoch_expiration(self):
        for ends in ('3 2020/01/01 00:00:00', f'epoch {NOW-1}'):
            self.assertEqual(m.isc(f'lease 192.0.2.5 {{ ends {ends}; binding state active; hardware ethernet {MAC}; }}', NOW), [])

    def test_incomplete_inputs_fail(self):
        for parse, value in ((m.dnsmasq, '123 a b'), (m.isc, 'lease 192.0.2.5 { ends never;')):
            with self.assertRaises(ValueError):
                parse(value, NOW)
        with self.assertRaises(ValueError):
            m.kea([HEADER+'192.0.2.5,aa'], NOW)

    def test_identity_matches_across_backends(self):
        self.assertEqual(m.identity(MAC.upper()), m.identity('', '01:'+MAC))
        self.assertIsNone(m.identity('00:00:00:00:00:00'))
        self.assertNotEqual(m.identity('', 'ff:01:ab'), m.identity('', 'ff:02:ab'))

    def test_silent_baseline_renewals_and_migration(self):
        state = {'initialized': False, 'seen': {}, 'pending': {}}
        self.assertTrue(m.discover(state, [lease()], NOW))
        self.assertFalse(state['pending'])
        migrated = dict(lease(), backend='kea', address='192.0.2.99')
        self.assertFalse(m.discover(state, [migrated], NOW+30))
        m.discover(state, [lease('aa:bb:cc:dd:ee:02')], NOW+60)
        self.assertEqual(len(state['pending']), 1)

    def test_smtp_failure_survives_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            filename = Path(tmp)/'state.json'
            state = m.load_state(filename)
            m.discover(state, [], NOW)
            m.discover(state, [lease()], NOW+30)
            m.save_state(filename, state)
            sender = MagicMock(side_effect=OSError('offline'))
            with self.assertRaises(OSError):
                m.deliver(state, filename, {}, sender)
            restarted = m.load_state(filename)
            self.assertEqual(len(restarted['pending']), 1)
            m.deliver(restarted, filename, {}, MagicMock())
            self.assertFalse(m.load_state(filename)['pending'])
            self.assertEqual(len(m.load_state(filename)['seen']), 1)

    def test_cycle_missing_source_does_not_initialize(self):
        with tempfile.TemporaryDirectory() as tmp:
            filename = Path(tmp)/'state.json'
            with self.assertRaises(FileNotFoundError):
                m.cycle({'sources': [('dnsmasq', str(Path(tmp)/'missing'))]}, filename, NOW)
            self.assertFalse(filename.exists())

    def test_corrupt_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            filename = Path(tmp)/'state.json'
            filename.write_text('{')
            with self.assertRaises(ValueError):
                m.load_state(filename)

    def test_automatic_backend_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            filename = Path(tmp)/'config.xml'
            filename.write_text('''<opnsense><dnsmasq><enable>1</enable>
            <dhcp_ranges><start_addr>192.0.2.10</start_addr></dhcp_ranges></dnsmasq>
            <OPNsense><Kea><dhcp4><general><enabled>1</enabled></general></dhcp4></Kea></OPNsense>
            <dhcpd><lan><enable/></lan></dhcpd></opnsense>''')
            self.assertEqual([s[0] for s in m.load_config(filename)['sources']], ['dnsmasq', 'kea', 'isc'])

    def test_automatic_dnsmasq_requires_enabled_ipv4_range(self):
        with tempfile.TemporaryDirectory() as tmp:
            filename = Path(tmp)/'config.xml'
            for enabled, ranges, expected in (
                    ('1', '', []),
                    ('1', '<dhcp_ranges><start_addr/></dhcp_ranges>', []),
                    ('1', '<dhcp_ranges><start_addr>2001:db8::10</start_addr></dhcp_ranges>', []),
                    ('0', '<dhcp_ranges><start_addr>192.0.2.10</start_addr></dhcp_ranges>', []),
                    ('1', '<dhcp_ranges><start_addr>192.0.2.10</start_addr><mode>static</mode></dhcp_ranges>', ['dnsmasq']),
                    ('1', '<dhcp_ranges><start_addr>2001:db8::10</start_addr></dhcp_ranges>'
                          '<dhcp_ranges><start_addr>192.0.2.10</start_addr></dhcp_ranges>', ['dnsmasq'])):
                with self.subTest(enabled=enabled, ranges=ranges):
                    filename.write_text(f'<opnsense><dnsmasq><enable>{enabled}</enable>{ranges}</dnsmasq></opnsense>')
                    self.assertEqual([s[0] for s in m.load_config(filename)['sources']], expected)

    def test_dns_only_dnsmasq_does_not_block_other_backends(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            filename = root/'config.xml'
            for backend, server, initial, updated in (
                    ('kea', '<OPNsense><Kea><dhcp4><general><enabled>1</enabled></general></dhcp4></Kea></OPNsense>',
                     HEADER, HEADER+row()),
                    ('isc', '<dhcpd><lan><enable/></lan></dhcpd>', '',
                     f'lease 192.0.2.5 {{ ends never; binding state active; hardware ethernet {MAC}; }}')):
                with self.subTest(backend=backend):
                    leases = root/(backend+'.leases')
                    leases.write_text(initial)
                    filename.write_text(f'''<opnsense><dnsmasq><enable>1</enable></dnsmasq>{server}
                    <dhcpleasealert><dnsmasq_path>{root/'missing.leases'}</dnsmasq_path>
                    <{backend}_path>{leases}</{backend}_path></dhcpleasealert></opnsense>''')
                    cfg = m.load_config(filename)
                    statefile = root/(backend+'-state.json')
                    sender = MagicMock()
                    m.cycle(cfg, statefile, NOW, sender)
                    sender.assert_not_called()
                    leases.write_text(updated)
                    m.cycle(cfg, statefile, NOW+30, sender)
                    sender.assert_called_once()
                    self.assertEqual(sender.call_args.args[1][0]['identity'], 'mac:'+MAC)
                    self.assertFalse(m.load_state(statefile)['pending'])
                    m.cycle(cfg, statefile, NOW+60, sender)
                    sender.assert_called_once()

    def test_explicit_dnsmasq_selection_without_configured_range(self):
        with tempfile.TemporaryDirectory() as tmp:
            filename = Path(tmp)/'config.xml'
            filename.write_text('''<opnsense><dhcpleasealert><backend>dnsmasq</backend>
            <dnsmasq_path>/custom/leases</dnsmasq_path></dhcpleasealert></opnsense>''')
            self.assertEqual(m.load_config(filename)['sources'], [('dnsmasq', '/custom/leases')])

    def test_starttls_certificate_verification_and_auth(self):
        cfg = {'smtp_host': 'smtp.example.com', 'smtp_port': '587', 'sender': 'fw@example.com',
               'recipients': 'admin@example.com', 'label': 'fw', 'tls': 'starttls',
               'username': 'user', 'password': 'secret'}
        with patch.object(m.smtplib, 'SMTP') as factory:
            server = factory.return_value.__enter__.return_value
            server.send_message.return_value = {}
            m.send_mail(cfg, [dict(lease(), first_seen='now')])
            context = server.starttls.call_args.kwargs['context']
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, m.ssl.CERT_REQUIRED)
            server.login.assert_called_once_with('user', 'secret')
            self.assertEqual(server.send_message.call_count, 1)
        with self.assertRaises(ValueError):
            m.validate_mail(dict(cfg, tls='plain'))
        with self.assertRaises(ValueError):
            m.validate_mail(dict(cfg, sender='fw@example.com\r\nBcc: stolen@example.com'))

    def test_partial_recipient_failure_keeps_queue(self):
        cfg = {'smtp_host': 'smtp.example.com', 'sender': 'fw@example.com',
               'recipients': 'a@example.com,b@example.com', 'label': 'fw'}
        with patch.object(m.smtplib, 'SMTP') as factory:
            server = factory.return_value.__enter__.return_value
            server.send_message.return_value = {'b@example.com': (550, b'refused')}
            with self.assertRaises(m.smtplib.SMTPException):
                m.send_mail(cfg, [])

    def test_each_test_email_has_a_fresh_message_id(self):
        cfg = {'smtp_host': 'smtp.example.com', 'sender': 'fw@example.com',
               'recipients': 'a@example.com', 'label': 'fw'}
        with patch.object(m.smtplib, 'SMTP') as factory:
            server = factory.return_value.__enter__.return_value
            server.send_message.return_value = {}
            m.send_mail(cfg, [], test=True)
            m.send_mail(cfg, [], test=True)
            messages = [call.args[0] for call in server.send_message.call_args_list]
            self.assertNotEqual(messages[0]['Message-ID'], messages[1]['Message-ID'])


if __name__ == '__main__':
    unittest.main()
