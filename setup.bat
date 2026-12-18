@echo off
setlocal
cd /d "%~dp0"

rem The pinned packages in requirements.txt were tested with Python 3.12.
set "PY="
py -3.12 -c "import sys" >nul 2>nul && set "PY=py -3.12"
if not defined PY (
    python -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)" >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo Python 3.12 is required. Install it from https://www.python.org/downloads/
    echo and tick "Add python.exe to PATH" in the installer. Other Python versions can be
    echo installed alongside it.
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating the virtual environment...
    %PY% -m venv .venv || exit /b 1
)

echo Installing packages...
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt || exit /b 1

where nvidia-smi >nul 2>nul
if errorlevel 1 (
    echo No NVIDIA GPU found - skipping the CUDA libraries. Transcription will run on the CPU.
) else (
    echo NVIDIA GPU found - installing the CUDA libraries, about 1.5 GB...
    ".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements-gpu.txt || exit /b 1
)

rem install.bat calls this with --no-check: the installed app downloads the model itself.
if /i "%~1"=="--no-check" exit /b 0

echo.
echo Downloading the model and checking the GPU. The first run downloads about 1.5 GB...
".venv\Scripts\python.exe" -m transcript_overlay --check-gpu

echo.
echo Setup finished. Start the app with run.bat
endlocal
