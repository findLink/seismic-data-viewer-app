"""Flatten native-installer wheel notices while preserving every original byte."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import unicodedata

ROOT = Path(__file__).resolve().parents[2]
GENERATOR = "seisgen-portable-wheel-notices-v1"
MAX_BASENAME = 50


def _reject_link(path):
    if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
        raise ValueError("Unsafe symlink or junction: " + str(path))


def _source_files(source):
    def scan_error(error):
        raise error

    files = []
    for current, directories, names in os.walk(source, followlinks=False, onerror=scan_error):
        for name in directories + names:
            path = Path(current) / name
            _reject_link(path)
            if name in names:
                if not stat.S_ISREG(path.stat().st_mode):
                    raise ValueError("Notice source is not a regular file: " + str(path))
                files.append(path)
    return sorted(files, key=lambda path: path.relative_to(source).as_posix())


def _check_destination(destination):
    _reject_link(destination)
    _reject_link(destination.parent)
    if not destination.exists():
        return
    if not destination.is_dir():
        raise ValueError("Destination is not an owned notice directory")
    entries = list(destination.iterdir())
    if not entries:
        return
    for path in entries:
        _reject_link(path)
    try:
        index = json.loads((destination / "INDEX.json").read_text(encoding="utf-8"))
        if index.get("generator") != GENERATOR or index.get("schema_version") != 1:
            raise ValueError("Unrecognized owner")
        names = [row["installed_path"] for row in index["files"]]
        if any(not isinstance(name, str) or Path(name).name != name or "\\" in name
               or name in {".", "..", "INDEX.json"} for name in names):
            raise ValueError("Unsafe prior index")
        expected = set(names) | {"INDEX.json"}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError("Destination is not an owned notice directory: " + str(destination)) from exc
    if {path.name for path in entries} != expected or any(not path.is_file() for path in entries):
        raise ValueError("Unrecognized files in owned notice directory; preserving destination")


def _short_name(number, original):
    clean = unicodedata.normalize("NFKD", original).encode("ascii", "ignore").decode()
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", clean).strip(" .") or "NOTICE.txt"
    stem, suffix = os.path.splitext(clean)
    if len(suffix) > 10:
        stem, suffix = clean, ""
    prefix = f"{number:04d}-"
    return prefix + stem[:MAX_BASENAME - len(prefix) - len(suffix)] + suffix


def prepare_wheel_notices(source=ROOT / "third_party/licenses",
                          destination=ROOT / "release/legal/licenses/wheels") -> Path:
    """Return a flat indexed notice directory; regenerate only our owned output.

    INDEX.json maps package/wheel/relative_path and original_path to each short
    installed_path, bytes and SHA256. Source files are never edited. Existing
    foreign files, symlinks, junctions and overlapping directories are rejected.
    """
    source, destination = Path(source), Path(destination)
    _reject_link(source)
    if not source.is_dir():
        raise ValueError("Notice source directory is missing: " + str(source))
    source_resolved, destination_resolved = source.resolve(), destination.resolve()
    if (source_resolved.is_relative_to(destination_resolved)
            or destination_resolved.is_relative_to(source_resolved)):
        raise ValueError("Source and destination overlap")
    files = _source_files(source)
    _check_destination(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".portable-notices-", dir=destination.parent))
    backup = None
    committed = False
    try:
        rows, installed = [], set()
        for number, path in enumerate(files, 1):
            relative = path.relative_to(source)
            name = _short_name(number, path.name)
            if name.casefold() in installed or len(name.encode("ascii")) > MAX_BASENAME:
                raise ValueError("Portable notice filename collision or excessive length")
            installed.add(name.casefold())
            flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
            with os.fdopen(os.open(path, flags), "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise ValueError("Notice source is not a regular file: " + str(path))
                data = stream.read()
            target = staging / name
            target.write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                raise ValueError("Copied notice SHA256 mismatch: " + str(relative))
            parts = relative.parts
            rows.append(dict(package=parts[0] if len(parts) > 1 else "",
                             wheel=parts[1] if len(parts) > 2 else "",
                             relative_path=Path(*parts[2:]).as_posix() if len(parts) > 2 else relative.name,
                             original_path=relative.as_posix(), installed_path=name,
                             bytes=len(data), sha256=digest))
        if len(rows) != len(files) or len(installed) != len(files):
            raise ValueError("Notice files were dropped or collided")
        index = dict(schema_version=1, generator=GENERATOR, source_file_count=len(files), files=rows)
        (staging / "INDEX.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if destination.exists():
            backup = Path(tempfile.mkdtemp(prefix=".portable-notices-old-", dir=destination.parent))
            backup.rmdir()
            destination.rename(backup)
        try:
            staging.rename(destination)
            committed = True
        except OSError:
            if backup is not None:
                backup.rename(destination)
                backup = None
            raise
        return destination
    finally:
        if staging.exists():
            shutil.rmtree(staging)
        if committed and backup is not None and backup.exists():
            shutil.rmtree(backup)
