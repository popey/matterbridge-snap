import copy
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('installed', ROOT / 'scripts/installed-test.py')
installed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installed)


class IdentityTests(unittest.TestCase):
    def test_stop_failure_still_removes_owned_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'owned.toml'
            config.write_text('Token="owned-fixture"\n')
            owner = config.stat().st_ino
            report = {'checks': []}
            with patch.object(installed, 'CONFIG', config), patch.object(installed, 'run', side_effect=RuntimeError('stop failed')):
                with self.assertRaisesRegex(RuntimeError, 'stop failed'):
                    installed.cleanup_service(owner, report)
            self.assertFalse(config.exists())
            self.assertEqual(report['checks'], ['owned-fixture-cleanup'])

    def test_cleanup_preserves_changed_fixture(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'owned.toml'
            config.write_text('preserve\n')
            with patch.object(installed, 'CONFIG', config), patch.object(installed, 'run'):
                with self.assertRaisesRegex(RuntimeError, 'Fixture ownership changed'):
                    installed.cleanup_service(config.stat().st_ino + 1, {'checks': []})
            self.assertEqual(config.read_text(), 'preserve\n')

    def test_missing_artifact_stops_fresh_service_and_records_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(installed, 'ROOT', root), patch.object(installed, 'CONFIG', root / 'owned.toml'), \
                 patch.object(installed.os, 'geteuid', return_value=0), \
                 patch.object(installed, 'run') as run, \
                 patch.object(installed.subprocess, 'run', return_value=SimpleNamespace(stdout='', stderr='')), \
                 patch.dict(os.environ, {'SNAP_FILE': str(root / 'missing.snap')}):
                with self.assertRaisesRegex(RuntimeError, 'FileNotFoundError'):
                    installed.main()
                run.assert_called_once_with(['snap', 'stop', 'matterbridge'])
            self.assertFalse(json.loads((root / 'test-results/result.json').read_text())['passed'])

    def test_metadata_and_source_fail_closed(self):
        recipe = yaml.safe_load((ROOT / 'snap/snapcraft.yaml').read_text())
        source = recipe['parts']['matterbridge']['source-commit']
        installed.identity(recipe, recipe, source)
        for field in ('name', 'version', 'base', 'grade', 'confinement'):
            changed = copy.deepcopy(recipe)
            changed[field] = 'wrong'
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                installed.identity(recipe, changed, source)
        with self.assertRaises(RuntimeError):
            installed.identity(recipe, recipe, '0' * 40)


if __name__ == '__main__':
    unittest.main()
