#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12,<3.15"
# dependencies = ["numpy", "napari==0.9.2", "PySide6-Essentials==6.12.0"]
# ///
"""Open the seismic viewer, optionally with a generated data directory.

uv run scripts/view_napari.py [RUN_DIRECTORY] [--language zh|en] [--check]
"""
import argparse
import os
from pathlib import Path

# Select the audited binding before importing napari or qtpy.
os.environ["QT_API"] = "pyside6"

import numpy as np


def runtime_tools():
    import sys
    from importlib.metadata import version
    installer = getattr(sys, 'frozen', False) or version('napari-resources') == '1.0.1+seisgen.1'
    if installer:
        if __package__:
            from . import viewer_release_runtime
        else:
            import viewer_release_runtime
        return viewer_release_runtime
    if __package__:
        from . import viewer_runtime
    else:
        import viewer_runtime
    return viewer_runtime


def load_volume(path, key):
    path = Path(path)
    if path.suffix.lower() == ".npy":
        return np.load(path, mmap_mode="r", allow_pickle=False)
    if path.suffix.lower() != ".npz":
        raise ValueError("Choose a .npy or .npz file.")
    with np.load(path, allow_pickle=False) as archive:
        if key is None:
            if len(archive.files) != 1:
                raise ValueError("Select an array key from the NPZ file.")
            key = archive.files[0]
        return archive[key]


def load_data_file(path, key=None):
    seismic = load_volume(path, key)
    if seismic.ndim != 3 or not all(seismic.shape):
        raise ValueError(f"Expected a nonempty 3D seismic volume, got {seismic.shape}")
    if not np.issubdtype(seismic.dtype, np.number) or np.iscomplexobj(seismic):
        raise ValueError("Seismic data must contain real numbers.")
    return seismic


def validate_labels(labels, shape):
    normalized = {}
    for key, array in labels.items():
        if key not in ('fault_id', 'layer_id'):
            raise ValueError("Label kind must be fault_id or layer_id.")
        if array.ndim != 3 or array.shape != tuple(shape):
            raise ValueError(f"{key}: shape {array.shape} != seismic {tuple(shape)}")
        if array.dtype == np.bool_:
            # Boolean fault masks are common in public datasets. Napari Labels
            # needs integer IDs, and painting needs writable storage.
            array = array.astype(np.uint8)
        elif not np.issubdtype(array.dtype, np.integer):
            raise ValueError(f"{key} must contain integer IDs or a boolean mask")
        if (np.issubdtype(array.dtype, np.signedinteger) and array.size
                and array.min() < 0):
            raise ValueError(f"{key} must contain nonnegative IDs")
        if not array.flags.writeable:
            array = array.copy()
        normalized[key] = array
    return normalized


def load_label_file(path, shape, *, key=None, kind='fault_id'):
    path = Path(path)
    if key is None and path.suffix.lower() == '.npz':
        with np.load(path, allow_pickle=False) as archive:
            labels = {name: archive[name] for name in ('fault_id', 'layer_id')
                      if name in archive.files}
        if labels:
            return validate_labels(labels, shape)
    array = load_volume(path, key)
    return validate_labels({kind: array}, shape)


def load_run(directory):
    directory = Path(directory)
    seismic_path = directory / "seis.npz"
    if not seismic_path.exists():
        seismic_path = directory / "seis.npy"
    if not seismic_path.is_file():
        raise ValueError("Folder must contain seis.npz (key: seismic) or seis.npy.")
    seismic = load_data_file(seismic_path, "seismic")
    labels = {}
    label_path = directory / "labels.npz"
    if label_path.exists():
        with np.load(label_path, allow_pickle=False) as archive:
            labels = {key: archive[key] for key in ('fault_id', 'layer_id') if key in archive.files}
        labels = validate_labels(labels, seismic.shape)
    return seismic, labels


def build_viewer(directory=None, seismic=None, labels=None, *, show=True,
                 settings=None, language=None):
    runtime_tools().assert_prepared()
    import qtpy
    if qtpy.API_NAME != "PySide6":
        raise RuntimeError("This viewer requires PySide6; start it in its isolated launcher environment.")
    import napari
    if __package__:
        from .viewer_ui import ViewerController
    else:
        from viewer_ui import ViewerController

    if __package__:
        from .viewer_brand import NAME_EN
    else:
        from viewer_brand import NAME_EN
    viewer = napari.Viewer(title=NAME_EN, show=show)
    controller = ViewerController(viewer, settings=settings, language=language)
    viewer._seisgen_controller = controller
    if seismic is not None:
        controller.replace_data(Path(directory), seismic, labels or {})
    return viewer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", help="生成数据所在目录 / data folder")
    parser.add_argument("--check", action="store_true", help="只检查数据 / validate without GUI")
    parser.add_argument("--language", choices=("zh", "en"))
    parser.add_argument("--check-runtime", action="store_true", help="准备并检查独立运行环境 / prepare and verify runtime")
    args = parser.parse_args()
    prepared = runtime_tools().prepare_runtime()
    if args.check_runtime:
        import json
        print(json.dumps(prepared, indent=2))
        return
    if args.check:
        if args.directory is None:
            parser.error("--check requires a data directory")
        seismic, labels = load_run(args.directory)
        print(f"Seismic: {seismic.shape}, {seismic.dtype}")
        for key, array in labels.items():
            print(f"{key}: {array.shape}, {array.dtype}")
        return
    import napari
    from qtpy.QtCore import QTimer

    viewer = build_viewer(language=args.language)
    controller = viewer._seisgen_controller
    if args.directory:
        QTimer.singleShot(0, lambda: controller.open_directory(args.directory))
    napari.run()


if __name__ == "__main__":
    main()
