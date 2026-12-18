@echo off
rem Packages the app into dist\TranscriptOverlay\ ("Transcript Overlay.exe" and
rem transcript-overlay-cli.exe). Run setup.bat first. install.bat runs both and installs it.
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Run setup.bat first.
    exit /b 1
)

echo Installing the build tools...
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements-build.txt || exit /b 1

echo Building the app. This takes a few minutes...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath build packaging\transcript_overlay.spec || exit /b 1

echo.
echo Built dist\TranscriptOverlay\Transcript Overlay.exe
endlocal
