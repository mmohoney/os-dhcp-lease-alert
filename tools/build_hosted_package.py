"""Build a native plugin package inside GitHub's temporary FreeBSD VM.

Uses the official OPNsense plugin framework; never installs the output package.
"""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
import os

ROOT = Path(__file__).resolve().parents[1]
# Verified upstream stable-branch commits, pinned for repeatable builds.
TARGETS = {
    '26.1': {'freebsd_major': '14', 'plugins_ref': '6f3937f938377464534ebebde66cc13d84186542'},
    '26.7': {'freebsd_major': '15', 'plugins_ref': '877e4507ca734fcfc1f30985a018b149904d7e57'},
}


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def stage_plugin(source, destination):
    """Only package-owned files enter the upstream staging checkout."""
    destination.mkdir(parents=True)
    for name in ('Makefile', 'pkg-descr', 'LICENSE', '+POST_INSTALL', '+PRE_DEINSTALL', '+POST_DEINSTALL'):
        shutil.copyfile(source/name, destination/name)
    shutil.copytree(source/'src', destination/'src', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for filename in destination.rglob('*'):
        if filename.is_file():
            rel = filename.relative_to(destination).as_posix()
            executable = rel.startswith(('src/etc/rc.d/', 'src/etc/rc.syshook.d/'))
            filename.chmod(0o755 if executable else 0o644)


def verify_manifest(manifest, version, series, abi):
    if manifest.get('name') != 'os-dhcp-lease-alert' or manifest.get('version') != version:
        raise ValueError('Unexpected package name or version')
    if manifest.get('abi') != abi:
        raise ValueError('Unexpected package ABI')
    annotations = manifest.get('annotations', {})
    if annotations.get('product_abi') != series:
        raise ValueError('Package is missing the requested OPNsense series annotation')
    expected = {
        '/usr/local/www/services_dhcpleasealert.php',
        '/usr/local/etc/rc.d/dhcpleasealert',
        '/usr/local/etc/rc.syshook.d/start/95-dhcpleasealert',
        '/usr/local/opnsense/scripts/dhcpleasealert/monitor.py',
        '/usr/local/opnsense/service/conf/actions.d/actions_dhcpleasealert.conf',
        '/usr/local/opnsense/version/dhcp-lease-alert',
    }
    packaged = set(manifest.get('files', {}))
    if not expected.issubset(packaged):
        raise ValueError('Missing package payload files: '+repr(expected-packaged))
    if any(not name.startswith('/usr/local/') for name in packaged):
        raise ValueError('Unexpected payload outside /usr/local')
    if not {'post-install', 'pre-deinstall', 'post-deinstall'}.issubset(manifest.get('scripts', {})):
        raise ValueError('Missing lifecycle hooks')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--series', choices=TARGETS, required=True)
    parser.add_argument('--output', type=Path, default=ROOT/'dist')
    args = parser.parse_args()
    if platform.system() != 'FreeBSD':
        raise SystemExit('This command runs inside the hosted FreeBSD VM.')
    target = TARGETS[args.series]
    abi = subprocess.check_output(['pkg', 'config', 'ABI'], text=True).strip()
    if abi != 'FreeBSD:'+target['freebsd_major']+':amd64':
        raise SystemExit('Unexpected build VM ABI: '+abi)
    run('sh', str(ROOT/'validate.sh'))
    version = re.search(r'^PLUGIN_VERSION=\s*(\S+)', (ROOT/'Makefile').read_text(), re.M)[1]
    tag = __import__('os').environ.get('GITHUB_REF', '')
    if tag.startswith('refs/tags/') and tag != 'refs/tags/v'+version:
        raise SystemExit('Release tag must match PLUGIN_VERSION (v'+version+').')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='dhcpleasealert-hosted-') as work:
        work = Path(work)
        plugins = work/'plugins'
        run('git', 'clone', '--no-checkout', 'https://github.com/opnsense/plugins.git', str(plugins))
        run('git', '-C', str(plugins), 'checkout', '--detach', target['plugins_ref'])
        plugin = plugins/'net/dhcp-lease-alert'
        stage_plugin(ROOT, plugin)
        website = 'https://github.com/'+__import__('os').environ.get('GITHUB_REPOSITORY', 'opnsense/plugins')
        run('make', '-C', str(plugin), 'package', 'PLUGIN_DEVEL=',
            'PLUGIN_ABI='+args.series, 'PLUGIN_NO_ABI=yes', 'PLUGIN_PHP=84', 'PLUGIN_PYTHON=311',
            'PLUGIN_WWW='+website, 'PKGDIR='+str(work/'packages'))
        packages = list((work/'packages').glob('*.pkg'))
        if len(packages) != 1:
            raise SystemExit('Expected exactly one generated package')
        from package_compat import normalize
        normalize(packages[0])
        manifest = json.loads(subprocess.check_output(['pkg', 'info', '-F', str(packages[0]), '--raw', '--raw-format', 'json'], text=True))
        # All payload files are scripts/configuration: the official framework
        # emits an architecture-independent ABI and avoids a false minimum
        # kernel version inherited from the temporary build VM.
        verify_manifest(manifest, version, args.series, 'FreeBSD:*:*')
        filename = f'os-dhcp-lease-alert-{version}-opnsense-{args.series}-amd64.pkg'
        package = output/filename
        shutil.copyfile(packages[0], package)
        (output/(filename+'.sha256')).write_text(hashlib.sha256(package.read_bytes()).hexdigest()+'  '+filename+'\n')
        metadata = {'version': version, 'opnsense_series': args.series, 'abi': abi,
                    'package_abi': 'FreeBSD:*:*', 'plugins_ref': target['plugins_ref'], 'package': filename,
                    'validation': 'Package build and static/regression checks; live OPNsense testing pending.'}
        (output/(filename+'.json')).write_text(json.dumps(metadata, indent=2)+'\n')
        print('Created:', package)
        signing_key = os.environ.get('REPO_SIGNING_KEY', '')
        if signing_key:
            from build_repository import bootstrap
            key = work/'repo.key'
            key.write_text(signing_key)
            key.chmod(0o600)
            public_key = subprocess.check_output(['openssl', 'rsa', '-in', str(key), '-pubout'], text=True)
            site = ROOT/'site'
            repo = site/abi/args.series
            repo.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(package, repo/package.name)
            vendor = plugins/'vendor/dhcp-lease-alert-repo'
            bootstrap(vendor, 'https://mmohoney.github.io/os-dhcp-lease-alert',
                      '634510+mmohoney@users.noreply.github.com', public_key, version)
            # Stock FreeBSD pkg supports @sample; @shadow is OPNsense-specific.
            shadow = vendor/'src/etc/pkg/repos/dhcpleasealert.conf.shadow'
            shadow.rename(shadow.with_suffix('.sample'))
            run('make', '-C', str(vendor), 'package', 'PLUGIN_DEVEL=', 'PLUGIN_NO_ABI=yes',
                'PLUGIN_ABI='+args.series, 'PLUGIN_PHP=84', 'PLUGIN_PYTHON=311',
                'PKGDIR='+str(repo))
            for bootstrap_package in repo.glob('os-dhcp-lease-alert-repo-*.pkg'):
                normalize(bootstrap_package)
            run('pkg', 'repo', str(repo), str(key))
            (site/'repo.pub').write_text(public_key)
            (site/'.nojekyll').touch()
            conf = work/'verify'
            conf.mkdir()
            (conf/'validation.conf').write_text('validation: '+json.dumps({
                'url': 'file://'+str(repo), 'enabled': True, 'signature_type': 'pubkey',
                'pubkey': str(site/'repo.pub')})+'\n')
            run('pkg', '-o', 'REPOS_DIR='+str(conf), '-o', 'PKG_DBDIR='+str(work/'db'),
                'update', '-f', '-r', 'validation')


if __name__ == '__main__':
    main()
