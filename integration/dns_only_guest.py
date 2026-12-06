"""Temporary real Kea/DNS-only Dnsmasq setup on the verified disposable guest."""
import json
from pathlib import Path
import re
import subprocess
import sys
import time

action, run_id = sys.argv[1:]
if action not in ('prepare', 'restore') or not re.fullmatch(r'[0-9A-Za-z-]+', run_id):
    raise SystemExit('Invalid lab action/run ID')
root = Path('/root/codex-lab-runs')/run_id/'dns-only'
dns = Path('/usr/local/etc/dnsmasq.conf')
leasefile = Path('/var/db/kea')/('codex-'+run_id+'.csv')


def run(*args):
    return subprocess.run(args, check=True)


def config_php(body):
    run('/usr/local/bin/php', '-r',
        'require_once("util.inc"); require_once("config.inc"); '+body)


def stop_monitor():
    status = subprocess.run(['service', 'dhcpleasealert', 'onestatus'],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if status.returncode == 0:
        run('service', 'dhcpleasealert', 'onestop')


if action == 'prepare':
    if subprocess.run(['pgrep', '-x', 'kea-dhcp4'], stdout=subprocess.DEVNULL).returncode != 1:
        raise SystemExit('Expected no pre-existing Kea DHCPv4 process')
    root.mkdir(mode=0o700, exist_ok=False)
    (root/'dnsmasq.conf').write_bytes(dns.read_bytes())
    # Preserve these sections with OPNsense's own reader/writer, including cache
    # invalidation. The saved serialized configuration stays private in the VM.
    config_php(f'''$saved = ["dnsmasq"=>$config["dnsmasq"],
        "Kea"=>$config["OPNsense"]["Kea"], "alert"=>$config["dhcpleasealert"]];
        if (file_put_contents("{root}/sections", serialize($saved)) === false) {{ exit(1); }}
        chmod("{root}/sections", 0600);
        $config["dnsmasq"]["dhcp_ranges"] = [];
        $config["OPNsense"]["Kea"]["dhcp4"]["general"]["enabled"] = "1";
        $config["dhcpleasealert"]["kea_path"] = "{leasefile}";
        $config["dhcpleasealert"]["dnsmasq_path"] = "{root}/unused-dnsmasq.leases";
        write_config("Temporary isolated DNS-only Dnsmasq/Kea regression");''')
    stop_monitor()
    run('service', 'dnsmasq', 'stop')
    lines = (root/'dnsmasq.conf').read_text().splitlines()
    dns.write_text('\n'.join(line for line in lines if not line.startswith(
        ('dhcp-', 'enable-ra', 'ra-param=')))+'\n')
    run('service', 'dnsmasq', 'start')
    kea = {'Dhcp4': {
        'interfaces-config': {'interfaces': ['hn0'], 'dhcp-socket-type': 'udp'},
        'lease-database': {'type': 'memfile', 'persist': True,
                           'name': str(leasefile), 'lfc-interval': 0},
        'valid-lifetime': 3600,
        'subnet4': [{'id': 1, 'subnet': '192.168.1.0/24',
                     'pools': [{'pool': '192.168.1.190 - 192.168.1.199'}],
                     'relay': {'ip-addresses': ['192.168.1.2']}}]}}
    (root/'kea.json').write_text(json.dumps(kea))
    run('/usr/local/sbin/kea-dhcp4', '-t', str(root/'kea.json'))
    run('/usr/sbin/daemon', '-f', '-o', str(root/'kea.log'), '-p', str(root/'kea.pid'),
        '/usr/local/sbin/kea-dhcp4', '-c', str(root/'kea.json'))
    for _ in range(30):
        if leasefile.exists() and (root/'kea.pid').exists():
            break
        time.sleep(.1)
    else:
        raise RuntimeError('Kea did not create its live lease database')
    run('service', 'dhcpleasealert', 'onestart')
    print('Prepared DNS-only Dnsmasq and real Kea DHCPv4')
else:
    # Each restoration step can be rerun after an interrupted test.
    if not (root/'dnsmasq.conf').exists():
        print('No temporary lab configuration to restore')
        raise SystemExit(0)
    stop_monitor()
    pidfile = root/'kea.pid'
    if pidfile.exists():
        pid = int(pidfile.read_text().strip())
        process = subprocess.run(['ps', '-p', str(pid), '-o', 'command='],
                                 capture_output=True, text=True)
        if process.returncode == 0:
            if str(root/'kea.json') not in process.stdout or 'kea-dhcp4' not in process.stdout:
                raise RuntimeError('Refusing to stop an unrelated process')
            run('kill', '-TERM', str(pid))
            for _ in range(50):
                if subprocess.run(['ps', '-p', str(pid)], stdout=subprocess.DEVNULL).returncode != 0:
                    break
                time.sleep(.1)
            else:
                raise RuntimeError('Test Kea process did not stop')
    if (root/'sections').exists():
        config_php(f'''$saved = unserialize(file_get_contents("{root}/sections"), ["allowed_classes"=>false]);
            $config["dnsmasq"] = $saved["dnsmasq"];
            $config["OPNsense"]["Kea"] = $saved["Kea"];
            $config["dhcpleasealert"] = $saved["alert"];
            write_config("Restore isolated lab after DNS-only regression");''')
    run('service', 'dnsmasq', 'stop')
    dns.write_bytes((root/'dnsmasq.conf').read_bytes())
    run('service', 'dnsmasq', 'start')
    run('service', 'dhcpleasealert', 'onestart')
    print('Restored previous DHCP and plugin settings')
