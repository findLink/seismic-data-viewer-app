"""Assess collected source against the actual, dynamically deployed target payload."""
import importlib.metadata as metadata
from pathlib import Path


def runtime_versions():
    from PySide6.QtCore import qVersion
    import zmq
    versions = {name: metadata.version(name) for name in ('certifi', 'tqdm', 'debugpy', 'pyzmq')}
    versions.update({'qtbase': qVersion(), 'qtsvg': qVersion(),
                     'pyside-setup': metadata.version('pyside6-essentials'), 'libzmq': zmq.zmq_version()})
    if metadata.version('shiboken6') != versions['pyside-setup']:
        raise ValueError('PySide/Shiboken version mismatch')
    return versions


def assess_sources(app, native_report, manifest, versions):
    if not native_report['structural_pass']:
        raise ValueError('Final native payload failed the source-module profile')
    sources = {row['name']: row['version'] for row in manifest['artifacts']}
    for name, version in versions.items():
        if sources.get(name) != version:
            raise ValueError(f'Corresponding source version missing/mismatch: {name} {version}')
    app = Path(app)
    for package in ('PySide6', 'shiboken6'):
        if not any(app.rglob(package+'/__init__.py')):
            raise ValueError('LGPL Python portions must remain externally replaceable: '+package)
    if not any(app.rglob('SOURCE-BUILD-INSTRUCTIONS.txt')):
        raise ValueError('Missing source/rebuild/replacement instructions')
    return {'passed': True, 'versions': versions,
            'source_module_profile': 'QtBase + QtSvg; all other Qt libraries/plugins excluded by final audit',
            'qt_modifications': 'No source edits; PyInstaller install-name/rpath relocation, architecture selection and signing',
            'replacement': 'External dynamic libraries and Python portions; instructions include interface-compatible replacement',
            'limitations': 'Source-material engineering review; target installation/GPU acceptance and trusted signing tracked separately'}
