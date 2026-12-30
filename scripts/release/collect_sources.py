"""Collect third-party source archives without extracting or executing them.

Run with Python 3.9+: python3 scripts/release/collect_sources.py
Verify offline: python3 scripts/release/collect_sources.py --verify
Use --require-resolved to reject outstanding mandatory-source blockers as well.
The manifest describes evidence, not a universal license clearance.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import tarfile
import tempfile
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile, is_zipfile

ROOT = Path(__file__).resolve().parents[2]
NATIVE_QT_VERSION = "6.11.2"
LEGACY_LAUNCHER_QT_VERSION = "6.12.0"
COPYLEFT_PACKAGES = {"certifi", "tqdm", "debugpy", "pyzmq", "pyside6-essentials", "shiboken6"}
SOURCE_SUFFIXES = {".py", ".pyx", ".pxd", ".c", ".h", ".cpp", ".hpp", ".cc", ".rs", ".f", ".f90", ".cmake", ".dat"}
TRUSTED_HOSTS = {"files.pythonhosted.org", "download.qt.io", "github.com", "codeload.github.com",
                 "download.libsodium.org", "www.python.org"}

# Qt hashes are published alongside these archives at <url>.sha256.
# Other native hashes pin the bytes actually downloaded from the named upstream.
NATIVE_SOURCES = [
    ("qtbase", "6.11.2", "qtbase-everywhere-src-6.11.2.tar.xz",
     "https://download.qt.io/official_releases/qt/6.11/6.11.2/submodules/qtbase-everywhere-src-6.11.2.tar.xz",
     "5b2e00eccaf5a4d8c14134ffa0ea8dfd0a35ae1ffc7f8d87fa4305a1ed23cf22", 50582668,
     "LGPL native installer Qt6.11.2 Core/Gui/Widgets/DBus/OpenGL/OpenGLWidgets/PrintSupport/Test and bundled source; legacy launcher6.12.0 excluded"),
    ("qtsvg", "6.11.2", "qtsvg-everywhere-src-6.11.2.tar.xz",
     "https://download.qt.io/official_releases/qt/6.11/6.11.2/submodules/qtsvg-everywhere-src-6.11.2.tar.xz",
     "d594337feca84c26fb67fe87b85e6a5c12fda404b611d905f9d138210c311876", 2341860,
     "LGPL native installer Qt6.11.2 Svg/SvgWidgets and bundled source; legacy launcher6.12.0 excluded"),
    ("pyside-setup", "6.11.2", "pyside-setup-everywhere-src-6.11.2.tar.xz",
     "https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.2-src/pyside-setup-everywhere-src-6.11.2.tar.xz",
     "cba47efbaad1bedd529725cbc14e21f156c7a19366f07b3edfbb076ffd7afdf8", 18053248,
     "LGPL native installer PySide6 Essentials/Shiboken6 6.11.2, build_scripts/CMake source; overrides legacy launcher inventory6.12.0 only for native release"),
    ("libzmq", "4.3.5", "zeromq-4.3.5.tar.gz",
     "https://github.com/zeromq/libzmq/releases/download/v4.3.5/zeromq-4.3.5.tar.gz",
     "6653ef5910f17954861fe72332e68b03ca6e4d9c7160eb3a8de5a5a913bfab43", 2530237,
     "MPL-2.0 ZeroMQ bundled in pyzmq 27.2.0; build recipe is in pyzmq sdist"),
    ("libsodium", "1.0.22-stable", "libsodium-1.0.22-stable.tar.gz",
     "https://download.libsodium.org/libsodium/releases/libsodium-1.0.22-stable.tar.gz",
     "d862511f0ef382b5a6fab6909b511053d4ff62ea11cfd820ac6269d0a0993e9d", 2099545,
     "Optional ISC source for pyzmq bundled libsodium; rolling stable snapshot, correspondence unproven"),
    ("pywin32", "312", "pywin32-b312.tar.gz",
     "https://codeload.github.com/mhammond/pywin32/tar.gz/refs/tags/b312",
     "71d959a9f18cf86001e5dca1e30d5046c187eabbb08112cb6ff01e04689f6f7b", 4807297,
     "Optional PSF source for Windows-only pywin32; upstream release tag"),
    ("cpython", "3.12.15", "Python-3.12.15.tar.xz",
     "https://www.python.org/ftp/python/3.12.15/Python-3.12.15.tar.xz",
     "c2c4321961fab0fb999d66e0cecf521c2ab3994c7992873ea99e306c1094fd5a", 20829824,
     "Optional PSF CPython release source; python-build-standalone patches are separate"),
    ("python-build-standalone", "20261003", "python-build-standalone-20261003.tar.gz",
     "https://codeload.github.com/astral-sh/python-build-standalone/tar.gz/refs/tags/20261003",
     "64204f49b71b9041dbcaf38becaca77681a7d04b851d5adb5fe0f7eec1e3c3c4", 463509,
     "Python runtime build source, patches, dependency license material; local runtime BUILD identifies 20261003"),
    ("publicsuffix-list", "e452c7058d6946bd76952b128c12f5ce87a5acb8",
     "publicsuffix-list-e452c7058d6946bd76952b128c12f5ce87a5acb8.tar.gz",
     "https://codeload.github.com/publicsuffix/list/tar.gz/e452c7058d6946bd76952b128c12f5ce87a5acb8",
     "896888c7a1531d1a5d84cb1632a70a8d5325699d8f59fec4a6be882d05f25bad", 302452,
     "MPL-2.0 preferred Public Suffix List source at commit identified by QtBase6.11.2 libpsl/qt_attribution.json; Qt generator and patch are in qtbase"),
]

REQUIRED_PAYLOADS = {
    "certifi": ("/certifi/cacert.pem", "/certifi/core.py"),
    "tqdm": ("/tqdm/std.py",),
    "debugpy": ("/src/debugpy/_vendored/pydevd/pydevd.py",
                "/src/debugpy/_vendored/pydevd/_pydevd_bundle/pydevd_cython.pyx"),
    "pyzmq": ("/CMakeLists.txt", "/buildutils/bundle.py", "/tools/install_libzmq.sh"),
    "libzmq": ("/src/zmq.cpp", "/include/zmq.h"),
    "qtbase": ("/src/corelib/global/qglobal.cpp", "/src/3rdparty/libpsl/psl_data.cpp",
               "/src/3rdparty/libpsl/qtpatches.diff", "/util/update_public_suffix_list.sh"),
    "qtsvg": ("/src/svg/qsvgrenderer.cpp",),
    "pyside-setup": ("/sources/pyside6/libpyside/pyside.cpp",
                     "/sources/shiboken6/libshiboken/basewrapper.cpp"),
    "publicsuffix-list": ("/public_suffix_list.dat",),
    "pyinstaller": ("/bootloader/src/pyi_main.c", "/COPYING.txt"),
}

EXTRA_SDISTS = [
    ("pyinstaller", "6.22.3", "pyinstaller-6.22.3.tar.gz",
     "https://files.pythonhosted.org/packages/63/41/f90302845945abd4ed647933ff5ee7c6ac93983187be67f897b6cb613331/pyinstaller-6.22.3.tar.gz",
     "05eb2f5615503e72939a7224d68b4aff572c6b0438ee4a17d0a4b481f399362d", 4437180,
     "Build tool GPL-2.0-or-later with PyInstaller bootloader exception; source includes bootloader and license"),
    ("pyinstaller-hooks-contrib", "2026.8", "pyinstaller_hooks_contrib-2026.8.tar.gz",
     "https://files.pythonhosted.org/packages/c9/3b/fab1a12a21bf9223af012e5dd002b7d4265683d21d9fabbd0ccb347316e4/pyinstaller_hooks_contrib-2026.8.tar.gz",
     "4d825786ad7a9b7dbcc52d612748a34562fe273461bcfd88f4d549c594bbf8f9", 176955,
     "PyInstaller build hooks; retain upstream licenses and exceptions"),
    ("setuptools", "84.0.0", "setuptools-84.0.0.tar.gz",
     "https://files.pythonhosted.org/packages/6d/44/f5da03a8ef95d369145c5bb53050e7877c9f3d312e128605fd9504829143/setuptools-84.0.0.tar.gz",
     "f4695c21257f0d9b537ec2692c941d02ee143b7cc1276941349a546573b2ef73", 1168449,
     "Optional build-tool source and vendored source notices"),
]


def canonical_name(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def safe_path(root, relative):
    path = PurePosixPath(relative)
    if not relative or path.is_absolute() or ".." in path.parts or "\\" in relative or ":" in relative:
        raise ValueError("Unsafe source path: " + relative)
    target = Path(root) / relative
    if not target.resolve().is_relative_to(Path(root).resolve()):
        raise ValueError("Unsafe source path: " + relative)
    return target


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_archive(path):
    """Inspect member names only. Never extract or execute untrusted archives."""
    path = Path(path)
    if path.name.lower().endswith(".whl"):
        raise ValueError("A wheel is not a source archive")
    try:
        if is_zipfile(path):
            with ZipFile(path) as archive:
                names = [i.filename for i in archive.infolist() if not i.is_dir()]
        else:
            with tarfile.open(path, "r:*") as archive:
                names = [i.name for i in archive if i.isfile()]
    except (tarfile.TarError, BadZipFile, EOFError, OSError) as exc:
        raise ValueError("Invalid source archive: " + str(path)) from exc
    for name in names:
        safe_path(Path("/source-member-check"), name)
    if any(n.endswith(".dist-info/WHEEL") and len(PurePosixPath(n).parts) <= 3 for n in names):
        raise ValueError("A wheel payload is not a source archive")
    if not any(PurePosixPath(n).suffix.lower() in SOURCE_SUFFIXES for n in names):
        raise ValueError("Archive has no recognizable source files: " + str(path))
    return names


def source_spec(row, directory):
    name, version, filename, url, digest, size, scope = row
    return dict(name=name, version=version, path=directory + "/" + filename,
                url=url, sha256=digest, bytes=size, scope=scope)


def plan_sources(inventory, include_native=True):
    """Deduplicate exact-version sdists; absent sources are never replaced by wheels."""
    unique = {}
    for package in inventory["artifacts"]:
        name = canonical_name(package["name"])
        if name == "lxml":
            continue
        key = name, package["version"]
        if key in unique and unique[key].get("source_archive") != package.get("source_archive"):
            raise ValueError("Conflicting source archives for " + str(key))
        unique[key] = package
    artifacts, unresolved = [], []
    for (name, version), package in sorted(unique.items()):
        if include_native and name in {"pyside6-essentials", "shiboken6"}:
            if version not in {NATIVE_QT_VERSION, LEGACY_LAUNCHER_QT_VERSION}:
                raise ValueError("Unreviewed legacy/native Qt version: " + name + " " + version)
            # The inventory belongs to the unchanged legacy source launcher.
            # The native installer deliberately pins its own matching Qt sources.
            continue
        source = package.get("source_archive")
        if not source:
            if include_native and name == "pywin32" and version == "312":
                continue
            unresolved.append(dict(name=name, version=version,
                                   severity="blocker" if name in COPYLEFT_PACKAGES else "information",
                                   reason="No exact-version source archive recorded; no wheel fallback used"))
            continue
        url = source["url"]
        filename = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
        if not filename.endswith((".tar.gz", ".tar.xz", ".tar.bz2", ".zip", ".tgz")):
            raise ValueError("Not a source archive URL: " + url)
        digest = source["hash"].removeprefix("sha256:")
        if not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("Invalid source SHA256 for " + name)
        scope = "Python sdist"
        if name == "debugpy":
            scope += "; includes vendored PyDev.Debugger EPL source and notices"
        if name == "pyzmq":
            scope += "; includes libzmq/libsodium wheel build recipes (native source separate)"
        if name in {"certifi", "tqdm"}:
            scope += "; MPL-covered package source"
        artifacts.append(source_spec((name, version, filename, url, digest, source["size"], scope), "python"))
    if include_native:
        artifacts.extend(source_spec(row, "native") for row in NATIVE_SOURCES)
        artifacts.extend(source_spec(row, "python") for row in EXTRA_SDISTS)
        unresolved.extend([
            dict(name="qt-pyside-wheel-build-correspondence", version=NATIVE_QT_VERSION, severity="blocker",
                 reason="Exact release source and upstream build scripts collected; target-wheel configure options, patches, and library replacement/relink instructions still require verification before proprietary distribution"),
            dict(name="final-native-payload", version="per-target", severity="blocker",
                 reason="Compare each final Mac/Windows frozen payload against source coverage, including all retained Qt modules and bundled MPL/EPL components; qtbase/qtsvg cover only the intended retained Qt libraries"),
            dict(name="libsodium", version="1.0.22-stable", severity="information",
                 reason="ISC source is optional; pyzmq uses a rolling stable URL, so this pinned snapshot is not proof of the wheel's exact libsodium commit; retain the actual binary's ISC notice"),
        ])
    return dict(schema_version=1, artifacts=artifacts, unresolved=unresolved)


def check_artifact(spec, destination):
    path = safe_path(destination, spec["path"])
    if sha256(path) != spec["sha256"]:
        raise ValueError("SHA256 mismatch: " + spec["path"])
    if spec.get("bytes") and path.stat().st_size != spec["bytes"]:
        raise ValueError("Size mismatch: " + spec["path"])
    if not spec["scope"].startswith("build-evidence"):
        validate_source_payload(spec, validate_archive(path))
    return dict(spec, bytes=path.stat().st_size)


def validate_source_payload(spec, names):
    for suffix in REQUIRED_PAYLOADS.get(spec["name"], ()):
        if not any(name.endswith(suffix) for name in names):
            raise ValueError("Missing covered source payload for " + spec["name"] + ": " + suffix)


def store_artifact(spec, destination, opener=urlopen):
    path = safe_path(destination, spec["path"])
    parsed = urlsplit(spec["url"])
    if parsed.scheme != "https" or parsed.hostname not in TRUSTED_HOSTS or parsed.username:
        raise ValueError("Not an approved upstream source URL: " + spec["url"])
    if path.exists():
        return check_artifact(spec, destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as stream:
            partial = Path(stream.name)
            with opener(Request(spec["url"], headers={"User-Agent": "Seisgen-source-collector/1"}), timeout=60) as response:
                shutil.copyfileobj(response, stream, length=1024 * 1024)
        if sha256(partial) != spec["sha256"]:
            raise ValueError("SHA256 mismatch: " + spec["path"])
        if spec.get("bytes") and partial.stat().st_size != spec["bytes"]:
            raise ValueError("Size mismatch: " + spec["path"])
        validate_source_payload(spec, validate_archive(partial))
        partial.replace(path)
        return dict(spec, bytes=path.stat().st_size)
    finally:
        if partial is not None:
            partial.unlink(missing_ok=True)


def store_local_evidence(source, destination, name, version, provenance):
    source = Path(source)
    path = safe_path(destination, "evidence/" + source.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, path)
    return dict(name=name, version=version, path=path.relative_to(destination).as_posix(),
                url="local:" + provenance, sha256=sha256(path), bytes=path.stat().st_size,
                scope="build-evidence; exact local transformation/configuration, not proprietary application source")


def validate_manifest(manifest, destination, require_resolved=False):
    if manifest.get("schema_version") != 1:
        raise ValueError("Unsupported source manifest schema")
    seen = set()
    for spec in manifest["artifacts"]:
        if spec["path"] in seen:
            raise ValueError("Duplicate source path: " + spec["path"])
        seen.add(spec["path"])
        check_artifact(spec, destination)
    blockers = [entry["name"] for entry in manifest["unresolved"] if entry.get("severity", "blocker") == "blocker"]
    if require_resolved and blockers:
        raise ValueError("Unresolved corresponding-source obligations: " + ", ".join(blockers))


def collect(inventory, destination, jobs=4):
    plan = plan_sources(inventory)
    manifest = dict(schema_version=1, artifacts=[], unresolved=list(plan["unresolved"]))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(store_artifact, spec, destination): spec for spec in plan["artifacts"]}
        for future in as_completed(futures):
            spec = futures[future]
            try:
                manifest["artifacts"].append(future.result())
                print("verified " + spec["path"], flush=True)
            except Exception as exc:
                manifest["unresolved"].append(dict(name=spec["name"], version=spec["version"],
                    severity="blocker" if spec["name"] in COPYLEFT_PACKAGES | {"qtbase", "qtsvg", "pyside-setup", "libzmq", "publicsuffix-list"} else "information",
                    reason="Source acquisition failed: " + str(exc)))
    transformation = ROOT / "scripts/release/runtime_resources.py"
    if transformation.exists():
        manifest["artifacts"].append(store_local_evidence(transformation, destination,
            "napari-resources-transformation", "1.0.1+seisgen.1", "scripts/release/runtime_resources.py"))
    else:
        manifest["unresolved"].append(dict(name="napari-resources-transformation", severity="blocker",
            reason="Local source transformation scripts/release/runtime_resources.py is missing"))
    runtime_config = ROOT / "out/release-build/venv/pyvenv.cfg"
    if runtime_config.exists():
        values = dict(line.split(" = ", 1) for line in runtime_config.read_text().splitlines() if " = " in line)
        runtime = Path(values["home"]).parent
        if (runtime / "BUILD").exists():
            build = (runtime / "BUILD").read_text().strip()
            for file in (runtime / "BUILD", runtime / "lib/python3.12/LICENSE.txt",
                         runtime / "lib/python3.12/_sysconfigdata__darwin_darwin.py"):
                if file.exists():
                    manifest["artifacts"].append(store_local_evidence(file, destination,
                        "python-runtime-" + file.name, build, "python-runtime/" + file.relative_to(runtime).as_posix()))
            if build != "20261003":
                manifest["unresolved"].append(dict(name="python-build-standalone", version=build,
                    severity="information", reason="Collected standalone build source is 20261003; actual runtime BUILD differs"))
    manifest["artifacts"].sort(key=lambda item: item["path"])
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, default=ROOT / "third_party/dependency_inventory.json")
    parser.add_argument("--destination", type=Path, default=ROOT / "out/release-sources")
    parser.add_argument("--manifest", type=Path, default=ROOT / "release/source-manifest.json")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--require-resolved", action="store_true")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.verify:
        manifest = json.loads(args.manifest.read_text())
    else:
        manifest = collect(json.loads(args.inventory.read_text()), args.destination, args.jobs)
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.write_text(json.dumps(manifest, indent=2) + "\n")
    validate_manifest(manifest, args.destination, require_resolved=args.require_resolved)
    blockers = sum(entry.get("severity", "blocker") == "blocker" for entry in manifest["unresolved"])
    print(f"{len(manifest['artifacts'])} verified artifacts; {blockers} unresolved mandatory-source checks")


if __name__ == "__main__":
    main()
