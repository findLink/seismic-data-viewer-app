Windows runtime notices and redistribution evidence
Review date: 2026-10-16

Scope
=====
This directory supplements the generic CPython/python-build-standalone notices
for the planned Windows x64 CPython 3.12.15, python-build-standalone 20261003
runtime. It contains exact upstream notice text and Microsoft licensing
references. It does not assert that a Windows frozen payload has been built,
invent DLL versions/hashes, or establish a publisher's Visual Studio license.
PROVENANCE.json records the retrieved files and their SHA-256 digests.

Actual notice gap addressed
==========================
CPython's PC/crtlicense.txt contains Windows-specific additional conditions
for Microsoft Distributable Code. It is not part of the generic upstream
LICENSE.cpython.txt retained in the common runtime-notice collection.
CPython-3.12.15-Windows-Additional-Conditions.txt is an exact copy of that
file from the retained Python-3.12.15 source archive, not a paraphrased EULA.

In that source, PCbuild/regen.targets includes PC/crtlicense.txt when assembling
the Windows LICENSE.txt. PC/layout/main.py copies that assembled LICENSE.txt
and vcruntime*.dll into the Windows installation. PCbuild/pyproject.props finds
the runtime DLLs under the Visual C++ redistributable CRT directory.
python-build-standalone's cpython-windows/build.py uses PC/layout and records
the runtime requirement as vcruntime:140. These are recipe/source facts; the
actual downloaded Windows runtime's LICENSE.txt and DLLs still need inspection.

Plausible existing downstream redistribution chain
================================================
1. A properly licensed upstream builder obtains Microsoft redistributable
   runtime code under the applicable Visual Studio terms and REDIST list.
   Visual Studio's third-party-distribution permission allows the developer
   to permit distributors to carry that code as part of its applications.

2. CPython's Windows-specific notice expressly addresses redistribution of
   the Windows interpreter, subject to Microsoft-specific restrictions and
   protective terms for distributors and external end users. For an unchanged
   runtime delivered with that notice by an authorized upstream distributor,
   this is a potential downstream redistribution route. It must be tied to
   the actual PBS artifact and its accompanying terms; a recipe/reference
   alone is not proof for every DLL collected from any location on a runner.

3. The application distributor retains the original Microsoft notices and
   unmodified redistributable binaries, supplies applicable protective terms
   to recipients, and distributes them as components of the application on
   Microsoft platforms. The app supplies significant independent functionality.

This route does not imply that every downstream recipient must purchase Visual
Studio. It also does not assume that running PyInstaller on a machine with
Visual Studio installed independently grants that machine's user every
redistribution right. Confirm the upstream/downstream grant and the actual
files selected by PyInstaller before treating the chain as established.

The Microsoft references
========================
Microsoft-Visual-Studio-2022-Community-EULA.docx is the official complete
Community agreement used to verify its distributable-code and third-party
distribution clauses. Its text extraction is supplied for reading; the DOCX
retains automatic section/list numbering. The REDIST reference HTML is the
official Microsoft list referenced by Visual Studio 2022 licenses. The list
permits covered files in the VC/redist tree subject to the applicable license,
and excludes debug_nonredist. These references illustrate the chain; inclusion
does not assert that this publisher holds or needs Community specifically.

Microsoft-Visual-Cpp-2015-2022-Runtime-EULA.docx is the separate official runtime
end-user agreement. Its installation/use grant is not an unrestricted
redistribution grant: it restricts supplying/transferring the runtime to others.
Do not cite this runtime EULA alone as permission to bundle DLLs. A separate
valid distributable-code/downstream grant must cover redistribution.

The Microsoft references do not relicense CPython, Qt, PySide6 or application
code. Their restrictions must be scoped to Microsoft Distributable Code. In
particular, do not introduce an application-wide restriction on modification,
source access or reverse engineering that removes LGPL library rights.

End-user/distributor protective conditions
==========================================
Read the exact CPython Windows additional-conditions file in this directory.
Its Microsoft-specific conditions preserve copyright/trademark/patent notices,
avoid Microsoft endorsement in product naming/marks, limit the Microsoft code
to Microsoft operating systems/runtime technologies/application platforms,
and prohibit malicious, deceptive or unlawful uses. It also calls for
distributors and external end users to agree to protective terms.

Before external distribution, ensure the accepted application/third-party
terms actually carry the applicable Microsoft-specific conditions. Merely
copying a file into a legal directory does not by itself demonstrate an
agreement mechanism. Any broader Microsoft terms applicable to the actual
binary must also be retained. These conditions apply to Microsoft code only;
they must not narrow independent open-source license rights in other code.

No Microsoft source-code delivery requirement
============================================
This audit has found a binary redistribution permission/conditions question,
not a requirement to provide Microsoft's proprietary runtime source. Do not
add Microsoft source as a fabricated corresponding-source obligation or mark
source unavailable merely because Microsoft does not publish that source.
Open-source components of the Python build retain their separate obligations.

Other Windows runtime notices
=============================
LICENSE.tcl.txt, LICENSE.tix.txt and LICENSE.zlib.txt are exact reference copies
from the pinned PBS recipe archive. The Windows recipe includes Tcl/Tk and
uses platform-specific native dependencies, so the macOS runtime inventory
cannot establish Windows coverage. Inspect the actual Windows LICENSE.txt,
Tcl/Tk/Tix license files and native imports. Retain exact additional notices
for any shipped copy; these three reference files are not a claim that the
viewer necessarily ships Tcl/Tk/Tix, or that the whole closure is audited.

Optional alternatives checked
=============================
Visual Studio Community can be a no-paid-license route for an eligible
individual developing their own applications under its actual terms. Do not
assume eligibility for an unidentified individual/organization, or install a
Community license merely to label unrelated existing DLLs authorized.

The Microsoft.VCRTForwarders.140 1.1.0 NuGet package is not a self-contained CRT
replacement. Its official package metadata says the real runtime components
must already be installed; its DLLs forward *_app imports to desktop CRT DLLs.
It cannot satisfy the clean offline-machine requirement on its own.

The Microsoft.WindowsAppSDK 2.4.0 package licenses files placed with an app by
its own NuGet deployment. That permission does not automatically cover DLLs
copied from a different PBS/Visual Studio installation. Its own HybridCRT
documentation says unpackaged C/C++ apps may still require a VC Redistributable
for their CRT usage. No replacement of the PBS CRT through this route is
claimed here. The UWPDesktop framework package is not treated as a proven
app-local DLL redistribution route without its exact package terms and files.

Windows runner follow-up
=======================
Before approving external distribution:

- Record the exact Windows PBS artifact name, origin URL and SHA-256.
- Preserve its complete assembled LICENSE.txt and relevant native notices.
- Inventory every installed vcruntime*, msvcp*, concrt*, vcomp* and related
  Microsoft DLL: installed/source path, file/product version, architecture,
  SHA-256 and Authenticode result. Compare copied files to their source bytes.
- Resolve each file's redistribution route. Do not mix an authorized PBS copy
  with an undocumented copy incidentally found in a runner/system directory.
- Verify release binaries only; debug_nonredist/debug CRTs are excluded.
- Inspect the complete PE import/delay-load closure and capture additional
  component licenses where needed. Windows system DLLs already supplied by
  the target OS need not be copied merely because an import names them.
- Confirm the accepted Microsoft-specific protective conditions and preserve
  the separate LGPL permissions. Then test on a clean disconnected machine.

The current pending condition is verification of the actual Windows artifact
and its redistribution chain. Excluding a required CRT and assuming it is
preinstalled would not satisfy the requested offline self-contained installer.
No automatic right from the GitHub-hosted runner image has been asserted.

Primary references
==================
https://raw.githubusercontent.com/python/cpython/v3.12.15/PC/crtlicense.txt
https://raw.githubusercontent.com/python/cpython/v3.12.15/PCbuild/regen.targets
https://raw.githubusercontent.com/python/cpython/v3.12.15/PC/layout/main.py
https://github.com/astral-sh/python-build-standalone/tree/20261003
https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files?view=msvc-170
https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution
https://visualstudio.microsoft.com/license-terms/vs2022-ga-community/
https://visualstudio.microsoft.com/license-terms/vs2022-cruntime/
https://www.nuget.org/packages/Microsoft.VCRTForwarders.140/1.1.0
https://www.nuget.org/packages/Microsoft.WindowsAppSDK/2.4.0
https://github.com/microsoft/WindowsAppSDK/blob/main/docs/Coding-Guidelines/HybridCRT.md
