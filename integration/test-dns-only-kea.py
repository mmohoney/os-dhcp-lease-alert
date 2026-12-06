"""Real Kea lease -> Automatic monitor -> captured SMTP with DNS-only Dnsmasq."""
import json
import subprocess
import sys
import time
from common import HERE, RUN_ROOT

run_id = RUN_ROOT.name
remote = '/root/codex-lab-runs/'+run_id+'/dns-only-guest.py'
guest_command = [sys.executable, str(HERE/'guest.py')]


def guest(command):
    return subprocess.check_output(guest_command+[command], text=True)


def matching(mac):
    messages = [json.loads(line) for line in (RUN_ROOT/'smtp-capture.jsonl').read_text().splitlines()]
    return [message for message in messages if mac in message['body']]


def client(mac):
    subprocess.run([sys.executable, str(HERE/'dhcp-client.py'), '--mac', mac,
                    '--hostname', 'codex-kea-regression'], check=True)


subprocess.run(guest_command+['--put', str(HERE/'dns_only_guest.py'), remote], check=True)
try:
    print(guest('/usr/local/bin/python3 '+remote+' prepare '+run_id), end='')
    # Assert the installed monitor selects only Kea using the saved real config.
    inspection = guest('''/usr/local/bin/python3 -c 'import runpy; m=runpy.run_path("/usr/local/opnsense/scripts/dhcpleasealert/monitor.py"); c=m["load_config"](); assert c["enabled"]; assert [n for n,p in c["sources"]] == ["kea"]; print("Automatic selected only Kea")' ''')
    print(inspection, end='')
    mac = '02:00:00:26:07:31'
    client(mac)
    deadline = time.monotonic()+35
    while time.monotonic() < deadline and not matching(mac):
        time.sleep(1)
    assert len(matching(mac)) == 1, 'Expected one real Kea discovery email'
    assert 'DHCP server: kea' in matching(mac)[0]['body']
    client(mac)
    guest('configctl dhcpleasealert restart')
    time.sleep(12)
    assert len(matching(mac)) == 1, 'Renewal/restart generated a duplicate'
    result = {'real_kea_dhcp': True, 'dnsmasq_dns_only': True,
              'automatic_selected_only_kea': True, 'new_device_alert': True,
              'renewal_restart_suppressed': True}
    print('PASS: DNS-only Dnsmasq did not block real Kea discovery; renewal/restart stayed quiet.')
finally:
    print(guest('/usr/local/bin/python3 '+remote+' restore '+run_id), end='')
(RUN_ROOT/'dns-only-kea-result.json').write_text(json.dumps(result, indent=2)+'\n')
