"""Windows notice paths stay short without changing or omitting original bytes."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

try:
    from scripts.release import portable_notices
except ImportError:
    portable_notices = None


def write_notice(root, relative, data):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class PortableNoticesTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(portable_notices, "portable notice preparation is missing")

    def test_actual_installer_long_path_becomes_short_with_lossless_index(self):
        relative = ("jsonschema-specifications-2025.9.1/"
                    "jsonschema_specifications-2025.9.1-py3-none-any.whl/"
                    "jsonschema_specifications-2025.9.1.dist-info/licenses/COPYING")
        install_prefix = r"D:\a\seisgen-viewer\seisgen-viewer\out\release-build\安装验证\Seisgen Viewer\_internal\legal\licenses\wheels"
        # Reproduce the exact CI failure, whose path was already near MAX_PATH.
        self.assertGreater(len(install_prefix + "\\" + relative.replace("/", "\\")), 240)
        payload = b"Original copyright\r\nPermission granted.\n\x00\xff"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, destination = root / "source", root / "portable"
            original = write_notice(source, relative, payload)
            result = portable_notices.prepare_wheel_notices(source, destination)
            self.assertEqual(result, destination)
            index = json.loads((result / "INDEX.json").read_text())
            self.assertEqual(index["source_file_count"], 1)
            row = index["files"][0]
            self.assertEqual(row["package"], "jsonschema-specifications-2025.9.1")
            self.assertEqual(row["wheel"], "jsonschema_specifications-2025.9.1-py3-none-any.whl")
            self.assertEqual(row["relative_path"], "jsonschema_specifications-2025.9.1.dist-info/licenses/COPYING")
            self.assertEqual(row["original_path"], relative)
            self.assertEqual(row["installed_path"], "0001-COPYING")
            self.assertEqual((result / row["installed_path"]).read_bytes(), payload)
            self.assertEqual(original.read_bytes(), payload)
            self.assertEqual(row["bytes"], len(payload))
            self.assertEqual(row["sha256"], hashlib.sha256(payload).hexdigest())
            self.assertLess(len(install_prefix + "\\" + row["installed_path"]), 260)

    def test_colliding_and_long_original_names_all_roundtrip(self):
        fixtures = {
            "aaa/wheel.whl/licenses/LICENSE.txt": b"first original",
            "bbb/wheel.whl/licenses/LICENSE.txt": b"second original",
            "ccc/wheel.whl/licenses/" + "attribution" * 15 + ".txt": b"long name",
            "ddd/wheel.whl/licenses/NOTICE.txt": b"fourth original",
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for relative, payload in fixtures.items():
                write_notice(root / "source", relative, payload)
            destination = portable_notices.prepare_wheel_notices(root / "source", root / "portable")
            index = json.loads((destination / "INDEX.json").read_text())
            self.assertEqual({r["original_path"] for r in index["files"]}, set(fixtures))
            installed = [r["installed_path"] for r in index["files"]]
            self.assertEqual(len(set(n.casefold() for n in installed)), 4)
            self.assertTrue(all(len(n.encode("ascii")) <= 50 and "/" not in n for n in installed))
            for row in index["files"]:
                self.assertEqual((destination / row["installed_path"]).read_bytes(), fixtures[row["original_path"]])
                self.assertEqual(row["sha256"], hashlib.sha256(fixtures[row["original_path"]]).hexdigest())
            self.assertEqual({p.name for p in destination.iterdir()}, set(installed) | {"INDEX.json"})

    def test_reserved_windows_basename_gets_safe_number_prefix(self):
        self.assertEqual(portable_notices._short_name(1, "CON.txt"), "0001-CON.txt")

    def test_index_and_names_are_deterministic_across_creation_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixtures = [("a/wheel.whl/LICENSE", b"a"), ("z/wheel.whl/COPYING", b"z")]
            for source, items in ((root / "one", fixtures), (root / "two", list(reversed(fixtures)))):
                for relative, payload in items:
                    write_notice(source, relative, payload)
            one = portable_notices.prepare_wheel_notices(root / "one", root / "first")
            two = portable_notices.prepare_wheel_notices(root / "two", root / "second")
            self.assertEqual((one / "INDEX.json").read_bytes(), (two / "INDEX.json").read_bytes())

    def test_owned_destination_regenerates_without_stale_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = write_notice(root / "source", "a/wheel.whl/LICENSE", b"old")
            destination = portable_notices.prepare_wheel_notices(root / "source", root / "portable")
            old.unlink()
            write_notice(root / "source", "b/wheel.whl/COPYING", b"new")
            portable_notices.prepare_wheel_notices(root / "source", destination)
            self.assertEqual({p.name for p in destination.iterdir()}, {"0001-COPYING", "INDEX.json"})
            self.assertEqual((destination / "0001-COPYING").read_bytes(), b"new")

    def test_unowned_destination_and_unknown_added_files_are_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_notice(root / "source", "a/wheel.whl/LICENSE", b"notice")
            sentinel = write_notice(root / "foreign", "keep.txt", b"user data")
            with self.assertRaisesRegex(ValueError, "owned"):
                portable_notices.prepare_wheel_notices(root / "source", root / "foreign")
            self.assertEqual(sentinel.read_bytes(), b"user data")
            destination = portable_notices.prepare_wheel_notices(root / "source", root / "portable")
            extra = write_notice(destination, "user-added.txt", b"keep")
            with self.assertRaisesRegex(ValueError, "Unrecognized"):
                portable_notices.prepare_wheel_notices(root / "source", destination)
            self.assertEqual(extra.read_bytes(), b"keep")

    def test_source_and_destination_symlinks_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = write_notice(root / "outside", "LICENSE", b"outside")
            source = root / "source"
            source.mkdir()
            try:
                (source / "link").symlink_to(original)
            except (OSError, NotImplementedError):
                self.skipTest("This test account cannot create symlinks")
            with self.assertRaisesRegex(ValueError, "symlink"):
                portable_notices.prepare_wheel_notices(source, root / "portable")
            (source / "link").unlink()
            write_notice(source, "a/wheel.whl/LICENSE", b"notice")
            (root / "portable").symlink_to(root / "outside", target_is_directory=True)
            with self.assertRaisesRegex(ValueError, "symlink"):
                portable_notices.prepare_wheel_notices(source, root / "portable")
            self.assertEqual(original.read_bytes(), b"outside")

    def test_source_destination_overlap_cannot_delete_originals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = write_notice(root / "source", "a/wheel.whl/LICENSE", b"unchanged")
            for destination in (root / "source", root / "source/portable", root):
                with self.assertRaisesRegex(ValueError, "overlap"):
                    portable_notices.prepare_wheel_notices(root / "source", destination)
            self.assertEqual(original.read_bytes(), b"unchanged")

    def test_unreadable_source_directory_cannot_silently_drop_notices(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            write_notice(source, "a/wheel.whl/LICENSE", b"must not disappear")
            with patch("scripts.release.portable_notices.os.scandir", side_effect=PermissionError("unreadable")):
                with self.assertRaises(PermissionError):
                    portable_notices.prepare_wheel_notices(source, root / "portable")
            self.assertFalse((root / "portable").exists())

    def test_failed_install_and_rollback_preserve_owned_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_notice(root / "source", "a/wheel.whl/LICENSE", b"original")
            destination = portable_notices.prepare_wheel_notices(root / "source", root / "portable")
            rename = Path.rename

            def fail_new_install_and_restore(path, target):
                if path.name.startswith(".portable-notices-"):
                    raise OSError("simulated rename failure")
                return rename(path, target)

            with patch.object(Path, "rename", fail_new_install_and_restore):
                with self.assertRaises(OSError):
                    portable_notices.prepare_wheel_notices(root / "source", destination)
            backups = list(root.glob(".portable-notices-old-*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual((backups[0] / "0001-LICENSE").read_bytes(), b"original")


if __name__ == "__main__":
    unittest.main()
