# Building the Windows offline installer

`windows.iss` wraps an already built, self-contained Windows x64 application in
an Inno Setup installer. It installs for the current user, adds Start Menu
shortcuts and an uninstall entry, and embeds the entire payload. Installation
does not download Python, wheels, Qt or source packages. The matching offline
third-party source archive is delivered alongside the installer. The baseline
is napari 0.9.2, PySide6 Essentials/Shiboken6 6.11.2 and CPython 3.12.15.

The Windows x64 CI build on 2026-10-16 passed native auditing, runtime-material
review, Inno compilation, silent per-user installation into a Unicode path,
installed frozen-runtime checking and silent uninstall. See
`dist/installers/RELEASE-REPORT.txt` for the exact build and artifact hashes.
Trusted publisher signing, target GUI/GPU acceptance and a Windows modified-library
replacement test remain pending. A successful structural check is not license
certification or evidence that every target GPU/system is supported.

## Build prerequisites

Use a native Windows x64 builder, a Windows x64 CPython 3.12.15 runtime, the
reviewed viewer dependency lock, the project's native PyInstaller build recipe,
and Inno Setup with its ISPP preprocessor. The script uses the `x64compatible`
architecture expression supported by Inno Setup 6.3 and later. Record the exact
Python, PyInstaller, hooks and Inno compiler versions used for each artifact.
The native builder must prepare all runtime dependencies before freezing the
application; the end-user installer must not run the earlier network bootstrap
launchers. PyInstaller produces platform-specific output and must run on the
target operating system. See its [official build-mode documentation](https://pyinstaller.org/en/stable/operating-mode.html).

The installer accepts x64 Windows 10 1809 (build 17763) or later and explicitly excludes
ARM64 Windows. The operating-system floor in the installer is an install gate;
it does not prove that every collected dependency supports every Windows 10
build. Establish and document the supported runtime versions through native
testing before claiming support.

## Payload contract

The native build must produce an **onedir** application with this layout:

```text
dist/native/Seismic Data Viewer/
  Seismic Data Viewer.exe
  _internal/
    PySide6/
      QtCore.pyd
      ...external Qt/PySide DLLs, plug-ins and package files...
    shiboken6/
      ...external binding runtime/package files...
    legal/
      APPLICATION-TERMS.txt
      THIRD-PARTY-LIBRARY-REPLACEMENT.txt
      THIRD_PARTY_NOTICES.txt
      source-manifest.json
      SOURCE-BUILD-INSTRUCTIONS.txt
      licenses/
      ...final-artifact inventory...
```

`BuildRoot` points to `dist/native/Seismic Data Viewer` itself. The installer copies
that tree verbatim. The actual PyInstaller Qt DLL/plugin locations may vary;
the final inventory and replacement instructions must record the collected
paths. Ensure the covered Python package portions of PySide6 and shiboken6 also
remain replaceable when modified. Keeping only DLLs external while hiding a
covered package's Python code exclusively inside the executable is insufficient
for that replacement route.

Copy the three text files from `release/legal/` into `_internal/legal/` during
native staging. Include full LGPLv3/GPLv3 texts and all applicable original
notices in `_internal/legal/licenses/`. Deliver the matching offline
`Seismic-Data-Viewer-<AppVersion>-third-party-sources.tar.gz` alongside the installer.
The installed `source-manifest.json` must map the shipped covered components to
exact source filenames, SHA-256 hashes, provenance, upstream versions and local
patches. `SOURCE-BUILD-INSTRUCTIONS.txt` must provide build/relinking and
installation information. Keep source archives as source data; do not execute
them during installation.

The existing root `THIRD_PARTY_NOTICES.txt`, `COMMERCIAL_LICENSE_REVIEW.txt` and
reference Qt README describe an earlier source-only bootstrap distribution.
They explicitly say runtime binaries are absent and cannot be presented
unchanged as the notice/release review of this binary installer. Preserve
underlying copyright/license evidence, and supply an accurate build-specific
notice and inventory. A list of upstream links or previously extracted license
texts does not replace exact corresponding-source delivery. Relevant Qt
conditions are described in the [official LGPL guidance](https://www.qt.io/development/open-source-lgpl-obligations)
and the bundled LGPLv3 text.

Before compiling, run the project's distribution scan against the staged app:

```powershell
python scripts/release/audit.py "dist/native/Seismic Data Viewer" "dist/installers/windows-x64-file-sbom.json"
if ($LASTEXITCODE -ne 0) { throw "Distribution structure check failed" }
```

The native build excludes unused Qt modules/QML/tools and all of lxml while retaining the complete dependencies
needed for the existing viewer features. Do not indiscriminately collect the
entire PySide6 Essentials wheel. Inspect the resulting native dependency
closure and retain each component's own notices. For any statically linked
LGPL dependency, provide the applicable source/relinking material or use a
compliant replaceable-library build; external Qt DLLs do not resolve obligations
for a different static dependency. The existing scanner checks known structural
exclusions only and does not establish those remaining requirements.

Keep user data, credentials, local environment files, caches, development
environments and private datasets outside `BuildRoot`. The installer embeds
every staged file. Use a fresh output directory outside `BuildRoot` so a prior
installer cannot be accidentally included in the next payload.

## Compile

The normal reproducible build, including source collection, runtime evidence,
native import audit, Inno compilation and silent install/uninstall acceptance, is:

```powershell
uv python install 3.12.15
uv venv --python 3.12.15 out/release-build/venv
$py = 'out/release-build/venv/Scripts/python.exe'
uv pip sync --python $py --require-hashes release/requirements.lock
& $py scripts/release/collect_sources.py
& $py scripts/release/build.py --defer-gui-test
```

`--defer-gui-test` explicitly records GPU/GUI acceptance as pending. Omit it
on a machine where the frozen viewer can render and its smoke test can run.
`windows-runtime-evidence.json` and `windows-runtime-notices.json` retain actual
runtime DLL source/hash/version/signature evidence and managed Python notices.
Evidence collection does not grant redistribution rights. The build then gates
installer creation on `windows-runtime-review.json`, checking the actual files
against the exact reviewed runtime catalog, version/signature evidence and
required application terms. The conditional downstream-license reasoning and
limits remain in that report; metadata checks are not legal certification.
Wheel notices are copied unchanged to short names under `legal/licenses/wheels`;
`INDEX.json` maps the original package/wheel paths, sizes and hashes.

Run this PowerShell example from the repository root after building and reviewing
the Windows payload. Set the compiler path to the installed Inno version:

```powershell
$iscc = 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'
$version = '1.0.0'
$payload = (Resolve-Path 'dist/native/Seismic Data Viewer').Path
$output = [IO.Path]::GetFullPath('dist/installers')
New-Item -ItemType Directory -Force $output | Out-Null

& $iscc "/DAppVersion=$version" "/DBuildRoot=$payload" "/DOutputDir=$output" 'release/windows.iss'
if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed" }
```

The three required compile-time parameters are:

| Parameter | Meaning |
| --- | --- |
| `AppVersion` | Release/test version; use a filename-safe numeric dotted version. |
| `BuildRoot` | Absolute path to the complete onedir directory containing `Seismic Data Viewer.exe`. |
| `OutputDir` | Absolute installer-output directory, outside `BuildRoot`. |

The output is `Seismic-Data-Viewer-<AppVersion>-windows-x64-setup.exe`. App name and
executable name are `Seismic Data Viewer`. The script fails compilation if the
executable, external `PySide6/QtCore.pyd`, any legal entry-point file, source
index/build instructions or licenses directory is missing; these are layout
checks, not verification of source contents or licensing approval.
The generated installer contains no `download`/`external` file flags, package
manager invocation or runtime installation command. See the official Inno
[files documentation](https://jrsoftware.org/ishelp/topic_filessection.htm) and
[compiler parameter reference](https://jrsoftware.org/ishelp/topic_isppcc.htm).

An optional `/DAppPublisher=...` sets publisher and company metadata to an actual
rights holder or authorized publisher supplied by release configuration. Omit
it while that legal identity is unresolved; the script has no fictional company
default. `APPLICATION-TERMS.txt` permits personal and commercial use of the
proprietary application, reserves proprietary-app redistribution/resale absent
rights-holder permission, and preserves explicit third-party exceptions. It
invents no publisher identity. Record the actual distributing rights holder
and any separate customer/distribution terms in the release configuration and
build report before commercial delivery.

## Signing

Unsigned test installers can be built with the command above. For a release
whose publisher has a signing identity, sign the app as part of native staging,
then configure an Inno Sign Tool and pass `/DSignToolName=<configured-name>`.
That enables signing both Setup and the generated uninstaller. The tool's
command is configured in the Inno IDE or its `/S` command-line option; it is
not a certificate/private key embedded in this repository. Preserve existing
upstream signatures where appropriate. Do not assume an `AppPublisher` string
creates an Authenticode signature. See Inno's official
[SignTool](https://jrsoftware.org/ishelp/topic_setup_signtool.htm) and
[SignedUninstaller](https://jrsoftware.org/ishelp/topic_setup_signeduninstaller.htm)
documentation.

Signing is a separate build step; timestamps or certificate services may use
the builder's network. The resulting offline installer must not need those
services to install or run. Application integrity enforcement must permit
replacement of compatible LGPL libraries without the original publisher's
private signing key. Retest replacement after enabling signing or other
hardening. Record the final artifact's SHA-256 after all signing steps.

## Native validation before distribution

Use a clean Windows x64 machine/VM without Python, uv or project dependencies,
disconnect its network, and retain the test results with the exact artifact:

1. Install as a standard user. Verify no elevation request, the default
   `%LOCALAPPDATA%\Programs\Seismic Data Viewer` location, Start Menu shortcuts and
   the per-user uninstall entry. Inno's
   [`PrivilegesRequired=lowest`](https://jrsoftware.org/ishelp/topic_setup_privilegesrequired.htm)
   selects non-administrative installation.
2. Start through the Start Menu and directly from the installed `.exe`. Check
   existing language controls, local file selection/open/reopen/cancel/error
   handling, label display, slice orientation/navigation and 3D rendering with
   representative local data. Confirm no network or Python/bootstrap prompt.
3. Open the installed application terms, third-party notices, full licenses,
   inventory, source index and rebuild/installation instructions. Open the
   matching source archive supplied alongside the installer and verify its
   recorded checksums. Compare
   installed payload hashes/paths against the reviewed staging manifest.
4. Follow `THIRD-PARTY-LIBRARY-REPLACEMENT.txt` on a copied installation using
   an interface-compatible modified LGPL library. Confirm startup and actual
   loading of the replacement, without silent restoration or signature/hash
   rejection. Testing only an untouched copied DLL does not demonstrate a
   modified library can run.
5. Check upgrade and uninstall with the app closed. Upgrades replace
   installer-owned files, including modified libraries, so preserve those
   changes separately. Uninstall should remove installed files/shortcuts and
   its registration while leaving datasets outside the app directory intact.
   No wildcard delete operation is configured for user data. Added files may
   leave a nonempty app directory behind; inspect it before manual deletion.

Unresolved exact-source/provenance/relinking gaps block distribution of affected
binaries. Local unshared builds can be used to complete packaging/native tests.
Do not label the Windows installer tested, signed or ready for distribution
until those specific results and the corresponding legal materials exist.
The script's native platform tests cannot be performed by merely reviewing it
on macOS. The Inno Setup engine is third-party software by Jordan Russell and
contributors; preserve its built-in attribution and
[license requirements](https://jrsoftware.org/files/is/license.txt).
