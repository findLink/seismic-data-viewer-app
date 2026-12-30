"""Source packs must contain real, untampered source, never substitute wheels."""
import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from zipfile import ZipFile

try:
    from scripts.release import collect_sources as sources
except ImportError:
    sources = None


def source_archive():
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        data = b"print('upstream source')\n"
        info = tarfile.TarInfo("demo-1.0/demo.py")
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
    return stream.getvalue()


def inventory_row(name="demo", version="1.0", data=None):
    data = source_archive() if data is None else data
    return {"name": name, "version": version, "targets": ["windows-x86_64"],
            "source_archive": {"url": f"https://files.pythonhosted.org/{name}-{version}.tar.gz",
                               "hash": "sha256:" + hashlib.sha256(data).hexdigest(),
                               "size": len(data)}}


class ReleaseSourceTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(sources, "source collector is missing")

    def test_plan_deduplicates_target_wheels_and_excludes_lxml(self):
        row = inventory_row()
        inventory = {"artifacts": [row, dict(row, targets=["macos-arm64"]),
                                   inventory_row("lxml")]}
        plan = sources.plan_sources(inventory, include_native=False)
        self.assertEqual(len(plan["artifacts"]), 1)
        self.assertEqual(plan["artifacts"][0]["path"], "python/demo-1.0.tar.gz")
        self.assertEqual(plan["unresolved"], [])

    def test_missing_copyleft_source_is_blocking_and_wheel_is_never_fallback(self):
        row = inventory_row("certifi")
        row.update(source_archive=None, wheel_url="https://files.pythonhosted.org/certifi.whl")
        plan = sources.plan_sources({"artifacts": [row]}, include_native=False)
        self.assertEqual(plan["artifacts"], [])
        self.assertEqual(plan["unresolved"][0]["severity"], "blocker")

    def test_missing_optional_permissive_source_is_informational(self):
        row = inventory_row("demo")
        row["source_archive"] = None
        plan = sources.plan_sources({"artifacts": [row]}, include_native=False)
        self.assertEqual(plan["unresolved"][0]["severity"], "information")

    def test_native_qt_sources_override_legacy_launcher_versions_explicitly(self):
        rows = [dict(inventory_row(name, "6.12.0"), source_archive=None)
                for name in ("pyside6-essentials", "shiboken6")]
        plan = sources.plan_sources({"artifacts": rows})
        qt = [a for a in plan["artifacts"] if a["name"] in {"qtbase", "qtsvg", "pyside-setup"}]
        self.assertEqual({a["version"] for a in qt}, {"6.11.2"})
        self.assertEqual(len(qt), 3)
        self.assertTrue(all("native installer" in a["scope"] for a in qt))
        self.assertFalse(any(a["name"] in {"pyside6-essentials", "shiboken6"}
                             for a in plan["unresolved"]))

    def test_no_native_override_does_not_claim_legacy_qt_source_coverage(self):
        rows = [dict(inventory_row(name, "6.12.0"), source_archive=None)
                for name in ("pyside6-essentials", "shiboken6")]
        plan = sources.plan_sources({"artifacts": rows}, include_native=False)
        self.assertEqual(plan["artifacts"], [])
        self.assertEqual({a["version"] for a in plan["unresolved"]}, {"6.12.0"})
        self.assertTrue(all(a["severity"] == "blocker" for a in plan["unresolved"]))

    def test_unreviewed_qt_version_cannot_silently_use_native_source_override(self):
        row = dict(inventory_row("shiboken6", "6.13.0"), source_archive=None)
        with self.assertRaisesRegex(ValueError, "Unreviewed.*Qt version"):
            sources.plan_sources({"artifacts": [row]})

    def test_conflicting_sources_for_one_version_are_rejected(self):
        first = inventory_row()
        second = inventory_row(data=b"conflicting upstream bytes")
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            sources.plan_sources({"artifacts": [first, second]}, include_native=False)

    def test_download_verifies_source_bytes_and_records_relative_path(self):
        data = source_archive()
        plan = sources.plan_sources({"artifacts": [inventory_row(data=data)]}, include_native=False)
        with tempfile.TemporaryDirectory() as tmp:
            entry = sources.store_artifact(plan["artifacts"][0], Path(tmp),
                                           opener=lambda *a, **k: io.BytesIO(data))
            self.assertEqual((Path(tmp) / entry["path"]).read_bytes(), data)
            self.assertEqual(entry["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(entry["bytes"], len(data))
            self.assertFalse(Path(entry["path"]).is_absolute())

    def test_hash_mismatch_leaves_no_accepted_archive(self):
        row = inventory_row()
        spec = sources.plan_sources({"artifacts": [row]}, include_native=False)["artifacts"][0]
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                sources.store_artifact(spec, Path(tmp), opener=lambda *a, **k: io.BytesIO(b"bad"))
            self.assertFalse((Path(tmp) / spec["path"]).exists())

    def test_wheel_and_html_payloads_cannot_masquerade_as_source(self):
        wheel = io.BytesIO()
        with ZipFile(wheel, "w") as archive:
            archive.writestr("demo.py", "pass\n")
            archive.writestr("demo-1.0.dist-info/WHEEL", "Wheel-Version: 1.0\n")
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in [("fake.zip", wheel.getvalue()), ("fake.tar.gz", b"<html>error</html>")]:
                path = Path(tmp) / name
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    sources.validate_archive(path)

    def test_sdist_can_include_nested_wheel_metadata_test_fixtures(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "real-source.zip"
            with ZipFile(path, "w") as archive:
                archive.writestr("demo-1.0/src/demo.py", "pass\n")
                archive.writestr("demo-1.0/tests/fixtures/demo-0.1.dist-info/WHEEL", "Wheel-Version: 1.0\n")
            self.assertIn("demo-1.0/src/demo.py", sources.validate_archive(path))

    def test_validation_never_extracts_and_rejects_unsafe_archive_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "unsafe.tar.gz"
            with tarfile.open(path, "w:gz") as archive:
                data = b"untrusted"
                info = tarfile.TarInfo("../escape.py")
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
            with self.assertRaisesRegex(ValueError, "Unsafe"):
                sources.validate_archive(path)
            self.assertEqual(list(Path(tmp).iterdir()), [path])

    def test_manifest_detects_tampering_and_path_escape(self):
        data = source_archive()
        spec = sources.plan_sources({"artifacts": [inventory_row(data=data)]}, include_native=False)["artifacts"][0]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = sources.store_artifact(spec, root, opener=lambda *a, **k: io.BytesIO(data))
            manifest = {"schema_version": 1, "artifacts": [entry], "unresolved": []}
            sources.validate_manifest(manifest, root)
            (root / entry["path"]).write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                sources.validate_manifest(manifest, root)
            entry["path"] = "../escape.tar.gz"
            with self.assertRaisesRegex(ValueError, "Unsafe"):
                sources.validate_manifest(manifest, root)

    def test_readiness_blocks_obligated_gaps_but_not_optional_provenance(self):
        manifest = {"schema_version": 1, "artifacts": [], "unresolved": [
            {"name": "libsodium", "severity": "information", "reason": "stable tag provenance"}]}
        with tempfile.TemporaryDirectory() as tmp:
            sources.validate_manifest(manifest, Path(tmp), require_resolved=True)
            manifest["unresolved"].append({"name": "qtbase", "severity": "blocker", "reason": "missing source"})
            with self.assertRaisesRegex(ValueError, "qtbase"):
                sources.validate_manifest(manifest, Path(tmp), require_resolved=True)

    def test_debugger_source_pack_requires_vendored_epl_payload(self):
        data = source_archive()
        spec = sources.plan_sources({"artifacts": [inventory_row("debugpy", data=data)]},
                                    include_native=False)["artifacts"][0]
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "Missing covered source payload"):
                sources.store_artifact(spec, Path(tmp), opener=lambda *a, **k: io.BytesIO(data))

    def test_local_transformation_is_copied_with_hash_and_detects_changes(self):
        self.assertTrue(hasattr(sources, "store_local_evidence"), "local transformation collection is missing")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = root / "runtime_resources.py"
            original.write_bytes(b"# exact local wheel transformation\n")
            pack = root / "pack"
            entry = sources.store_local_evidence(original, pack, "napari-resources-transformation",
                                                 "1.0.1+seisgen.1", "scripts/release/runtime_resources.py")
            self.assertEqual((pack / entry["path"]).read_bytes(), original.read_bytes())
            self.assertEqual(entry["url"], "local:scripts/release/runtime_resources.py")
            sources.validate_manifest({"schema_version": 1, "artifacts": [entry], "unresolved": []}, pack)
            (pack / entry["path"]).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                sources.validate_manifest({"schema_version": 1, "artifacts": [entry], "unresolved": []}, pack)


if __name__ == "__main__":
    unittest.main()
