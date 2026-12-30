# /// script
# requires-python = ">=3.12"
# dependencies = ["packaging"]
# ///
"""Collect exact-wheel license evidence for the viewer's locked Python 3.12 targets.

uv run scripts/audit_viewer_licenses.py
Uses HTTP ranges to inspect wheels without installing foreign-platform binaries.
This gathers evidence; it does not turn license metadata into legal approval.
"""
import csv
import email
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path, PurePosixPath
import re
import struct
import time
import tomllib
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen
from zipfile import ZipFile

from packaging.markers import Marker, default_environment
from packaging.tags import compatible_tags, cpython_tags, mac_platforms
from packaging.utils import canonicalize_name, parse_wheel_filename

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "scripts/view_napari.py.lock"
DEST = ROOT / "third_party"
TARGETS = {
    "macos-arm64": ("darwin", "Darwin", "arm64", list(mac_platforms((14, 0), "arm64"))),
    "macos-x86_64": ("darwin", "Darwin", "x86_64", list(mac_platforms((14, 0), "x86_64"))),
    "windows-x86_64": ("win32", "Windows", "AMD64", ["win_amd64"]),
}


def extend_macos_targets(lock):
    """A newer OS may select a different wheel than macOS 14 for the same pin."""
    versions = {(int(a), int(b)) for p in lock["package"] for w in p.get("wheels", [])
                for a, b in re.findall(r"macosx_(\d+)_(\d+)_", w["url"]) if int(a) >= 14}
    for version in sorted(versions - {(14, 0)}):
        for arch in ("arm64", "x86_64"):
            TARGETS[f"macos-{version[0]}.{version[1]}-{arch}"] = (
                "darwin", "Darwin", arch, list(mac_platforms(version, arch)))


def fetch(url, headers=None):
    for attempt in range(4):
        try:
            with urlopen(Request(url, headers=headers or {}), timeout=40) as response:
                return response.status, dict(response.headers), response.read()
        except Exception:
            if attempt == 3:
                raise
            time.sleep(1 + attempt)


class RemoteWheel(io.RawIOBase):
    """Seekable read-only HTTP archive; each fetched block is cached locally."""
    BLOCK = 65536

    def __init__(self, url, size):
        self.url, self.size, self.position = url, size, 0
        self.blocks = {}
        self.full = None

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=0):
        self.position = offset + (0 if whence == 0 else self.position if whence == 1 else self.size)
        return self.position

    def read(self, size=-1):
        end = self.size if size < 0 else min(self.size, self.position + size)
        start = self.position
        if end <= start:
            return b""
        chunks = []
        for block in range(start // self.BLOCK, (end - 1) // self.BLOCK + 1):
            lo, hi = block * self.BLOCK, min((block + 1) * self.BLOCK, self.size)
            if block not in self.blocks and self.full is None:
                status, _, data = fetch(self.url, {"Range": f"bytes={lo}-{hi - 1}"})
                if status == 200:
                    if len(data) != self.size:
                        raise ValueError("Invalid archive size")
                    self.full = data
                elif status == 206 and len(data) == hi - lo:
                    self.blocks[block] = data
                else:
                    raise ValueError("Invalid HTTP range response")
            data = self.full[lo:hi] if self.full is not None else self.blocks[block]
            chunks.append(data[max(start - lo, 0):min(end - lo, hi - lo)])
        self.position = end
        return b"".join(chunks)


def selected_packages(lock, target):
    platform, system, machine, _ = TARGETS[target]
    env = default_environment()
    env.update(sys_platform=platform, platform_system=system, platform_machine=machine,
               os_name="nt" if platform == "win32" else "posix", python_version="3.12",
               python_full_version="3.12.15", implementation_name="cpython",
               implementation_version="3.12.15", extra="")
    index = {p["name"]: p for p in lock["package"]}
    selected, extras = set(), {}
    pending = list(lock["manifest"]["requirements"])
    while pending:
        requirement = pending.pop()
        if requirement.get("marker") and not Marker(requirement["marker"]).evaluate(env):
            continue
        name = canonicalize_name(requirement["name"])
        requested = set(requirement.get("extra", requirement.get("extras", [])))
        added = requested - extras.get(name, set())
        first = name not in selected
        if not first and not added:
            continue
        package = index[name]
        if first:
            selected.add(name)
            pending.extend(package.get("dependencies", []))
        extras.setdefault(name, set()).update(requested)
        for extra in added:
            pending.extend(package.get("optional-dependencies", {}).get(extra, []))
    return selected


def choose_wheel(package, target):
    platforms = TARGETS[target][3]
    tags = list(cpython_tags((3, 12), platforms=platforms))
    tags += list(compatible_tags((3, 12), interpreter="cp312", platforms=platforms))
    ranks = {tag: i for i, tag in enumerate(tags)}
    candidates = []
    for wheel in package.get("wheels", []):
        filename = unquote(urlsplit(wheel["url"]).path.rsplit("/", 1)[1])
        _, _, _, wheel_tags = parse_wheel_filename(filename)
        matches = [ranks[t] for t in wheel_tags if t in ranks]
        if matches:
            candidates.append((min(matches), filename, wheel))
    if not candidates:
        raise ValueError(f"No Python 3.12 wheel: {package['name']} / {target}")
    _, filename, wheel = min(candidates, key=lambda x: x[0])
    return filename, wheel


def evidence_file(name):
    path = PurePosixPath(name)
    base = path.name.lower()
    return (any(part.lower() in ("licenses", "licences", "legal") for part in path.parts)
            or base.startswith(("thirdpartynotice", "thirdpartylicense"))
            or bool(re.search(r"(^|[._-])(licen[cs]es?|copying|copyright|notice|authors|ofl|ftl|third[-_]party)([._-]|$)", base)))


def font_notices(content):
    """Extract copyright/license name records from TrueType fonts without font libraries."""
    tables = struct.unpack_from(">H", content, 4)[0]
    for i in range(tables):
        tag, _, offset, _ = struct.unpack_from(">4sIII", content, 12 + i * 16)
        if tag != b"name":
            continue
        _, count, strings = struct.unpack_from(">HHH", content, offset)
        records = set()
        for n in range(count):
            platform, _, _, name_id, size, start = struct.unpack_from(">6H", content, offset + 6 + 12 * n)
            if name_id not in (0, 8, 9, 13, 14):
                continue
            raw = content[offset + strings + start:offset + strings + start + size]
            text = raw.decode("utf-16-be" if platform in (0, 3) else "mac_roman", errors="replace")
            records.add((name_id, text))
        return [{"name_id": k, "text": v} for k, v in sorted(records)]
    return []


def inspect_wheel(package, filename, wheel, targets):
    output = DEST / "licenses" / f"{package['name']}-{package['version']}" / filename
    metadata = None
    extracted = []
    fonts = []
    with ZipFile(RemoteWheel(wheel["url"], wheel["size"])) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            name = entry.filename
            if name.endswith(".dist-info/METADATA"):
                metadata = archive.read(entry)
            if name.lower().endswith(".ttf"):
                fonts.append({"font": name, "notices": font_notices(archive.read(entry))})
            if evidence_file(name):
                parts = PurePosixPath(name).parts
                if ".." in parts or PurePosixPath(name).is_absolute():
                    raise ValueError("Unsafe wheel member path")
                content = archive.read(entry)  # ZipFile validates member CRC.
                destination = output.joinpath(*parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(content)
                extracted.append({"path": str(destination.relative_to(ROOT)),
                                  "sha256": hashlib.sha256(content).hexdigest()})
    if metadata is None:
        raise ValueError(f"Missing METADATA in {filename}")
    output.mkdir(parents=True, exist_ok=True)
    (output / "WHEEL-METADATA.txt").write_bytes(metadata)
    if fonts:
        font_path = output / "FONT-NOTICES.json"
        content = (json.dumps(fonts, ensure_ascii=False, indent=2) + "\n").encode()
        font_path.write_bytes(content)
        extracted.append({"path": str(font_path.relative_to(ROOT)),
                          "sha256": hashlib.sha256(content).hexdigest()})
    message = email.message_from_bytes(metadata)
    classifiers = [str(x) for x in message.get_all("Classifier", []) if str(x).startswith("License ::")]
    expression = str(message["License-Expression"]) if message.get("License-Expression") else None
    declared = str(message["License"]) if message.get("License") else None
    license_text = expression or "; ".join(classifiers)
    if not license_text:
        license_text = (declared or "UNDECLARED").strip().splitlines()[0]
    return {"name": package["name"], "version": package["version"], "targets": targets,
            "license_metadata": license_text, "license_expression": expression,
            "license_classifiers": classifiers, "declared_license": declared,
            "project_urls": [str(x) for x in message.get_all("Project-URL", [])], "home_page": str(message.get("Home-page", "")),
            "wheel": filename, "wheel_url": wheel["url"], "wheel_hash_expected": wheel["hash"],
            "source_archive": package.get("sdist"), "license_files": extracted,
            "metadata_path": str((output / "WHEEL-METADATA.txt").relative_to(ROOT))}


def main():
    lock_bytes = LOCK.read_bytes()
    lock = tomllib.loads(lock_bytes.decode())
    extend_macos_targets(lock)
    selected = {target: selected_packages(lock, target) for target in TARGETS}
    jobs = {}
    for package in lock["package"]:
        for target, names in selected.items():
            if package["name"] not in names:
                continue
            filename, wheel = choose_wheel(package, target)
            key = (package["name"], filename)
            if key not in jobs:
                jobs[key] = (package, filename, wheel, [])
            jobs[key][3].append(target)
    records = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        pending = {pool.submit(inspect_wheel, *job): key for key, job in jobs.items()}
        for future in as_completed(pending):
            record = future.result()
            records.append(record)
            if len(records) % 20 == 0:
                print(f"Collected {len(records)}/{len(jobs)} wheels", flush=True)
    records.sort(key=lambda r: (r["name"], r["wheel"]))
    inventory = {"scope": "Locked CPython 3.12.15 wheels; macOS 14+ arm64/x86_64 and Windows x86_64; evidence collection, not legal certification",
                 "lock_sha256": hashlib.sha256(lock_bytes).hexdigest(),
                 "target_packages": {k: sorted(v) for k, v in selected.items()}, "artifacts": records}
    DEST.mkdir(exist_ok=True)
    (DEST / "dependency_inventory.json").write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (DEST / "dependency_inventory.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["package", "version", "license_metadata", "targets", "wheel", "license_file_count", "source_archive"])
        for r in records:
            writer.writerow([r["name"], r["version"], r["license_metadata"], ", ".join(r["targets"]),
                             r["wheel"], len(r["license_files"]), (r["source_archive"] or {}).get("url", "")])
    print(f"Collected {len(records)} artifacts, {len(set(r['name'] for r in records))} packages", flush=True)


if __name__ == "__main__":
    main()
