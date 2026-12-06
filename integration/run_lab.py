"""Repeatable isolated appliance tests. Default invocation only prints a plan."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import tarfile
import time
import uuid

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
VM = 'Codex-OPNsense-Plugin-Lab'
VM_ID = '8974b3df-54af-4537-9056-1979024157d3'


def validate_vm(info, lab):
    expected = (lab / 'vm' / VM).resolve()
    if (info['Name'] != VM or info['Id'].lower() != VM_ID
            or Path(info['Path']).resolve() != expected):
        raise RuntimeError('VM identity/path does not match the dedicated lab')
    expected_nics = {
        ('Codex-OPNsense-Lab-LAN', 'Internal', '00155D003205'),
        ('Codex-OPNsense-Lab-WAN', 'Private', '00155D003206'),
    }
    actual = {(n['Switch'], n['Type'], n['Mac']) for n in info['Nics']}
    if len(info['Nics']) != 2 or actual != expected_nics:
        raise RuntimeError('Lab network isolation changed; refusing to start')
    if info['State'] not in ('Saved', 'Off'):
        raise RuntimeError('Lab must initially be Saved or Off')


def make_archive(destination):
    # Only installation inputs, never Git metadata, runtime data or signing keys.
    with tarfile.open(destination, 'w:gz') as archive:
        files = [REPO / name for name in ('install.sh', 'uninstall.sh', 'LICENSE')]
        files += sorted((REPO / 'src').rglob('*'))
        for path in files:
            if path.is_symlink():
                raise RuntimeError('Source symlinks are not accepted: ' + str(path))
            if path.is_file():
                archive.add(path, arcname=path.relative_to(REPO).as_posix(), recursive=False)


class Runner:
    def __init__(self, args):
        self.args = args
        self.lab = args.lab_root.resolve()
        if self.lab == REPO or REPO in self.lab.parents:
            raise RuntimeError('Lab runtime files must be outside the source checkout')
        self.run_id = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + uuid.uuid4().hex[:8]
        self.out = self.lab / 'results' / self.run_id
        self.env = dict(os.environ, OPNSENSE_LAB_ROOT=str(self.lab), OPNSENSE_LAB_RUN_DIR=str(self.out))
        self.env['PYTHONDONTWRITEBYTECODE'] = '1'
        if args.repository_dir:
            self.env['OPNSENSE_LAB_PACKAGE_DIR'] = str(args.repository_dir.resolve())
        self.service = None
        self.owned_vm = False
        self.result = {'run_id': self.run_id, 'mode': args.mode, 'suite': args.suite, 'stages': []}

    def command(self, argv, timeout=240):
        with (self.out / 'commands.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(argv) + '\n')
        result = subprocess.run(argv, env=self.env, capture_output=True, text=True, timeout=timeout)
        with (self.out / 'output.log').open('a', encoding='utf-8') as stream:
            stream.write('\n$ ' + repr(argv) + '\n' + result.stdout + result.stderr)
        if result.returncode:
            raise RuntimeError(f'Command failed ({result.returncode}); see {self.out / "output.log"}')
        return result.stdout

    def ps(self, script):
        return self.command([self.args.powershell, '-NoProfile', '-NonInteractive', '-Command',
                             "$ErrorActionPreference='Stop'; " + script])

    def guest(self, command):
        return self.command([sys.executable, str(HERE / 'guest.py'), command])

    def put(self, local, remote):
        self.command([sys.executable, str(HERE / 'guest.py'), '--put', str(local), remote])

    def stage(self, name, action):
        print(name, flush=True)
        started = time.monotonic()
        record = {'name': name, 'passed': False}
        self.result['stages'].append(record)
        try:
            action()
            record['passed'] = True
        finally:
            record['seconds'] = round(time.monotonic() - started, 2)

    def helper(self, name, *args):
        return self.command([sys.executable, str(HERE / name), *args])

    def wait_ssh(self):
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            try:
                self.guest('true')
                return
            except (RuntimeError, subprocess.TimeoutExpired):
                time.sleep(3)
        raise RuntimeError('Verified lab SSH did not become ready')

    def start_capture(self):
        # Refuse occupied ports rather than accidentally using a stale SMTP sink.
        for port in (2525, 8000):
            with socket.socket() as probe:
                probe.bind(('192.168.1.2', port))
        self.capture_log = (self.out / 'services.log').open('w', encoding='utf-8')
        self.service = subprocess.Popen([sys.executable, str(HERE / 'services.py')],
            env=self.env, stdout=self.capture_log, stderr=subprocess.STDOUT)
        for _ in range(50):
            if self.service.poll() is not None:
                raise RuntimeError('Capture services failed to start')
            try:
                with socket.create_connection(('192.168.1.2', 2525), timeout=.2):
                    pass
                return
            except OSError:
                time.sleep(.1)
        raise RuntimeError('SMTP capture readiness timed out')

    def install(self):
        remote = '/root/codex-lab-runs/' + self.run_id
        self.remote = remote
        self.put(HERE / 'prepare_guest.py', '/tmp/codex-prepare.py')
        self.guest('/usr/local/bin/python3 /tmp/codex-prepare.py ' + self.run_id)
        if self.args.mode == 'Source':
            archive = self.out / 'source.tar.gz'
            make_archive(archive)
            self.result['source_archive_sha256'] = hashlib.sha256(archive.read_bytes()).hexdigest()
            self.put(archive, remote + '/source.tar.gz')
            self.guest(f'mkdir {remote}/source && tar -xzf {remote}/source.tar.gz -C {remote}/source')
            self.guest('if pkg info -e os-dhcp-lease-alert; then pkg delete -y os-dhcp-lease-alert; fi')
            self.guest(f'cd {remote}/source && sh install.sh')
        else:
            # A preceding Source run leaves unowned plugin files. Remove only
            # that manual installation before switching to a managed package.
            self.put(REPO / 'uninstall.sh', remote + '/uninstall-source.sh')
            self.guest('if ! pkg info -e os-dhcp-lease-alert && '
                       'test -f /usr/local/etc/rc.d/dhcpleasealert; then sh '
                       + remote + '/uninstall-source.sh; fi')
            if self.args.upgrade_from:
                self.put(self.args.upgrade_from, remote + '/previous.pkg')
                # Old releases may retain SSH streams in their daemon process.
                # Redirect the package script's streams to a persistent guest log.
                self.guest('pkg add -f ' + remote + '/previous.pkg >' + remote
                    + '/previous-install.log 2>&1 </dev/null; status=$?; cat '
                    + remote + '/previous-install.log; exit "$status"')
                self.result['upgrade_from_version'] = self.guest('pkg query %v os-dhcp-lease-alert').strip()
            self.put(self.args.package, remote + '/plugin.pkg')
            self.guest('pkg add -f ' + remote + '/plugin.pkg')
            self.guest('pkg check -s os-dhcp-lease-alert')
            self.result['installed_package_version'] = self.guest('pkg query %v os-dhcp-lease-alert').strip()
            if self.args.upgrade_from:
                old = shlex.quote(self.result['upgrade_from_version'])
                new = shlex.quote(self.result['installed_package_version'])
                if self.guest(f'pkg version -t {old} {new}').strip() != '<':
                    raise AssertionError('Expected a version increase in the package upgrade test')

    def lifecycle(self):
        before = json.loads(self.guest('cat /conf/dhcpleasealert/state.json'))
        count = len((self.out / 'smtp-capture.jsonl').read_text().splitlines())
        if self.args.mode == 'Source':
            self.guest(f'cd {self.remote}/source && sh uninstall.sh')
        else:
            self.guest('pkg delete -y os-dhcp-lease-alert')
        self.guest('test ! -e /usr/local/etc/rc.d/dhcpleasealert')
        self.guest('test ! -e /var/run/dhcpleasealert.pid')
        retained = json.loads(self.guest('cat /conf/dhcpleasealert/state.json'))
        if retained['seen'] != before['seen']:
            raise AssertionError('Uninstall lost history')
        if self.args.mode == 'Source':
            self.guest(f'cd {self.remote}/source && sh install.sh')
        else:
            self.guest('pkg add ' + self.remote + '/plugin.pkg')
            self.guest('pkg check -s os-dhcp-lease-alert')
        self.guest('/usr/local/etc/rc.d/dhcpleasealert onestatus')
        time.sleep(12)
        after = json.loads(self.guest('cat /conf/dhcpleasealert/state.json'))
        if after['seen'] != before['seen'] or count != len((self.out / 'smtp-capture.jsonl').read_text().splitlines()):
            raise AssertionError('Reinstall lost history or generated duplicate emails')

    def signed_repository(self):
        bootstrap = next(self.args.repository_dir.glob('os-dhcp-lease-alert-repo-*.pkg'))
        self.result['bootstrap_sha256'] = hashlib.sha256(bootstrap.read_bytes()).hexdigest()
        self.put(bootstrap, self.remote + '/bootstrap.pkg')
        self.guest('pkg add -f ' + self.remote + '/bootstrap.pkg')
        expected = ''.join((REPO/'repo.pub').read_text().split())
        actual = ''.join(self.guest('cat /usr/local/etc/pkg/keys/dhcpleasealert.pub').split())
        if expected != actual:
            raise AssertionError('Bootstrap public key differs from committed trust anchor')
        conf = self.out/'signed-lab.conf'
        conf.write_text('dhcpleasealert: ' + json.dumps({
            'url': 'http://192.168.1.2:8000', 'enabled': True,
            'signature_type': 'pubkey', 'pubkey': '/usr/local/etc/pkg/keys/dhcpleasealert.pub'}))
        self.guest('mkdir ' + self.remote + '/repos')
        self.put(conf, self.remote + '/repos/dhcpleasealert.conf')
        pkg = 'pkg -o REPOS_DIR=' + self.remote + '/repos '
        self.guest(pkg + 'update -f -r dhcpleasealert')
        self.guest(pkg + 'install -fy -r dhcpleasealert os-dhcp-lease-alert')
        self.guest('pkg check -s os-dhcp-lease-alert')
        if self.guest('pkg query %v os-dhcp-lease-alert').strip() != self.result['installed_package_version']:
            raise AssertionError('Repository installed a different version from the tested package')
        self.helper('test-repository-trust.py')
        self.result['signed_repository_install'] = True
        self.result['wrong_key_rejected'] = True

    def cleanup(self):
        try:
            if self.owned_vm:
                self.ps(f"Save-VM -Name '{VM}'; Get-VM -Name '{VM}' | Select-Object Name,@{{n='State';e={{[string]$_.State}}}},MemoryAssigned | ConvertTo-Json")
        finally:
            if self.service is not None:
                self.service.terminate()
                try:
                    self.service.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.service.kill()
                    self.service.wait(timeout=10)
                self.capture_log.close()

    def run(self):
        self.out.mkdir(parents=True, exist_ok=False)
        try:
            self.result['commit'] = self.command(['git', '-C', str(REPO), 'rev-parse', 'HEAD']).strip()
            diff = self.command(['git', '-C', str(REPO), 'diff', 'HEAD'])
            self.result['tracked_diff_sha256'] = hashlib.sha256(diff.encode()).hexdigest()
            if self.args.package:
                self.result['package_sha256'] = hashlib.sha256(self.args.package.read_bytes()).hexdigest()
            if self.args.upgrade_from:
                self.result['upgrade_from_sha256'] = hashlib.sha256(self.args.upgrade_from.read_bytes()).hexdigest()
            self.stage('Regression tests', lambda: self.command([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', str(REPO / 'tests'), '-q']))
            info = json.loads(self.ps(f"$v=Get-VM -Name '{VM}'; $n=@(Get-VMNetworkAdapter -VMName '{VM}' | ForEach-Object {{ $s=Get-VMSwitch -Name $_.SwitchName; @{{Switch=$_.SwitchName;Type=[string]$s.SwitchType;Mac=$_.MacAddress}} }}); @{{Name=$v.Name;Id=[string]$v.Id;Path=$v.Path;State=[string]$v.State;Nics=$n}} | ConvertTo-Json -Depth 4"))
            validate_vm(info, self.lab)
            if not (self.lab / 'known_hosts').is_file():
                raise RuntimeError('Verified lab SSH known_hosts is required')
            self.stage('Start isolated capture services', self.start_capture)
            self.owned_vm = True  # Cleanup also runs if Start-VM fails after starting.
            self.stage('Resume dedicated VM', lambda: self.ps(f"Start-VM -Name '{VM}'"))
            self.stage('Verify SSH readiness', self.wait_ssh)
            self.stage('Back up lab data and install', self.install)
            if self.args.repository_dir:
                self.stage('Signed repository install and wrong-key rejection', self.signed_repository)
            self.stage('Real DHCP baseline', lambda: self.helper('dhcp-client.py', '--mac', '02:00:00:26:07:20', '--hostname', 'codex-baseline'))
            self.stage('GUI, SMTP tests and silent baseline', lambda: self.helper('test-ui-email.py'))
            if self.args.suite == 'DnsOnly':
                self.stage('DNS-only Dnsmasq with real Kea DHCP', lambda: self.helper('test-dns-only-kea.py'))
            else:
                self.stage('Real new DHCP lease', lambda: self.helper('dhcp-client.py', '--mac', '02:00:00:26:07:21', '--hostname', 'codex-new'))
                self.stage('Discovery, renewal, SMTP retry and restart', lambda: self.helper('test-live-monitor.py'))
            if self.args.suite == 'Full':
                self.stage('Kea/ISC fixture migration', lambda: self.helper('test-backend-migration.py'))
                self.stage('Uninstall/reinstall and retained history', self.lifecycle)
                self.stage('Reboot and autostart', lambda: self.helper('test-reboot.py'))
            self.result['passed'] = True
        except BaseException as error:
            self.result.update(passed=False, error=str(error))
            raise
        finally:
            try:
                self.cleanup()
            except BaseException as error:
                self.result.update(passed=False, cleanup_error=str(error))
                raise
            finally:
                (self.out / 'result.json').write_text(json.dumps(self.result, indent=2) + '\n')
                print('Results:', self.out, flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', action='store_true', help='Explicitly resume and modify the disposable lab')
    parser.add_argument('--mode', choices=['Source', 'Package'], default='Source')
    parser.add_argument('--suite', choices=['Quick', 'Full', 'DnsOnly'], default='Quick')
    parser.add_argument('--lab-root', type=Path, default=REPO.parent.parent / 'lab')
    parser.add_argument('--package', type=Path)
    parser.add_argument('--upgrade-from', type=Path, help='Install an older package first to verify an actual upgrade')
    parser.add_argument('--repository-dir', type=Path, help='Flat signed catalogue/package mirror to test bootstrap and repository install')
    parser.add_argument('--powershell', default='powershell.exe')
    args = parser.parse_args(argv)
    if not args.run:
        print(f'PLAN ONLY: {args.mode}/{args.suite}; VM remains paused.\n'
              'Validate dedicated VM and isolation; run regressions; start local capture;\n'
              'resume VM; back up/reset disposable lab data; install; exercise DHCP/SMTP.\n'
              + ('Full additionally tests fixture migration, uninstall/reinstall and reboot.\n' if args.suite == 'Full' else '')
              + ('DnsOnly tests real Kea with DNS-only Dnsmasq and restores temporary settings.\n' if args.suite == 'DnsOnly' else '')
              + 'Finally save VM and stop owned capture services. Results: ' + str(args.lab_root / 'results'))
        return 0
    if os.name != 'nt':
        parser.error('Live execution requires the Windows Hyper-V lab host')
    if args.mode == 'Package' and (not args.package or not args.package.is_file()):
        parser.error('Package mode requires --package pointing to a native OPNsense .pkg')
    if args.upgrade_from and (args.mode != 'Package' or not args.upgrade_from.is_file()):
        parser.error('--upgrade-from requires Package mode and an existing older native package')
    if args.repository_dir and (args.mode != 'Package'
            or not (args.repository_dir/'packagesite.pkg').is_file()
            or len(list(args.repository_dir.glob('os-dhcp-lease-alert-repo-*.pkg'))) != 1):
        parser.error('--repository-dir requires Package mode and a flat signed repository with one bootstrap package')
    if args.repository_dir:
        mirrored = args.repository_dir/args.package.name
        if not mirrored.is_file() or hashlib.sha256(mirrored.read_bytes()).digest() != hashlib.sha256(args.package.read_bytes()).digest():
            parser.error('The signed repository mirror must contain the exact selected package bytes')
    Runner(args).run()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
