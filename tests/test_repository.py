import importlib.util
from pathlib import Path
import tempfile
import unittest

source = Path(__file__).resolve().parents[1]/'tools/build_repository.py'
spec = importlib.util.spec_from_file_location('build_repository', source)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class RepositoryTests(unittest.TestCase):
    def test_valid_release_parameters(self):
        builder.validate('26.7', 'a'*40, 'https://example.github.io/os-dhcp-lease-alert', 'user@example.com')

    def test_reject_unpinned_build_and_unsafe_values(self):
        defaults = ['26.7', 'a'*40, 'https://example.github.io/plugin', 'user@example.com']
        for index, value in ((0, '../26.7'), (1, 'master'), (2, 'http://example.com'),
                             (2, 'https://example.com/";command'), (3, 'bad\nvalue')):
            args = defaults.copy()
            args[index] = value
            with self.assertRaises(ValueError):
                builder.validate(*args)

    def test_bootstrap_trust_and_series_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'bootstrap'
            builder.bootstrap(root, 'https://example.github.io/plugin', 'user@example.com', 'PUBLIC KEY\n', '0.1.0')
            conf = (root/'src/etc/pkg/repos/dhcpleasealert.conf.shadow').read_text()
            self.assertIn('${ABI}/@SERIES@', conf)
            self.assertIn('signature_type: "pubkey"', conf)
            self.assertNotIn('signature_type: "none"', conf)
            self.assertEqual((root/'src/etc/pkg/keys/dhcpleasealert.pub').read_text(), 'PUBLIC KEY\n')
            hook = (root/'src/opnsense/scripts/firmware/repos/DhcpLeaseAlert.php').read_text()
            self.assertIn('opnsense-version -a', hook)
            self.assertIn('str_replace', hook)
            self.assertFalse((root/'+POST_INSTALL').exists())
            self.assertTrue((root/'+POST_DEINSTALL.post').is_file())


if __name__ == '__main__':
    unittest.main()
