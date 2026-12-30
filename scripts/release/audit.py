"""Audit final native files against the viewer's narrow Qt deployment profile."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

QT_MODULES = {'Core', 'Gui', 'Widgets', 'OpenGL', 'OpenGLWidgets', 'Svg', 'DBus',
              'SvgWidgets', 'PrintSupport', 'Test'}
QT_PLUGINS = {'qcocoa', 'qwindows', 'qminimal', 'qoffscreen', 'qmacstyle',
              'qmodernwindowsstyle', 'qwindowsvistastyle', 'qsvg', 'qsvgicon',
              'qjpeg', 'qgif', 'qico', 'qicns'}


def exclusion_reason(relative):
    parts = relative.parts
    lower = [p.casefold() for p in parts]
    name = parts[-1]
    if any(p == 'lxml' or p.startswith('lxml-') for p in lower):
        return 'lxml/iconv not part of the installer dependency closure'
    if any(lower[i:i+2] == ['opengl', 'dlls'] for i in range(len(lower)-1)):
        return 'Unused GLUT/GLE Windows binaries; viewer uses the Qt OpenGL backend'
    if lower[-1] == 'ucrtbase.dll' or (lower[-1].startswith(('api-ms-win-', 'ext-ms-win-')) and lower[-1].endswith('.dll')):
        return 'Windows 10+ supplies its Universal CRT and resolves OS API-set contracts'
    if 'pyside6' not in lower and not re.match(r'^(?:lib)?Qt(?:6)?[A-Z]', name):
        return None
    for part in parts:
        match = re.fullmatch(r'(?:lib)?Qt(?:6)?([A-Z]\w*?)(?:\.framework|\.pyd|\.dll|\.dylib|(?:\.abi3)?\.so(?:\.\d+)*)?', part)
        if match and match[1] not in QT_MODULES:
            return 'Qt module outside the reviewed library allowlist: '+match[1]
    if 'qml' in lower:
        return 'Unused QML payload'
    if 'plugins' in lower and name.endswith(('.dylib', '.dll', '.so')):
        plugin = re.sub(r'^lib', '', name).split('.')[0]
        if plugin not in QT_PLUGINS:
            return 'Qt plugin outside the reviewed allowlist: '+plugin
    return None


def resolve_macho_link(link, binary, root, rpaths):
    binary, root = Path(binary), Path(root)
    if link.startswith(('/usr/lib/', '/System/Library/')):
        return True
    def expand(value):
        return value.replace('@loader_path', str(binary.parent)).replace('@executable_path', str(root/'Contents/MacOS'))
    if link.startswith('@rpath/'):
        return any(Path(expand(base), link[len('@rpath/'):]).exists() for base in rpaths)
    return Path(expand(link)).exists()


def _macho_links(path, root):
    # otool returns nonzero for text/data; inspect Mach-O magic first.
    with path.open('rb') as stream:
        magic = stream.read(4)
    if magic not in (b'\xcf\xfa\xed\xfe', b'\xfe\xed\xfa\xcf', b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca'):
        return None
    result = subprocess.run(['otool', '-L', str(path)], capture_output=True, text=True, check=True)
    commands = subprocess.run(['otool', '-l', str(path)], capture_output=True, text=True, check=True)
    rpaths = re.findall(r'cmd LC_RPATH\s+cmdsize \d+\s+path (.*?) \(offset', commands.stdout)
    own_names = re.findall(r'cmd LC_ID_DYLIB\s+cmdsize \d+\s+name (.*?) \(offset', commands.stdout)
    minimums = re.findall(r'\bminos ([0-9.]+)', commands.stdout)
    minimums += re.findall(r'cmd LC_VERSION_MIN_MACOSX\s+cmdsize \d+\s+version ([0-9.]+)', commands.stdout)
    links = sorted(set(line.strip().split(' (compatibility')[0] for line in result.stdout.splitlines()[1:]
                       if 'compatibility version' in line and line.strip().split(' (compatibility')[0] not in own_names))
    outside = [x for x in links if x.startswith('/') and not x.startswith(('/usr/lib/', '/System/Library/', str(root)))]
    missing = [x for x in links if not resolve_macho_link(x, path, root, rpaths)]
    return {'path': path.relative_to(root).as_posix(), 'dependencies': links, 'rpaths': rpaths,
            'missing': missing, 'external_non_system': outside,
            'minimum_macos': max(minimums, key=lambda v: tuple(map(int, v.split('.')))) if minimums else None}


def _pe_links(path, root, bundled):
    with path.open('rb') as stream:
        if stream.read(2) != b'MZ':
            return None
    import pefile
    pe = pefile.PE(str(path), fast_load=True)
    try:
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT'],
                                               pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT']])
        dependencies = sorted({row.dll.decode('ascii') for key in ('DIRECTORY_ENTRY_IMPORT', 'DIRECTORY_ENTRY_DELAY_IMPORT')
                               for row in getattr(pe, key, [])})
    finally:
        pe.close()
    system = Path(os.environ['SystemRoot'])/'System32'
    missing = [name for name in dependencies if name.casefold() not in bundled
               and not name.lower().startswith(('api-ms-win-', 'ext-ms-win-'))
               and not (system/name).is_file()]
    return {'path': path.relative_to(root).as_posix(), 'dependencies': dependencies,
            'missing': missing, 'external_non_system': []}


def audit_stage(stage, *, native_links=True):
    root = Path(stage).resolve()
    files, findings, paths = [], [], []
    for path in sorted(root.rglob('*')):
        relative = path.relative_to(root)
        reason = exclusion_reason(relative)
        if reason:
            findings.append({'path': relative.as_posix(), 'issue': reason})
        if path.is_symlink():
            if not path.exists():
                findings.append({'path': relative.as_posix(), 'issue': 'Broken application symlink'})
            if not path.resolve().is_relative_to(root):
                findings.append({'path': relative.as_posix(), 'issue': 'Symlink escapes application bundle'})
            continue
        if path.is_file():
            files.append({'path': relative.as_posix(), 'bytes': path.stat().st_size,
                          'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
            paths.append(path)
    links = []
    if native_links and sys.platform == 'darwin':
        with ThreadPoolExecutor(max_workers=8) as pool:
            links = [x for x in pool.map(lambda p: _macho_links(p, root), paths) if x]
    elif native_links and sys.platform == 'win32':
        bundled = {p.name.casefold() for p in paths if p.suffix.lower() in ('.dll', '.pyd', '.exe')}
        links = [row for p in paths if (row := _pe_links(p, root, bundled))]
    if native_links:
        for row in links:
            if row['external_non_system']:
                findings.append({'path': row['path'], 'issue': 'Unbundled absolute native dependency',
                                 'dependencies': row['external_non_system']})
            if row['missing']:
                findings.append({'path': row['path'], 'issue': 'Missing transitive native library',
                                 'dependencies': row['missing']})
    return {'schema_version': 1, 'root': str(root), 'structural_pass': not findings,
            'licensing_clearance': 'requires source and notice gate, plus platform acceptance',
            'files': files, 'native_links': links, 'findings': findings}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    report = audit_stage(args.stage)
    args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({'structural_pass': report['structural_pass'], 'files': len(report['files']),
                      'native': len(report['native_links']), 'findings': report['findings']}, indent=2))
    raise SystemExit(0 if report['structural_pass'] else 1)
