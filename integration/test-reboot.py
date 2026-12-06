"""Verify normal guest reboot, boot startup, history persistence and no duplicates."""
from pathlib import Path
import json
import socket
import subprocess
import sys
import time

from common import HERE, RUN_ROOT
ROOT = RUN_ROOT
guest = [sys.executable, str(HERE/'guest.py')]
before = json.loads(subprocess.check_output(guest+['cat /conf/dhcpleasealert/state.json'], text=True))
(ROOT/'state-before-reboot.json').write_text(json.dumps(before, indent=2)+'\n')
mail_before = len((ROOT/'smtp-capture.jsonl').read_text().splitlines())
subprocess.run(guest+['shutdown -r now'], check=False)
print('Requested a normal reboot of the isolated guest; waiting for boot startup.', flush=True)
time.sleep(15)
deadline = time.monotonic()+180
while time.monotonic() < deadline:
    try:
        with socket.create_connection(('192.168.1.1', 22), timeout=2):
            pass
        result = subprocess.run(guest+['/usr/local/etc/rc.d/dhcpleasealert onestatus'], capture_output=True, text=True, timeout=20)
        if result.returncode == 0:
            break
    except (OSError, subprocess.TimeoutExpired):
        pass
    time.sleep(4)
else:
    raise AssertionError('Monitor did not start automatically after guest reboot')
after = json.loads(subprocess.check_output(guest+['cat /conf/dhcpleasealert/state.json'], text=True))
assert before['seen'] == after['seen'], 'Device history changed or disappeared across reboot'
assert not after['pending'], 'Unexpected outgoing queue after reboot'
time.sleep(12)
assert len((ROOT/'smtp-capture.jsonl').read_text().splitlines()) == mail_before, 'Reboot caused duplicate emails'
print('PASS: monitor started on boot; device history survived; no duplicate alerts.', flush=True)
(ROOT/'reboot-result.json').write_text(json.dumps({
    'autostart': True, 'history_persisted': True, 'no_duplicate_alerts': True}, indent=2)+'\n')
