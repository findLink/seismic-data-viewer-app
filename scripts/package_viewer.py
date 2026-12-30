"""Create the portable viewer source/launcher archive (no generated data)."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import hashlib
import json
import re


def validate_licenses(root):
    inventory = json.loads((root / "third_party/dependency_inventory.json").read_text(encoding="utf-8"))
    actual = hashlib.sha256((root / "scripts/view_napari.py.lock").read_bytes()).hexdigest()
    if actual != inventory["lock_sha256"]:
        raise ValueError("Dependency lock changed: regenerate and review third-party licenses before packaging")
    for name in ("THIRD_PARTY_NOTICES.txt", "COMMERCIAL_LICENSE_REVIEW.txt",
                 "third_party/reviewed_packages.csv", "third_party/upstream/qt/README.txt"):
        if not (root / name).is_file():
            raise ValueError(f"Missing third-party document: {name}")
    names = {r["name"] for r in inventory["artifacts"]}
    lock_text = (root / "scripts/view_napari.py.lock").read_text(encoding="utf-8")
    macos_thresholds = {(int(a), int(b)) for a, b in re.findall(r"macosx_(\d+)_(\d+)_", lock_text)
                       if int(a) >= 14 and (int(a), int(b)) != (14, 0)}
    for major, minor in macos_thresholds:
        for arch in ("arm64", "x86_64"):
            if f"macos-{major}.{minor}-{arch}" not in inventory["target_packages"]:
                raise ValueError("Missing license coverage for a newer supported macOS wheel selection")
    for target, packages in inventory["target_packages"].items():
        covered = {r["name"] for r in inventory["artifacts"] if target in r["targets"]}
        if covered != set(packages):
            raise ValueError(f"Incomplete wheel license coverage: {target}")
    expected = set().union(*map(set, inventory["target_packages"].values()))
    if names != expected or any(n.startswith("pyqt") or n == "pyside6-addons" for n in names):
        raise ValueError("Missing or unexpected dependency in license inventory")
    review = json.loads((root / "third_party/review_summary.json").read_text(encoding="utf-8"))
    if review["lock_sha256"] != actual or set(review["packages"]) != names:
        raise ValueError("Dependency review is stale or incomplete")
    preparation = review.get("runtime_preparation", {})
    for key in ("policy", "helper", "evidence"):
        item = preparation.get(key)
        if not item or hashlib.sha256((root / item["path"]).read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError("Runtime exclusion implementation or evidence changed: re-review before packaging")
    policy = json.loads((root / preparation["policy"]["path"]).read_text(encoding="utf-8"))
    evidence = json.loads((root / preparation["evidence"]["path"]).read_text(encoding="utf-8"))
    lxml_wheels = {r["wheel"] for r in inventory["artifacts"] if r["name"] == "lxml"}
    if {r["wheel"] for r in evidence["artifacts"]} != lxml_wheels:
        raise ValueError("Missing platform-specific lxml resource-removal evidence")
    for artifact in evidence["artifacts"]:
        if set(artifact["resource_hashes"]) != set(policy["sentinels"]):
            raise ValueError("Incomplete lxml resource fingerprint evidence")
        for path, digest in artifact["resource_hashes"].items():
            approved = policy["sentinels"][path]
            if digest not in ([approved] if isinstance(approved, str) else approved):
                raise ValueError("lxml resource fingerprint differs from reviewed policy")
    for record in inventory["artifacts"]:
        for file in record["license_files"]:
            path = root / file["path"]
            path.resolve().relative_to(root.resolve())
            if hashlib.sha256(path.read_bytes()).hexdigest() != file["sha256"]:
                raise ValueError(f"Changed license evidence: {path}")
    for folder, manifest_name, rows_key in (("qt", "provenance.json", "files"),
                                             ("common", "PROVENANCE.json", None)):
        base = root / "third_party/upstream" / folder
        manifest = json.loads((base / manifest_name).read_text(encoding="utf-8"))
        if folder == "qt" and (manifest.get("failures") or manifest.get("errors")):
            raise ValueError("Qt notice collection contains retrieval failures")
        records = manifest[rows_key] if rows_key else manifest
        for file in records:
            if hashlib.sha256((base / file["path"]).read_bytes()).hexdigest() != file["sha256"]:
                raise ValueError(f"Changed upstream notice: {file['path']}")


def build_archive(root, destination):
    root = Path(root)
    destination = Path(destination)
    validate_licenses(root)
    files = (
        "Open Viewer.command", "Open Viewer.bat", "docs/USER-GUIDE.txt", "README.md",
        "scripts/view_napari.py", "scripts/view_napari.py.lock",
        "scripts/viewer_ui.py", "scripts/viewer_help.py", "scripts/viewer_runtime.py",
        "scripts/viewer_paths.py", "scripts/viewer_release_runtime.py",
        "scripts/viewer_brand.py", "release/assets/app-icon.png",
        "scripts/check_viewer_distribution.py",
        "scripts/launch_viewer_windows.ps1",
        "THIRD_PARTY_NOTICES.txt", "COMMERCIAL_LICENSE_REVIEW.txt",
    )
    files += tuple(str(path.relative_to(root)) for path in sorted((root / "third_party").rglob("*"))
                   if path.is_file() and "__pycache__" not in path.parts)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
        for name in files:
            if (root / name).is_symlink():
                raise ValueError(f"Refusing to package symlink: {name}")
            archive.write(root / name, f"Seismic-Data-Viewer/{name}")
    return destination


def main():
    root = Path(__file__).resolve().parents[1]
    destination = build_archive(root, root / "dist" / "Seismic-Data-Viewer-source.zip")
    print(destination)


if __name__ == "__main__":
    main()
