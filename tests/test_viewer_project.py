"""The viewer must be a complete project independent of the generator."""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class IndependentProjectTests(unittest.TestCase):
    def test_generator_is_outside_viewer_project(self):
        self.assertFalse((ROOT / 'seisgen').exists(), 'Viewer still shares the generator project')
        self.assertFalse((ROOT / 'agent').exists())
        for name in ('README.md', 'docs/USER-GUIDE.txt', 'release/requirements.lock',
                     'release/viewer.spec', 'third_party/dependency_inventory.json',
                     'Open Viewer.command', 'Open Viewer.bat'):
            self.assertTrue((ROOT / name).is_file(), name)

    def test_viewer_has_no_generator_imports(self):
        for path in (ROOT / 'scripts').rglob('*.py'):
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                imports = ([node.module or ''] if isinstance(node, ast.ImportFrom) else
                           [a.name for a in node.names] if isinstance(node, ast.Import) else [])
                self.assertFalse(any(name.split('.')[0] in ('seisgen', 'agent') for name in imports), str(path))

    def test_asset_and_notice_paths_belong_to_this_project(self):
        from scripts.viewer_paths import asset_path, notices_path
        self.assertEqual(asset_path('app-icon.png'), ROOT / 'release/assets/app-icon.png')
        self.assertEqual(notices_path(), ROOT / 'THIRD_PARTY_NOTICES.txt')
        self.assertTrue(asset_path('app-icon.png').is_file())
