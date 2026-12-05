import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1]/'tools/build_hosted_package.py'
spec = importlib.util.spec_from_file_location('hosted_package', SOURCE)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class HostedPackageTests(unittest.TestCase):
    def test_staging_excludes_source_secrets_and_build_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'source'
            root.mkdir()
            for name in ('Makefile', 'pkg-descr', 'LICENSE', '+POST_INSTALL', '+PRE_DEINSTALL', '+POST_DEINSTALL'):
                (root/name).write_text('fixture')
            (root/'private.key').write_text('must not enter the package')
            for name in ('src/etc/rc.d/dhcpleasealert', 'src/www/settings.php', 'src/example/__pycache__/cache.pyc'):
                filename = root/name
                filename.parent.mkdir(parents=True, exist_ok=True)
                filename.write_text('fixture')
            destination = Path(tmp)/'staged'
            builder.stage_plugin(root, destination)
            self.assertFalse((destination/'private.key').exists())
            self.assertFalse((destination/'src/example/__pycache__').exists())
            self.assertTrue((destination/'src/www/settings.php').is_file())
            if __import__('os').name != 'nt':
                self.assertEqual((destination/'src/etc/rc.d/dhcpleasealert').stat().st_mode & 0o777, 0o755)
                self.assertEqual((destination/'src/www/settings.php').stat().st_mode & 0o777, 0o644)

    def manifest(self):
        return {'name': 'os-dhcp-lease-alert', 'version': '0.1.0', 'abi': 'FreeBSD:15:amd64',
                'annotations': {'product_abi': '26.7'},
                'scripts': {key: 'script' for key in ('post-install', 'pre-deinstall', 'post-deinstall')},
                'files': {key: 'hash' for key in (
                    '/usr/local/www/services_dhcpleasealert.php',
                    '/usr/local/etc/rc.d/dhcpleasealert',
                    '/usr/local/etc/rc.syshook.d/start/95-dhcpleasealert',
                    '/usr/local/opnsense/scripts/dhcpleasealert/monitor.py',
                    '/usr/local/opnsense/service/conf/actions.d/actions_dhcpleasealert.conf',
                    '/usr/local/opnsense/version/dhcp-lease-alert')}}

    def test_reject_wrong_abi_missing_hooks_and_unexpected_payload(self):
        valid = self.manifest()
        builder.verify_manifest(valid, '0.1.0', '26.7', 'FreeBSD:15:amd64')
        for field in ('abi', 'annotations', 'scripts', 'files'):
            invalid = json.loads(json.dumps(valid))
            invalid[field] = 'FreeBSD:14:amd64' if field == 'abi' else {}
            with self.assertRaises(ValueError):
                builder.verify_manifest(invalid, '0.1.0', '26.7', 'FreeBSD:15:amd64')
        invalid = self.manifest()
        invalid['files']['/conf/config.xml'] = 'forbidden'
        with self.assertRaises(ValueError):
            builder.verify_manifest(invalid, '0.1.0', '26.7', 'FreeBSD:15:amd64')


if __name__ == '__main__':
    unittest.main()
