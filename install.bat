@echo off
rem One-step install on this PC: sets up Python packages, installs the app with Start menu /
rem desktop shortcuts and an uninstall entry in Settings > Apps, then downloads the model.
rem Run it again after pulling a newer version to update.
rem
rem Normally it builds a standalone "Transcript Overlay.exe". When Windows Smart App Control
rem is on (it blocks self-built programs), the shortcuts instead start the app with this
rem folder's own Python, which Windows trusts; then keep this folder.
setlocal
cd /d "%~dp0"

call setup.bat --no-check || goto :failed

powershell -NoProfile -Command "$s = (Get-MpComputerStatus -ErrorAction SilentlyContinue).SmartAppControlState; if ($s -eq 'On' -or $s -eq 'Eval') { exit 1 }"
if errorlevel 1 (
    echo.
    echo Smart App Control is on, so the app will run with this folder's Python instead of a
    echo separate .exe. Keep this folder where it is.
    goto :python_mode
)

call build.bat || goto :failed
powershell -NoProfile -ExecutionPolicy Bypass -File "packaging\install.ps1" -Mode exe || goto :failed
"%LOCALAPPDATA%\Programs\Transcript Overlay\transcript-overlay-cli.exe" --version >nul 2>nul
if errorlevel 1 (
    echo.
    echo Windows blocked the built program, so the app will run with this folder's Python
    echo instead. Keep this folder where it is.
    goto :python_mode
)
echo.
echo Downloading the model (first install only, about 1.5 GB) and checking the GPU...
"%LOCALAPPDATA%\Programs\Transcript Overlay\transcript-overlay-cli.exe" --check-gpu
goto :checked

:python_mode
powershell -NoProfile -ExecutionPolicy Bypass -File "packaging\install.ps1" -Mode python || goto :failed
echo.
echo Downloading the model (first install only, about 1.5 GB) and checking the GPU...
".venv\Scripts\python.exe" packaging\launcher.py --check-gpu

:checked
if errorlevel 1 (
    echo.
    echo The app is installed, but the model download or GPU check above did not succeed.
    pause
    exit /b 1
)

echo.
echo Done. Open "Transcript Overlay" from the Start menu or the desktop icon.
pause
exit /b 0

:failed
echo.
echo Install failed - see the messages above.
pause
exit /b 1
