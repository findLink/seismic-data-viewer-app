"""Release behavior: transformed wheels and actual dependency exclusions."""
import base64
import csv
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile


class RuntimeResourcesTests(unittest.TestCase):
    def test_wheel_keeps_logos_without_build_only_lxml_and_has_valid_record(self):
        from scripts.release.runtime_resources import build_runtime_wheel
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            upstream = tmp / 'napari_resources-1.0.1-py3-none-any.whl'
            info = 'napari_resources-1.0.1.dist-info/'
            with ZipFile(upstream, 'w') as z:
                z.writestr(info+'METADATA', 'Metadata-Version: 2.4\nName: napari-resources\nVersion: 1.0.1\nRequires-Dist: lxml\n\nDescription\n')
                z.writestr(info+'WHEEL', 'Wheel-Version: 1.0\nTag: py3-none-any\n')
                z.writestr(info+'licenses/LICENSE', 'BSD fixture copyright')
                z.writestr('napari_resources/__init__.py', 'value = 7\n')
                z.writestr('napari_resources/resources/logo.svg', '<svg/>')
                z.writestr('napari_resources/generate_logos.py', 'from lxml import etree')
                z.writestr(info+'RECORD', '')
            wheel = build_runtime_wheel(upstream, tmp / 'wheelhouse')
            with ZipFile(wheel) as z:
                self.assertEqual(z.read('napari_resources/resources/logo.svg'), b'<svg/>')
                self.assertNotIn('napari_resources/generate_logos.py', z.namelist())
                meta_name = next(n for n in z.namelist() if n.endswith('/METADATA'))
                meta = z.read(meta_name).decode()
                self.assertNotIn('Requires-Dist: lxml', meta)
                self.assertIn('Version: 1.0.1+seisgen.1', meta)
                self.assertTrue(any(n.endswith('/licenses/LICENSE') for n in z.namelist()))
                record_name = next(n for n in z.namelist() if n.endswith('/RECORD'))
                rows = list(csv.reader(io.StringIO(z.read(record_name).decode())))
                self.assertEqual({r[0] for r in rows}, set(z.namelist()))
                for name, digest, size in rows:
                    if name == record_name:
                        continue
                    data = z.read(name)
                    expected = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip('=')
                    self.assertEqual(digest, 'sha256='+expected)
                    self.assertEqual(int(size), len(data))

    def test_rejects_unreviewed_upstream_version(self):
        from scripts.release.runtime_resources import build_runtime_wheel
        with tempfile.TemporaryDirectory() as tmp:
            wheel = Path(tmp)/'bad.whl'
            with ZipFile(wheel, 'w') as z:
                z.writestr('napari_resources-2.0.dist-info/METADATA', 'Name: napari-resources\nVersion: 2.0\n')
            with self.assertRaisesRegex(ValueError, 'version|upstream'):
                build_runtime_wheel(wheel, Path(tmp)/'out')


class ReleaseRuntimeTests(unittest.TestCase):
    def test_release_refuses_lxml_when_accidentally_bundled(self):
        from scripts.viewer_release_runtime import check_runtime
        with self.assertRaisesRegex(RuntimeError, 'lxml'):
            check_runtime(present_modules={'lxml'}, resources_version='1.0.1+seisgen.1')

    def test_release_accepts_reviewed_runtime_without_lxml(self):
        from scripts.viewer_release_runtime import check_runtime
        self.assertTrue(check_runtime(present_modules=set(), resources_version='1.0.1+seisgen.1')['clean'])

    def test_release_refuses_wrong_resources_build(self):
        from scripts.viewer_release_runtime import check_runtime
        with self.assertRaisesRegex(RuntimeError, 'resources'):
            check_runtime(present_modules=set(), resources_version='1.0.1')


class NativeAuditTests(unittest.TestCase):
    def test_windows10_installer_uses_system_ucrt(self):
        from scripts.release.audit import exclusion_reason
        for name in ('ucrtbase.dll', 'api-ms-win-crt-runtime-l1-1-0.dll',
                     'api-ms-win-core-file-l1-1-0.dll'):
            self.assertIsNotNone(exclusion_reason(Path('_internal')/name))
        self.assertIsNone(exclusion_reason(Path('_internal/VCRUNTIME140.dll')))

    def test_rejects_unused_glut_gle_binaries_that_require_legacy_crts(self):
        from scripts.release.audit import exclusion_reason
        for name in ('freeglut32.vc9.dll', 'freeglut64.vc10.dll', 'gle64.vc14.dll'):
            self.assertIsNotNone(exclusion_reason(Path('_internal/OpenGL/DLLS')/name))
        self.assertIsNone(exclusion_reason(Path('_internal/OpenGL/platform/win32.py')))

    def test_macho_dependency_resolver_detects_pruned_transitive_library(self):
        from scripts.release.audit import resolve_macho_link
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            binary = root/'PySide6/QtGui.so'
            binary.parent.mkdir()
            binary.touch()
            self.assertFalse(resolve_macho_link('@rpath/QtDBus', binary, root, ['@loader_path/..']))
            (root/'QtDBus').touch()
            self.assertTrue(resolve_macho_link('@rpath/QtDBus', binary, root, ['@loader_path/..']))

    def test_final_stage_rejects_entire_lxml_and_unused_qt_modules(self):
        from scripts.release.audit import audit_stage
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            for name in ('lxml/etree.so', 'PySide6/QtQml.pyd', 'PySide6/Qt/lib/QtLottie.framework/QtLottie', 'Qt6Lottie.dll'):
                p = stage/name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.touch()
            report = audit_stage(stage, native_links=False)
            self.assertFalse(report['structural_pass'])
            self.assertGreaterEqual(len(report['findings']), 4)
            self.assertIn('Qt6Lottie.dll', {row['path'] for row in report['findings']})

    def test_final_stage_rejects_unused_abi3_qt_binding(self):
        from scripts.release.audit import audit_stage
        with tempfile.TemporaryDirectory() as tmp:
            binding = Path(tmp)/'PySide6/QtQml.abi3.so'
            binding.parent.mkdir()
            binding.touch()
            self.assertFalse(audit_stage(tmp, native_links=False)['structural_pass'])

    def test_final_stage_accepts_needed_dynamic_qt_and_records_file_hashes(self):
        from scripts.release.audit import audit_stage
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            p = stage/'PySide6/QtWidgets.pyd'
            p.parent.mkdir()
            p.write_bytes(b'fixture')
            report = audit_stage(stage, native_links=False)
            self.assertTrue(report['structural_pass'])
            self.assertEqual(report['files'][0]['sha256'], hashlib.sha256(b'fixture').hexdigest())


class SourceDeliveryTests(unittest.TestCase):
    def test_missing_corresponding_source_blocks_delivery_archive(self):
        from scripts.release.build import delivery_manifest
        with self.assertRaisesRegex(ValueError, 'Missing.*source'):
            delivery_manifest({'artifacts': [], 'unresolved': []})

    def test_release_review_rejects_wrong_source_version_even_with_all_archives(self):
        from scripts.release.assess import assess_sources
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, 'version|source'):
                assess_sources(Path(tmp), {'structural_pass': True},
                               {'artifacts': [{'name': 'qtbase', 'version': '6.11.0'}]},
                               {'qtbase': '6.12.0'})
