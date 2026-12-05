"""Build and verify a signed repository on a dedicated OPNsense build VM."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def validate(series, reference, base_url, maintainer):
    if not re.fullmatch(r'\d{2}\.\d+', series):
        raise ValueError('Use an OPNsense series such as 26.7')
    if not re.fullmatch(r'[0-9a-f]{40}', reference):
        raise ValueError('Pin plugins-ref to an upstream full commit SHA')
    url = urlparse(base_url)
    if (url.scheme != 'https' or not url.netloc or url.query or url.fragment
            or not re.fullmatch(r'https://[A-Za-z0-9./_-]+', base_url)):
        raise ValueError('Use a plain HTTPS Pages base URL without query parameters')
    if not re.fullmatch(r'[A-Za-z0-9_.+%-]+@[A-Za-z0-9.-]+', maintainer):
        raise ValueError('Provide the package maintainer email')


def bootstrap(destination, base_url, maintainer, public_key, version):
    destination.mkdir(parents=True)

    def put(name, text, mode=0o644):
        filename = destination/name
        filename.parent.mkdir(parents=True, exist_ok=True)
        filename.write_text(text, encoding='utf-8', newline='\n')
        filename.chmod(mode)

    put('Makefile', f'''PLUGIN_NAME= dhcp-lease-alert-repo
PLUGIN_VERSION= {version}
PLUGIN_COMMENT= Signed repository for DHCP Lease Alert
PLUGIN_MAINTAINER= {maintainer}

.include "../../Mk/plugins.mk"
''')
    put('pkg-descr', 'Register the signed DHCP Lease Alert package repository.\n')
    put('src/etc/pkg/keys/dhcpleasealert.pub', public_key)
    put('src/etc/pkg/repos/dhcpleasealert.conf.shadow', '''dhcpleasealert: {
  url: "''' + base_url.rstrip('/') + '''/${ABI}/@SERIES@",
  enabled: yes,
  signature_type: "pubkey",
  pubkey: "/usr/local/etc/pkg/keys/dhcpleasealert.pub"
}
''')
    put('src/opnsense/scripts/firmware/repos/DhcpLeaseAlert.php', '''#!/usr/local/bin/php
<?php
// SPDX-License-Identifier: BSD-2-Clause
$sample = '/usr/local/etc/pkg/repos/dhcpleasealert.conf.sample';
if (!is_file($sample)) { exit(0); }
exec('/usr/local/sbin/opnsense-version -a', $lines, $status);
$series = trim(implode('', $lines));
if ($status !== 0 || !preg_match('/^\\d{2}\\.\\d+$/', $series)) { exit(1); }
$content = str_replace('@SERIES@', $series, file_get_contents($sample));
if (file_put_contents('/usr/local/etc/pkg/repos/dhcpleasealert.conf', $content) === false) { exit(1); }
''', 0o755)
    # Keep automatic framework hooks, including firmware repo regeneration.
    put('+POST_DEINSTALL.post', '''#!/bin/sh
rm -f /usr/local/etc/pkg/repos/dhcpleasealert.conf
''')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--series', required=True)
    parser.add_argument('--plugins-ref', required=True)
    parser.add_argument('--base-url', required=True)
    parser.add_argument('--maintainer', required=True)
    parser.add_argument('--key', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    validate(args.series, args.plugins_ref, args.base_url, args.maintainer)
    if platform.system() != 'FreeBSD' or not shutil.which('opnsense-version'):
        raise SystemExit('Run on a dedicated OPNsense build VM, never on your production firewall.')
    series = subprocess.check_output(['opnsense-version', '-a'], text=True).strip()
    if series != args.series:
        raise SystemExit(f'Build VM series {series} does not match target {args.series}')
    if not args.key.is_file() or args.key.stat().st_mode & 0o077:
        raise SystemExit('Signing key must exist and be readable only by its owner (chmod 600).')
    output = args.output.resolve()
    if output.exists():
        raise SystemExit('Output directory must not exist; use a fresh build directory.')
    run('sh', str(ROOT/'validate.sh'))
    abi = subprocess.check_output(['pkg', 'config', 'ABI'], text=True).strip()
    if not re.fullmatch(r'FreeBSD:\d+:(amd64|aarch64)', abi):
        raise SystemExit('Unexpected package ABI: '+abi)
    version = re.search(r'^PLUGIN_VERSION=\s*(\S+)', (ROOT/'Makefile').read_text(), re.M)[1]
    public_key = subprocess.check_output(['openssl', 'rsa', '-in', str(args.key.resolve()), '-pubout'], text=True)
    repo = output/abi/series
    repo.mkdir(parents=True)
    (output/'repo.pub').write_text(public_key)
    with tempfile.TemporaryDirectory(prefix='dhcpleasealert-build-') as temporary:
        temporary = Path(temporary)
        plugins = temporary/'plugins'
        run('git', 'clone', '--no-checkout', 'https://github.com/opnsense/plugins.git', str(plugins))
        run('git', '-C', str(plugins), 'checkout', '--detach', args.plugins_ref)
        plugin = plugins/'net/dhcp-lease-alert'
        shutil.copytree(ROOT, plugin, ignore=shutil.ignore_patterns(
            '.git', '__pycache__', 'site', 'dist', 'work', '*.key', '*.pem', '*.p12', '.build-config.json'))
        vendor = plugins/'vendor/dhcp-lease-alert-repo'
        bootstrap(vendor, args.base_url, args.maintainer, public_key, version)
        for directory in (plugin, vendor):
            for name in directory.rglob('*'):
                if name.is_file() and (name.suffix == '.sh' or '/rc.d/' in name.as_posix()
                                       or '/rc.syshook.d/' in name.as_posix()):
                    name.chmod(0o755)
            run('make', '-C', str(directory), 'package', 'PLUGIN_DEVEL=',
                'PLUGIN_MAINTAINER='+args.maintainer, 'PKGDIR='+str(repo))
        run('pkg', 'repo', str(repo), str(args.key.resolve()))
        # Check signatures/catalogue using an isolated pkg DB and local file URL.
        conf = temporary/'repo-config'
        conf.mkdir()
        (conf/'validation.conf').write_text('validation: '+json.dumps({
            'url': 'file://'+str(repo), 'enabled': True, 'signature_type': 'pubkey',
            'pubkey': str(output/'repo.pub')})+'\n')
        run('pkg', '-o', 'REPOS_DIR='+str(conf), '-o', 'PKG_DBDIR='+str(temporary/'pkg-db'),
            'update', '-f', '-r', 'validation')
    (output/'.nojekyll').touch()
    metadata = {'series': series, 'abi': abi, 'version': version,
                'plugins_ref': args.plugins_ref, 'base_url': args.base_url}
    (output/'build.json').write_text(json.dumps(metadata, indent=2)+'\n')
    print('Signed repository and bootstrap package ready:', output)


if __name__ == '__main__':
    main()
