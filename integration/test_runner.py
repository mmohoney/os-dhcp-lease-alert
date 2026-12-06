"""Offline harness checks: these never start Hyper-V, SSH or capture services."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import run_lab as lab


class RunnerTests(unittest.TestCase):
    def args(self, root):
        return argparse.Namespace(lab_root=Path(root), mode='Source', suite='Quick',
                                  package=None, upgrade_from=None, repository_dir=None, powershell='powershell.exe')

    def info(self, root):
        return {'Name': lab.VM, 'Id': lab.VM_ID, 'Path': str(Path(root)/'vm'/lab.VM),
                'State': 'Saved', 'Nics': [
                    {'Switch': 'Codex-OPNsense-Lab-LAN', 'Type': 'Internal', 'Mac': '00155D003205'},
                    {'Switch': 'Codex-OPNsense-Lab-WAN', 'Type': 'Private', 'Mac': '00155D003206'}]}

    def test_default_plan_never_constructs_runner(self):
        with patch.object(lab, 'Runner') as runner, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(lab.main([]), 0)
            runner.assert_not_called()

    def test_external_switch_or_wrong_identity_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            lab.validate_vm(self.info(root), Path(root))
            for key, value in [('Id', 'unrelated'), ('State', 'Running'), ('Path', root)]:
                info = self.info(root)
                info[key] = value
                with self.assertRaises(RuntimeError):
                    lab.validate_vm(info, Path(root))
            info = self.info(root)
            info['Nics'][0]['Type'] = 'External'
            with self.assertRaises(RuntimeError):
                lab.validate_vm(info, Path(root))

    def test_dns_only_suite_runs_targeted_helper_and_cleanup(self):
        with tempfile.TemporaryDirectory() as root:
            args = self.args(root)
            args.suite = 'DnsOnly'
            (Path(root)/'known_hosts').touch()
            runner = lab.Runner(args)
            with patch.object(runner, 'command', return_value=''), \
                    patch.object(runner, 'ps', return_value=json.dumps(self.info(root))), \
                    patch.object(runner, 'start_capture'), patch.object(runner, 'wait_ssh'), \
                    patch.object(runner, 'install'), patch.object(runner, 'helper') as helper, \
                    patch.object(runner, 'cleanup') as cleanup, \
                    contextlib.redirect_stdout(io.StringIO()):
                runner.run()
            helpers = [call.args[0] for call in helper.call_args_list]
            self.assertIn('test-dns-only-kea.py', helpers)
            self.assertNotIn('test-live-monitor.py', helpers)
            self.assertNotIn('test-reboot.py', helpers)
            cleanup.assert_called_once()
            self.assertTrue(json.loads((runner.out/'result.json').read_text())['passed'])

    def test_archive_only_contains_install_inputs(self):
        with tempfile.TemporaryDirectory() as root:
            archive = Path(root)/'source.tar.gz'
            lab.make_archive(archive)
            with tarfile.open(archive) as source:
                names = source.getnames()
            self.assertIn('install.sh', names)
            self.assertTrue(all(n.startswith('src/') or n in ('install.sh', 'uninstall.sh', 'LICENSE') for n in names))
            self.assertFalse(any('.git' in n or n.endswith('.key') for n in names))

    def test_failed_vm_save_still_stops_owned_capture(self):
        with tempfile.TemporaryDirectory() as root:
            runner = lab.Runner(self.args(root))
            runner.owned_vm = True
            runner.service = MagicMock()
            runner.capture_log = MagicMock()
            with patch.object(runner, 'ps', side_effect=RuntimeError('Save failed')):
                with self.assertRaises(RuntimeError):
                    runner.cleanup()
            runner.service.terminate.assert_called_once()
            runner.capture_log.close.assert_called_once()

    def test_each_run_has_a_separate_capture_directory(self):
        with tempfile.TemporaryDirectory() as root:
            first = lab.Runner(self.args(root))
            second = lab.Runner(self.args(root))
            self.assertNotEqual(first.out, second.out)
            self.assertEqual(first.env['OPNSENSE_LAB_RUN_DIR'], str(first.out))
            self.assertFalse(first.out.exists())

    def test_run_failure_records_result_and_calls_cleanup(self):
        with tempfile.TemporaryDirectory() as root:
            runner = lab.Runner(self.args(root))
            with patch.object(runner, 'command', side_effect=RuntimeError('Simulated failure')), \
                    patch.object(runner, 'cleanup') as cleanup, \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(RuntimeError, 'Simulated failure'):
                    runner.run()
            cleanup.assert_called_once()
            self.assertFalse(json.loads((runner.out/'result.json').read_text())['passed'])

    def test_package_upgrade_checks_installed_versions(self):
        with tempfile.TemporaryDirectory() as root:
            args = self.args(root)
            args.mode = 'Package'
            args.package = Path(root)/'new.pkg'
            args.upgrade_from = Path(root)/'old.pkg'
            runner = lab.Runner(args)
            versions = iter(['0.1.0', '0.1.1'])
            def guest(command):
                if command.startswith('pkg query'):
                    return next(versions)
                if command.startswith('pkg version'):
                    return '<\n'
                return ''
            with patch.object(runner, 'put'), patch.object(runner, 'guest', side_effect=guest) as commands:
                runner.install()
            self.assertEqual(runner.result['upgrade_from_version'], '0.1.0')
            self.assertEqual(runner.result['installed_package_version'], '0.1.1')
            self.assertTrue(any('previous-install.log' in call.args[0] for call in commands.call_args_list))

    def test_same_version_is_not_reported_as_an_upgrade(self):
        with tempfile.TemporaryDirectory() as root:
            args = self.args(root)
            args.mode = 'Package'
            args.package = Path(root)/'new.pkg'
            args.upgrade_from = Path(root)/'old.pkg'
            runner = lab.Runner(args)
            with patch.object(runner, 'put'), patch.object(runner, 'guest', return_value='0.1.1'):
                with self.assertRaisesRegex(AssertionError, 'version increase'):
                    runner.install()

    def test_bootstrap_with_wrong_public_key_is_rejected_before_repository_access(self):
        with tempfile.TemporaryDirectory() as root:
            args = self.args(root)
            args.repository_dir = Path(root)
            (Path(root)/'os-dhcp-lease-alert-repo-0.1.2.pkg').write_bytes(b'fixture')
            runner = lab.Runner(args)
            runner.remote = '/root/codex-lab-runs/fixture'
            with patch.object(runner, 'put'), patch.object(runner, 'guest', return_value='wrong public key') as guest:
                with self.assertRaisesRegex(AssertionError, 'public key'):
                    runner.signed_repository()
            self.assertFalse(any('update' in call.args[0] for call in guest.call_args_list))


if __name__ == '__main__':
    unittest.main()
