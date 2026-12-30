# Invoked by Open Viewer.bat; does not change persistent PowerShell policy.
param([Parameter(ValueFromRemainingArguments = $true)][string[]]$ViewerArguments)
$ErrorActionPreference = 'Stop'
$env:QT_API = 'pyside6'
try {
    $SeisgenRoot = Split-Path -Parent $PSScriptRoot
    Set-Location -LiteralPath $SeisgenRoot
    $SeisgenUv = Get-Command uv -ErrorAction SilentlyContinue
    $SeisgenLocalUv = Join-Path $env:USERPROFILE '.local\bin\uv.exe'
    if ($SeisgenUv) {
        $SeisgenUvPath = $SeisgenUv.Source
    } elseif (Test-Path -LiteralPath $SeisgenLocalUv) {
        $SeisgenUvPath = $SeisgenLocalUv
    } else {
        Write-Host 'Installing uv from astral.sh; Python and viewer dependencies follow automatically.'
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $SeisgenInstaller = Join-Path ([IO.Path]::GetTempPath()) ('seisgen-uv-' + [guid]::NewGuid() + '.ps1')
        Invoke-WebRequest -Uri 'https://astral.sh/uv/install.ps1' -UseBasicParsing -OutFile $SeisgenInstaller
        $env:UV_NO_MODIFY_PATH = '1'
        $env:UV_INSTALL_DIR = Split-Path -Parent $SeisgenLocalUv
        try {
            & $SeisgenInstaller
        } finally {
            Remove-Item -LiteralPath $SeisgenInstaller -ErrorAction SilentlyContinue
        }
        $SeisgenUvPath = $SeisgenLocalUv
    }
    & $SeisgenUvPath run --exact --locked --python 3.12.15 (Join-Path $SeisgenRoot 'scripts\view_napari.py') @ViewerArguments
    exit $LASTEXITCODE
} catch {
    Write-Host $_ -ForegroundColor Red
    exit 1
}
