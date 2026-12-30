"""Prepare the viewer's isolated environment without modifying upstream caches.

Only the explicitly reviewed, unused lxml ISO Schematron subtree is removed.
Other applications' environments and unknown resource replacements are rejected.
"""
import base64
import csv
from contextlib import contextmanager
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "third_party/runtime_exclusions.json"
NOTICE = "SEISGEN-RUNTIME-MODIFICATIONS.json"


def _locations(distribution, prefix, policy):
    prefix = Path(prefix).resolve()
    if not (prefix / "pyvenv.cfg").is_file():
        raise ValueError("Runtime cleanup requires a dedicated virtual environment")
    if distribution.metadata["Name"].lower() != "lxml" or distribution.version != policy["version"]:
        raise ValueError("Unreviewed lxml version; update the resource-removal review first")
    # Normalize system aliases such as macOS /var -> /private/var once, while
    # still checking for symlinks inside the environment's package subtree.
    site = Path(distribution.locate_file("")).resolve()
    tree = site / policy["excluded_tree"]
    info = site / f"lxml-{distribution.version}.dist-info"
    # Validate paths before creating a temp file or modifying any installed file.
    for path in (tree, info):
        try:
            path.resolve().relative_to(prefix)
        except ValueError as exc:
            raise ValueError("Dependency lies outside the dedicated environment") from exc
        current = path
        while current != prefix:
            if current.is_symlink():
                raise ValueError("Refusing to modify a symlinked dependency environment")
            current = current.parent
    if not info.is_dir() or not (info / "RECORD").is_file():
        raise ValueError("Missing installed lxml metadata/RECORD")
    for path in (info / "RECORD", info / NOTICE, info / ".SEISGEN-RUNTIME.lock"):
        if path.is_symlink():
            raise ValueError("Refusing symlinked dependency metadata")
    return tree, info


def _atomic_write(path, data):
    # Replace directory entries, never mutate hard-linked uv cache contents.
    fd, temporary = tempfile.mkstemp(prefix=".seisgen-write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.chmod(temporary, path.stat().st_mode & 0o777 if path.exists() else 0o644)
        os.replace(temporary, path)
    finally:
        if Path(temporary).exists():
            Path(temporary).unlink()


def verify_runtime(distribution=None, prefix=None, policy=None):
    distribution = distribution or importlib.metadata.distribution("lxml")
    prefix = Path(prefix or sys.prefix)
    policy = policy or json.loads(POLICY.read_text(encoding="utf-8"))
    tree, info = _locations(distribution, prefix, policy)
    return {"clean": not tree.exists(), "distribution": "lxml", "version": distribution.version,
            "excluded_tree": policy["excluded_tree"], "modification_notice": str(info / NOTICE)}


def _sanitize_lxml(distribution=None, prefix=None, policy=None):
    distribution = distribution or importlib.metadata.distribution("lxml")
    prefix = Path(prefix or sys.prefix)
    policy = policy or json.loads(POLICY.read_text(encoding="utf-8"))
    # Never let an edited policy expand this routine into a general file remover.
    if policy["distribution"] != "lxml" or policy["excluded_tree"] != "lxml/isoschematron":
        raise ValueError("Unsupported dependency exclusion policy")
    tree, info = _locations(distribution, prefix, policy)
    removed = {}
    if tree.exists():
        for relative, expected in policy["sentinels"].items():
            path = Path(distribution.locate_file(relative))
            if not path.resolve().is_relative_to(tree.resolve()) or path.is_symlink():
                raise ValueError("Resource fingerprint path is outside the reviewed subtree")
            fingerprints = {expected} if isinstance(expected, str) else set(expected)
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() not in fingerprints:
                raise ValueError(f"Unreviewed resource hash/fingerprint: {relative}")
        for path in tree.rglob("*"):
            if path.is_symlink():
                raise ValueError("Refusing to remove symlinked package resources")
            if path.is_file():
                relative = str(path.relative_to(tree.parent.parent)).replace(os.sep, "/")
                removed[relative] = hashlib.sha256(path.read_bytes()).hexdigest()

    record_path = info / "RECORD"
    original_record = record_path.read_bytes()
    notice_path = info / NOTICE
    original_notice = notice_path.read_bytes() if notice_path.exists() else None
    existing = json.loads(original_notice) if original_notice else {}
    report = {"policy_version": policy["policy_version"], "distribution": "lxml",
              "upstream_version": distribution.version, "excluded_tree": policy["excluded_tree"],
              "policy_sha256": hashlib.sha256(json.dumps(policy, sort_keys=True).encode()).hexdigest(),
              "removed_files": {**existing.get("removed_files", {}), **removed},
              "retained": "lxml.etree, XPath, XSLT and normal XML/SVG functionality",
              "reason": policy.get("reason", "Reviewed unused resource exclusion")}
    notice_bytes = (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if not removed and original_notice == notice_bytes:
        result = verify_runtime(distribution, prefix, policy)
        result["removed_files"] = []
        return result
    rows = list(csv.reader(io.StringIO(original_record.decode("utf-8"))))
    prefix_name = policy["excluded_tree"] + "/"
    notice_relative = f"{info.name}/{NOTICE}"
    rows = [row for row in rows if row and not row[0].replace("\\", "/").startswith(prefix_name)
            and row[0] != notice_relative]
    digest = base64.urlsafe_b64encode(hashlib.sha256(notice_bytes).digest()).decode().rstrip("=")
    rows.append([notice_relative, "sha256=" + digest, str(len(notice_bytes))])
    output = io.StringIO(newline="")
    csv.writer(output, lineterminator="\n").writerows(rows)
    # Rename the entire subtree first; restore it if metadata updates fail.
    with tempfile.TemporaryDirectory(prefix=".seisgen-prune-", dir=info) as staging:
        quarantined = Path(staging) / "removed-subpackage"
        moved = False
        try:
            if tree.exists():
                os.replace(tree, quarantined)
                moved = True
            _atomic_write(notice_path, notice_bytes)
            _atomic_write(record_path, output.getvalue().encode("utf-8"))
        except Exception:
            if moved:
                os.replace(quarantined, tree)
            _atomic_write(record_path, original_record)
            if original_notice is None:
                notice_path.unlink(missing_ok=True)
            else:
                _atomic_write(notice_path, original_notice)
            raise
    importlib.invalidate_caches()
    result = verify_runtime(distribution, prefix, policy)
    result["removed_files"] = sorted(removed)
    return result


@contextmanager
def _runtime_lock(info):
    with (info / ".SEISGEN-RUNTIME.lock").open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            stream.seek(0, 2)
            if stream.tell() == 0:
                stream.write(b"\0")
                stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


def sanitize_lxml(distribution=None, prefix=None, policy=None):
    distribution = distribution or importlib.metadata.distribution("lxml")
    prefix = Path(prefix or sys.prefix)
    policy = policy or json.loads(POLICY.read_text(encoding="utf-8"))
    _, info = _locations(distribution, prefix, policy)
    with _runtime_lock(info):
        return _sanitize_lxml(distribution, prefix, policy)


def prepare_runtime():
    return sanitize_lxml()


def assert_prepared():
    if not verify_runtime()["clean"]:
        raise RuntimeError("Unprepared dependency environment: start with the viewer launcher to remove unused ISO Schematron resources")


if __name__ == "__main__":
    print(json.dumps(prepare_runtime(), indent=2))
