"""Real DHCP -> installed monitor -> captured SMTP, including outage/restart."""
from pathlib import Path
import json
import subprocess
import sys
import time

from common import HERE, RUN_ROOT
ROOT = RUN_ROOT

def guest(command):
    return subprocess.check_output([sys.executable, str(HERE/'guest.py'), command], text=True)

def messages():
    return [json.loads(line) for line in (ROOT/'smtp-capture.jsonl').read_text().splitlines()]

def matching(mac):
    return [item for item in messages() if mac in item['body']]

def wait_for(check, seconds=25):
    deadline = time.monotonic()+seconds
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(1)
    raise AssertionError('Timed out waiting for the installed monitor')

first = '02:00:00:26:07:21'
wait_for(lambda: len(matching(first)) == 1)
subprocess.run([sys.executable, str(HERE/'dhcp-client.py'), '--mac', first,
                '--hostname', 'codex-lab-renewed'], check=True)
time.sleep(12)
assert len(matching(first)) == 1, 'Renewal generated a duplicate alert'
print('PASS: real DHCP discovery alerts once; renewed device stays quiet.', flush=True)

outage = '02:00:00:26:07:22'
(ROOT/'smtp-mode.txt').write_text('reject')
try:
    subprocess.run([sys.executable, str(HERE/'dhcp-client.py'), '--mac', outage,
                    '--hostname', 'codex-lab-outage'], check=True)
    wait_for(lambda: outage in guest('cat /conf/dhcpleasealert/state.json'))
    assert not matching(outage), 'Rejected email was unexpectedly accepted'
    guest('configctl dhcpleasealert restart')
    state = json.loads(guest('cat /conf/dhcpleasealert/state.json'))
    assert 'mac:'+outage in state['pending'], 'Pending discovery was lost during restart'
finally:
    (ROOT/'smtp-mode.txt').unlink(missing_ok=True)
guest('configctl dhcpleasealert restart')
wait_for(lambda: len(matching(outage)) == 1)
state = json.loads(guest('cat /conf/dhcpleasealert/state.json'))
assert not state['pending'], 'Delivered message remains in the outbox'
print('PASS: SMTP outage queued the event; restart preserved it; recovery delivered it.', flush=True)
(ROOT/'live-monitor-result.json').write_text(json.dumps({
    'real_dhcp_alert': True, 'renewal_suppressed': True,
    'outage_queued': True, 'restart_preserved_queue': True,
    'recovery_delivered': True}, indent=2)+'\n')
