import copy
import importlib.util
from pathlib import Path
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('installed', ROOT / 'scripts/installed-test.py')
installed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installed)


class IdentityTests(unittest.TestCase):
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
