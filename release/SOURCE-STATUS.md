# Third-party source collection status

Collected 2026-10-16. This is source-delivery evidence, not universal commercial-distribution clearance.

`source-manifest.json` records SHA-256, byte count, origin and scope for every accepted file. Paths are relative to `out/release-sources`. The current collection contains 119 verified files, totaling 313,207,891 bytes: 106 Python source distributions, nine native/upstream source archives, and four build-evidence files. No application source tree or lxml archive is included. Source archives are inspected without extraction or execution; wheels are never substituted for source.

The native release pins Qt/PySide/Shiboken 6.11.2 with a macOS 15.0 minimum established from actual binding Mach-O load commands. The unchanged legacy source launcher and its 6.12.0 dependency inventory remain separate. The obsolete legacy-6.12 source cache was removed during the 2026-10-16 folder cleanup; the legacy lock and notice evidence remain in the source project. The retained native source collection and per-platform release archives cover the native release, not the legacy 6.12 bootstrap environment.

The Python collection covers the legacy locked dependency inventory excluding lxml, with an explicit native Qt override, with shared source distributions deduplicated across Mac and Windows wheels. PySide6/Shiboken and Windows pywin32, which publish no PyPI source distributions for these versions, use their exact upstream release source archives instead. It also includes PyInstaller 6.22.3, pyinstaller-hooks-contrib 2026.8 and setuptools 84.0.0 source distributions. These additional build-tool versions came from `out/release-build/venv` metadata.

The covered-source material includes:

- certifi 2026.7.22 (including `cacert.pem`), tqdm 4.70.1, and debugpy 1.8.22 with its vendored PyDev.Debugger Python/Cython source and upstream notices.
- pyzmq 27.2.0 source and its native-library build recipes; actual libzmq 4.3.5 release source. The installed audit runtime reports libzmq 4.3.5.
- Official QtBase and QtSvg 6.11.2 archives, verified against Qt's published SHA-256 files, plus PySide setup 6.11.2, which contains both PySide and Shiboken sources and build scripts.
- QtBase's MPL-2.0 Public Suffix List preferred source at commit `e452c7058d6946bd76952b128c12f5ce87a5acb8`, identified in QtBase's own `src/3rdparty/libpsl/qt_attribution.json`. The QtBase archive also contains its generated data, generator and patch material.
- napari-resources 1.0.1 upstream source plus the exact local `runtime_resources.py` transformation for 1.0.1+seisgen.1. This records removal of development-time logo generation and its lxml dependency.
- CPython 3.12.15 source and python-build-standalone 20261003 build/patch source. Local runtime `BUILD`, Python license and macOS sysconfig build configuration are retained as evidence. The runtime's `BUILD` file identifies 20261003.

The raw collection manifest retains two review tasks for a separate assessment of each final target:

1. Assess the source/build/replacement route for that target. Exact official 6.11.2 source and upstream scripts are collected; `legal/SOURCE-BUILD-INSTRUCTIONS.txt` records reconstruction, relocation and signing, and `legal/Qt-runtime-evidence.json` records the actual runtime and binding minimums. A complete vendor CMake cache or byte-identical rebuild is not an extra requirement. Practical replacement evidence must match the final 6.11.2 build; former 6.12 tests are not reused.
2. Compare each final Mac/Windows native payload against this collection. QtBase/QtSvg cover only the intended retained Qt modules. Additional retained Qt modules or bundled MPL/EPL components require corresponding sources. Final payloads and target-native dependencies must be audited independently.

The optional ISC libsodium 1.0.22-stable archive is pinned to the downloaded bytes, but its upstream stable URL is rolling; the exact wheel-build commit is unproven. This permissive-source uncertainty is informational, not a mandatory source-delivery blocker. Retain the ISC notice corresponding to each actual binary. Other permissive sources are supplied conservatively; collecting them does not create a blanket source-disclosure obligation.

Recollect and verify offline from the repository root:

```sh
python3 scripts/release/collect_sources.py
python3 scripts/release/collect_sources.py --verify
python3 scripts/release/collect_sources.py --verify --require-resolved
```

The last command intentionally fails while the raw collection review tasks remain unresolved. The build pipeline assesses the actual target separately; collection alone does not grant universal clearance. Archive integrity success does not clear those checks. The compact delivered source pack contains applicable copyleft sources and selected build evidence; its filtered manifest identifies those exact files. All 119 files remain locally verified, while optional permissive sdists need not all be shipped. Keep the applicable source delivery available alongside the app under the relevant licenses.

Primary upstream provenance: [Qt source releases](https://download.qt.io/official_releases/qt/6.11/6.11.2/submodules/), [PySide/Shiboken source](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.2-src/), [pyzmq native build configuration](https://github.com/zeromq/pyzmq/blob/v27.2.0/CMakeLists.txt), [ZeroMQ 4.3.5 release](https://github.com/zeromq/libzmq/releases/tag/v4.3.5), [Python 3.12.15 release](https://www.python.org/downloads/release/python-31215/), [python-build-standalone 20261003](https://github.com/astral-sh/python-build-standalone/releases/tag/20261003). Each artifact's exact download URL is in the manifest.

Fresh 6.11.2 notice evidence is under `legal/licenses/qt-6.11.2`: exact Mac universal2 and Windows x64 PySide/Shiboken wheel metadata/available license files, plus 189 license/attribution/referenced files from the verified official QtBase, QtSvg and PySide source archives. Both notice manifests hash the actual saved files and distinguish upstream whole-wheel hashes from hashes recomputed during range-based evidence collection. QtBase 6.11.2 independently identifies the same Public Suffix List commit and its own optional FreeType 2.14.3 source/license/credits.
