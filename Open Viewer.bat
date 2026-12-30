@echo off
setlocal
title Seismic Data Viewer
cd /d "%~dp0"
echo Seismic Data Viewer - preparing the viewer. First launch needs internet.
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\launch_viewer_windows.ps1" %*
if errorlevel 1 (
    echo.
    echo Startup failed. Please check the error above.
    pause
)
endlocal
