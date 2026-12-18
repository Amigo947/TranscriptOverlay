@echo off
rem One-step install on this PC: sets up Python packages, builds the app and installs it
rem with Start menu / desktop shortcuts and an uninstall entry in Settings > Apps.
rem Run it again after pulling a newer version to update.
setlocal
cd /d "%~dp0"

call setup.bat --no-check || goto :failed
call build.bat || goto :failed
powershell -NoProfile -ExecutionPolicy Bypass -File "packaging\install.ps1" || goto :failed

echo.
echo Downloading the model (first install only, about 1.5 GB) and checking the GPU...
"%LOCALAPPDATA%\Programs\Transcript Overlay\transcript-overlay-cli.exe" --check-gpu

echo.
echo Done. Open "Transcript Overlay" from the Start menu or the desktop icon.
pause
exit /b 0

:failed
echo.
echo Install failed - see the messages above.
pause
exit /b 1
