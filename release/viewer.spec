# PyInstaller spec: dynamically deployed libraries, no one-file extraction.
from pathlib import Path
import importlib.metadata as metadata
import sys
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules, copy_metadata

root = Path(SPECPATH).parent
sys.path.insert(0, str(root))
from scripts.release.audit import QT_MODULES, exclusion_reason
from scripts.viewer_brand import EXECUTABLE, MAC_APP_NAME, NAME_ZH, VERSION

def needed(name):
    return not any(part in ('tests', '_tests', 'benchmarks', 'conftest') for part in name.split('.'))

hidden = ['PySide6.Qt'+module for module in QT_MODULES]
hidden += collect_submodules('napari', filter=needed)
hidden += collect_submodules('vispy', filter=needed)
hidden += collect_submodules('napari_svg', filter=needed)
hidden += collect_submodules('napari_builtins', filter=needed)
hidden += ['napari_console', 'qtconsole.inprocess', 'ipykernel.inprocess.ipkernel']
data = []
for name in ('napari', 'vispy', 'napari_resources', 'napari_svg', 'napari_console',
             'napari_builtins', 'npe2', 'superqt'):
    data += collect_data_files(name, excludes=['**/tests/**', '**/benchmarks/**', '**/__pycache__/**'])
for dist in metadata.distributions():
    data += copy_metadata(dist.metadata['Name'])
debug_data, debug_binaries, debug_hidden = collect_all('debugpy', filter_submodules=needed)
data += debug_data
hidden += debug_hidden
data += [(str(root/'release/legal'), 'legal'),
         (str(root/'release/assets/app-icon.png'), 'assets'),
         (str(root/'third_party/upstream'), 'legal/licenses/upstream')]
if sys.platform != 'win32':
    data += [(str(root/'third_party/licenses'), 'legal/licenses/wheels')]

import PySide6
pyside_path = Path(PySide6.__file__).parent
exclude = ['lxml', 'PyQt6', 'PyQt5', 'PySide2', 'pytest', 'napari_resources.generate_logos',
           'tkinter', '_tkinter', 'turtle', 'idlelib']
exclude += ['PySide6.'+p.stem for p in pyside_path.glob('Qt*.pyi') if p.stem[2:] not in QT_MODULES]

a = Analysis([str(root/'scripts/release/entry.py')], pathex=[str(root)],
             binaries=debug_binaries, datas=data, hiddenimports=hidden, hookspath=[],
             excludes=exclude, noarchive=False, optimize=1,
             module_collection_mode={'PySide6': 'py', 'shiboken6': 'py'})
# PyInstaller's Qt hooks collect broad plugin groups. Use an explicit file
# profile after dependency analysis, then audit the final staged result too.
a.binaries = [entry for entry in a.binaries if not exclusion_reason(Path(entry[0]))]
a.datas = [entry for entry in a.datas if not exclusion_reason(Path(entry[0]))]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=EXECUTABLE,
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=False, disable_windowed_traceback=False,
          argv_emulation=False, target_arch=None, codesign_identity=None,
          entitlements_file=str(root/'release/entitlements.plist') if sys.platform == 'darwin' else None,
          icon=str(root/'release/assets'/('app-icon.icns' if sys.platform == 'darwin' else 'app-icon.ico')))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=EXECUTABLE)
if sys.platform == 'darwin':
    app = BUNDLE(coll, name=MAC_APP_NAME, bundle_identifier='local.seismicdataviewer',
                 icon=str(root/'release/assets/app-icon.icns'),
                 info_plist={'CFBundleShortVersionString': VERSION,
                             'CFBundleName': NAME_ZH, 'CFBundleDisplayName': NAME_ZH,
                             'LSMinimumSystemVersion': '15.0',
                             'NSHighResolutionCapable': True,
                             'NSHumanReadableCopyright': 'Third-party notices are in the application license panel.'})
