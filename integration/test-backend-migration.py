"""Runtime adapter/migration checks using controlled Kea and ISC lease fixtures.

These exercise the installed monitor and GUI, not the Kea/ISC server daemons.
"""
from pathlib import Path
import json
import subprocess
import sys
import time
from web import Session, Form

from common import HERE, RUN_ROOT
ROOT = RUN_ROOT
guest = [sys.executable, str(HERE/'guest.py')]
session = Session()
page = '/services_dhcpleasealert.php'
header = 'address,hwaddr,client_id,valid_lifetime,expire,subnet_id,fqdn_fwd,fqdn_rev,hostname,state\n'
known = '02:00:00:26:07:21'
kea_new = '02:00:00:26:07:23'
isc_new = '02:00:00:26:07:24'

def count():
    return len((ROOT/'smtp-capture.jsonl').read_text().splitlines())

def upload(name, contents):
    path = ROOT/name
    path.write_text(contents)
    subprocess.run(guest+['--put', str(path), '/tmp/codex-fixtures/'+name], check=True)

def choose(backend):
    form = Form(session.get(page))
    form.fields.update(backend=backend, kea_path='/tmp/codex-fixtures/kea.csv',
                       isc_path='/tmp/codex-fixtures/isc.leases', enabled='1', save='1')
    assert 'Settings saved.' in session.post(page, form.fields)

def wait_alert(mac):
    end = time.monotonic()+30
    while time.monotonic() < end:
        messages = [json.loads(line) for line in (ROOT/'smtp-capture.jsonl').read_text().splitlines()]
        if sum(mac in message['body'] for message in messages) == 1:
            return
        time.sleep(1)
    raise AssertionError('No alert for '+mac)

def row(mac, address):
    return f'{address},{mac},,3600,{int(time.time())+3600},1,0,0,fixture,0\n'

def block(mac, address):
    return f'lease {address} {{ ends never; binding state active; hardware ethernet {mac}; client-hostname "fixture"; }}\n'

subprocess.run(guest+['mkdir -p /tmp/codex-fixtures'], check=True)
try:
    upload('kea.csv', header+row(known, '192.168.1.188'))
    before = count()
    choose('kea')
    time.sleep(12)
    assert count() == before, 'Known MAC alerted after switching to Kea format'
    upload('kea.csv', header+row(known, '192.168.1.188')+row(kea_new, '192.168.1.189'))
    wait_alert(kea_new)
    upload('isc.leases', block(known, '192.168.1.188')+block(kea_new, '192.168.1.189'))
    before = count()
    choose('isc')
    time.sleep(12)
    assert count() == before, 'Known MAC alerted after switching to ISC format'
    upload('isc.leases', block(known, '192.168.1.188')+block(kea_new, '192.168.1.189')+block(isc_new, '192.168.1.190'))
    wait_alert(isc_new)
    print('PASS: runtime Kea/ISC adapters alert for unseen MACs and retain history across format migration.', flush=True)
    (ROOT/'migration-result.json').write_text(json.dumps({
        'kea_fixture_adapter': True, 'isc_fixture_adapter': True,
        'migration_deduplicated': True, 'actual_kea_isc_servers_tested': False}, indent=2)+'\n')
finally:
    choose('auto')
