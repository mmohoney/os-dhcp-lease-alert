"""Exercise the actual installed plugin's authenticated settings form."""
from pathlib import Path
import json
import time
from web import Session, Form

from common import HERE, RUN_ROOT
ROOT = RUN_ROOT
session = Session()
page = '/services_dhcpleasealert.php'
form = Form(session.get(page))
assert 'smtp_host' in form.fields and 'passwordfld' not in form.fields, 'Plugin page unavailable'
form.fields.update(backend='auto', interval='10', smtp_host='192.168.1.2', smtp_port='2525',
                   tls='plain', username='', password='', sender='lab-firewall@example.invalid',
                   recipients='lab-admin@example.invalid', dnsmasq_path='/var/db/dnsmasq.leases',
                   kea_path='/var/db/kea/kea-leases4.csv', isc_path='/var/dhcpd/var/db/dhcpd.leases', save='1')
form.fields.pop('enabled', None)
response = session.post(page, form.fields)
assert 'Settings saved.' in response, 'Saving plugin settings failed'
for _ in range(2):
    form = Form(session.get(page))
    response = session.post(page, dict(form.fields, test='1'))
    assert 'Test email accepted by SMTP server.' in response, 'SMTP test action failed'
messages = [json.loads(line) for line in (ROOT/'smtp-capture.jsonl').read_text().splitlines()]
tests = [message for message in messages if message['subject'] == 'DHCP Lease Alert test']
assert len(tests) >= 2, 'Test messages did not reach the SMTP capture service'
assert tests[-2]['message_id'] != tests[-1]['message_id'], 'Test IDs were reused'
form = Form(session.get(page))
response = session.post(page, dict(form.fields, enabled='1', save='1'))
assert 'Settings saved.' in response, 'Enabling monitoring failed'
before = len(messages)
time.sleep(12)
after = len((ROOT/'smtp-capture.jsonl').read_text().splitlines())
assert after == before, 'The existing baseline device unexpectedly generated an alert'
print(json.dumps({'settings_saved': True, 'smtp_tests_captured': 2,
                  'test_message_ids_unique': True, 'baseline_silent': True}, indent=2))
