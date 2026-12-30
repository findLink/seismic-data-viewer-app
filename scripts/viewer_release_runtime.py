"""Validate the trimmed, read-only installer runtime; never mutate it at launch."""
from importlib import metadata, util


def check_runtime(*, present_modules=None, resources_version=None):
    if present_modules is None:
        present_modules = {name for name in ('lxml', 'PyQt6', 'PySide6.QtCharts')
                           if util.find_spec(name) is not None}
    if resources_version is None:
        resources_version = metadata.version('napari-resources')
    if 'lxml' in present_modules:
        raise RuntimeError('Release runtime unexpectedly includes lxml; rebuild the installer')
    if present_modules:
        raise RuntimeError('Unreviewed Qt runtime components: '+', '.join(sorted(present_modules)))
    if resources_version != '1.0.1+seisgen.1':
        raise RuntimeError('Release runtime requires the reviewed runtime-only resources build')
    return {'clean': True, 'profile': 'installer', 'lxml': 'not distributed',
            'resources_version': resources_version}


def prepare_runtime():
    return check_runtime()


def assert_prepared():
    check_runtime()
