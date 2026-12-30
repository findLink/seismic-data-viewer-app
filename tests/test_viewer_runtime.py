"""Regression checks for removal of unused, unlicensed dependency resources."""
import csv
import hashlib
from importlib.metadata import PathDistribution
import json
from pathlib import Path
import tempfile
import unittest

from scripts.viewer_runtime import sanitize_lxml, verify_runtime
from scripts.check_viewer_distribution import scan_distribution


class RuntimeSanitizationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.prefix = self.root / "dedicated-env"
        self.prefix.mkdir()
        (self.prefix / "pyvenv.cfg").write_text("home = test\n")
        self.site = self.prefix / "lib/site-packages"
        self.info = self.site / "lxml-6.1.3.dist-info"
        self.info.mkdir(parents=True)
        (self.info / "METADATA").write_text("Name: lxml\nVersion: 6.1.3\n")
        self.dist = PathDistribution(self.info)
        self.tree = self.site / "lxml/isoschematron"
        self.tree.mkdir(parents=True)
        self.relative = "lxml/isoschematron/resource.xsl"
        (self.site / self.relative).write_bytes(b"synthetic test resource")
        self.keep = self.site / "lxml/keep.py"
        self.keep.write_text("# unrelated XML functionality\n")
        (self.info / "RECORD").write_text(self.relative + ",,\nlxml/keep.py,,\n")
        self.policy = {'policy_version': 1, 'distribution': 'lxml', 'version': '6.1.3',
                       'excluded_tree': 'lxml/isoschematron',
                       'sentinels': {self.relative: hashlib.sha256(b"synthetic test resource").hexdigest()}}

    def tearDown(self):
        self.temp.cleanup()

    def test_remove_unused_subpackage_preserves_rest_and_is_idempotent(self):
        report = sanitize_lxml(self.dist, self.prefix, self.policy)
        self.assertFalse(self.tree.exists())
        self.assertTrue(self.keep.is_file())
        self.assertIn(self.relative, report['removed_files'])
        self.assertTrue(verify_runtime(self.dist, self.prefix, self.policy)['clean'])
        self.assertEqual(sanitize_lxml(self.dist, self.prefix, self.policy)['removed_files'], [])
        records = list(csv.reader((self.info / "RECORD").read_text().splitlines()))
        self.assertFalse(any(row[0].startswith('lxml/isoschematron/') for row in records))

    def test_modified_or_replaced_resource_is_not_silently_deleted(self):
        (self.site / self.relative).write_bytes(b"unknown replacement")
        with self.assertRaisesRegex(ValueError, "hash|fingerprint"):
            sanitize_lxml(self.dist, self.prefix, self.policy)
        self.assertTrue(self.tree.is_dir())

    def test_shared_or_external_environment_is_rejected(self):
        other = self.root / "other-env"
        other.mkdir()
        (other / "pyvenv.cfg").touch()
        with self.assertRaisesRegex(ValueError, "outside|environment"):
            sanitize_lxml(self.dist, other, self.policy)
        self.assertTrue(self.tree.is_dir())

    def test_reintroduced_resources_fail_verification(self):
        self.assertFalse(verify_runtime(self.dist, self.prefix, self.policy)['clean'])
        sanitize_lxml(self.dist, self.prefix, self.policy)
        self.tree.mkdir()
        (self.tree / "reintroduced.xsl").write_text("test")
        self.assertFalse(verify_runtime(self.dist, self.prefix, self.policy)['clean'])

    def test_binary_staging_scan_flags_qt_gpl_payloads_and_lxml(self):
        qml = self.root / 'stage/PySide6/Qt/qml/QtQuick/VirtualKeyboard/Keys.qml'
        qml.parent.mkdir(parents=True)
        qml.write_text('// synthetic test')
        native = self.root / 'stage/Qt6Lottie.dll'
        native.touch()
        resource = self.root / 'stage/lxml/isoschematron/resource.xsl'
        resource.parent.mkdir(parents=True)
        resource.touch()
        report = scan_distribution(self.root / 'stage')
        self.assertFalse(report['structural_exclusions_pass'])
        self.assertGreaterEqual(len(report['findings']), 3)
        self.assertEqual(report['licensing_clearance'], 'NOT_ASSESSED')

    def test_parallel_launches_do_not_race_on_resource_removal(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: sanitize_lxml(self.dist, self.prefix, self.policy), range(2)))
        self.assertTrue(all(result['clean'] for result in results))

    def test_binary_staging_scan_flags_native_qt_plugins(self):
        names = ('libqtvirtualkeyboardplugin.dylib', 'libqlottievectorimage.dylib',
                 'qtquicktimelineplugin.dll', 'libqtvkbstylesplugin.so.6',
                 'QtQuick/VirtualKeyboard/Core/libvirtualkeyboardplugin.dylib')
        for name in names:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as stage:
                plugin = Path(stage) / name
                plugin.parent.mkdir(parents=True, exist_ok=True)
                plugin.touch()
                self.assertFalse(scan_distribution(stage)['structural_exclusions_pass'])


if __name__ == '__main__':
    unittest.main()
