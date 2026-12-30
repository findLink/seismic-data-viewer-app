#preproc ispp
; Compile on Windows after producing and reviewing the complete onedir payload.
; Required /D values: AppVersion, BuildRoot, OutputDir (see BUILD-WINDOWS.md).
; BuildRoot is the directory CONTAINING Seismic Data Viewer.exe, not its parent.
; Optional /D values: AppPublisher, SignToolName. Never invent a legal entity.

#ifndef AppVersion
  #error AppVersion is required, for example /DAppVersion=1.0.0
#endif
#ifndef BuildRoot
  #error BuildRoot is required and must point to the complete onedir app
#endif
#ifndef OutputDir
  #error OutputDir is required and must be outside BuildRoot
#endif

#define ProductName "Seismic Data Viewer"
#define ProductExe "Seismic Data Viewer.exe"
#define PayloadRoot AddBackslash(BuildRoot)
#define LegalRoot PayloadRoot + "_internal\legal\"

#if !FileExists(PayloadRoot + ProductExe)
  #error BuildRoot does not contain Seismic Data Viewer.exe
#endif
#if !FileExists(PayloadRoot + "_internal\PySide6\QtCore.pyd")
  #error Expected external PySide6 QtCore.pyd is missing; use the approved onedir layout
#endif
#if !FileExists(LegalRoot + "APPLICATION-TERMS.txt")
  #error The onedir payload must include _internal/legal/APPLICATION-TERMS.txt
#endif
#if !FileExists(LegalRoot + "THIRD-PARTY-LIBRARY-REPLACEMENT.txt")
  #error The onedir payload must include _internal/legal/THIRD-PARTY-LIBRARY-REPLACEMENT.txt
#endif
#if !FileExists(LegalRoot + "THIRD_PARTY_NOTICES.txt")
  #error The onedir payload must include the native-binary THIRD_PARTY_NOTICES.txt
#endif
#if !FileExists(LegalRoot + "source-manifest.json")
  #error The onedir payload must include legal/source-manifest.json
#endif
#if !FileExists(LegalRoot + "SOURCE-BUILD-INSTRUCTIONS.txt")
  #error The onedir payload must include legal/SOURCE-BUILD-INSTRUCTIONS.txt
#endif
#if !DirExists(LegalRoot + "licenses")
  #error The onedir payload must include legal/licenses
#endif
; These checks establish layout only. They are not a licensing-release gate.
; Native closure, source delivery and replacement tests remain required.

[Setup]
AppId=SeisgenViewer.Windows.x64
AppName={#ProductName}
AppVersion={#AppVersion}
AppVerName={#ProductName} {#AppVersion}
#ifdef AppPublisher
AppPublisher={#AppPublisher}
VersionInfoCompany={#AppPublisher}
#endif
DefaultDirName={localappdata}\Programs\Seismic Data Viewer
DefaultGroupName={#ProductName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible and not arm64
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#OutputDir}
OutputBaseFilename=Seismic-Data-Viewer-{#AppVersion}-windows-x64-setup
SetupIconFile=assets\app-icon.ico
Compression=lzma2
SolidCompression=yes
DiskSpanning=no
WizardStyle=modern
LicenseFile={#LegalRoot}APPLICATION-TERMS.txt
InfoBeforeFile={#LegalRoot}THIRD-PARTY-LIBRARY-REPLACEMENT.txt
Uninstallable=yes
UninstallDisplayIcon={app}\{#ProductExe}
CloseApplications=yes
RestartApplications=no
SetupLogging=yes
#ifdef SignToolName
SignTool={#SignToolName}
SignedUninstaller=yes
#else
SignedUninstaller=no
#endif

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Files]
; Embedded installer payload: no download/external extraction or bootstrap step.
; Keep the complete directory tree, including replaceable libraries/notices.
; The matching source archive is delivered alongside the installer.
Source: "{#PayloadRoot}*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\{#ProductName}\{#ProductName}"; Filename: "{app}\{#ProductExe}"; WorkingDir: "{app}"
Name: "{userprograms}\{#ProductName}\Application terms"; Filename: "{app}\_internal\legal\APPLICATION-TERMS.txt"
Name: "{userprograms}\{#ProductName}\Third-party library rights"; Filename: "{app}\_internal\legal\THIRD-PARTY-LIBRARY-REPLACEMENT.txt"
Name: "{userprograms}\{#ProductName}\Third-party notices"; Filename: "{app}\_internal\legal\THIRD_PARTY_NOTICES.txt"
Name: "{userprograms}\{#ProductName}\Third-party licenses and sources"; Filename: "{app}\_internal\legal"
Name: "{userprograms}\{#ProductName}\Uninstall {#ProductName}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\{#ProductExe}"; WorkingDir: "{app}"; Description: "Launch {#ProductName}"; Flags: nowait postinstall skipifsilent unchecked

; Inno's normal uninstall removes its installed files and shortcuts. Deliberately
; no wildcard UninstallDelete/InstallDelete entry: do not remove user datasets,
; backups or unrelated files. Installer-owned files may be overwritten on update.
