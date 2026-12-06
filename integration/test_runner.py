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
                                  package=None, powershell='powershell.exe')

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


if __name__ == '__main__':
    unittest.main()
