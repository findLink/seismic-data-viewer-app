"""Release checks for the source-only viewer's third-party notice bundle."""
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from scripts.package_viewer import build_archive, validate_licenses

ROOT = Path(__file__).resolve().parents[1]


class LicenseBundleTests(unittest.TestCase):
    def test_current_inventory_and_upstream_hashes_validate(self):
        validate_licenses(ROOT)

    def test_dependency_change_blocks_packaging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "third_party").mkdir()
            (root / "scripts").mkdir()
            (root / "third_party/dependency_inventory.json").write_bytes(
                (ROOT / "third_party/dependency_inventory.json").read_bytes())
            (root / "scripts/view_napari.py.lock").write_bytes(
                (ROOT / "scripts/view_napari.py.lock").read_bytes() + b"\n# changed dependency resolution\n")
            with self.assertRaisesRegex(ValueError, "Dependency lock changed"):
                validate_licenses(root)

    def test_archive_contains_notices_and_no_runtime_binaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = build_archive(ROOT, Path(tmp) / 'viewer-source.zip')
            self.check_archive(path)

    def check_archive(self, path):
        with ZipFile(path) as archive:
            self.assertIsNone(archive.testzip())
            names = archive.namelist()
            for name in ("THIRD_PARTY_NOTICES.txt", "COMMERCIAL_LICENSE_REVIEW.txt",
                         "third_party/dependency_inventory.json", "third_party/review_summary.json",
                         "third_party/runtime_exclusions.json", "third_party/lxml_exclusion_evidence.json",
                         "scripts/viewer_runtime.py", "scripts/check_viewer_distribution.py",
                         "Open Viewer.command", "Open Viewer.bat"):
                self.assertIn("Seismic-Data-Viewer/" + name, names)
            self.assertFalse(any(Path(n).suffix.lower() in (".dll", ".dylib", ".so", ".exe", ".whl", ".ttf")
                                 for n in names))
            mode = archive.getinfo("Seismic-Data-Viewer/Open Viewer.command").external_attr >> 16
            self.assertTrue(mode & 0o111)


if __name__ == "__main__":
    unittest.main()
