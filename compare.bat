@echo off
rem Side-by-side test of speech models on one of your recorded lectures:
rem the current model, Hinglish-Apex and Indic-Transcribe-Flex.
rem
rem   compare.bat                         newest recorded lecture, first 10 minutes
rem   compare.bat "path\audio.wav" 20     that file, first 20 minutes (0 = whole file)
rem
rem Uses its own environment (.venv-compare), so the app itself is not changed. The first
rem run downloads about 6 GB (PyTorch and the two new models).
setlocal
cd /d "%~dp0"

set "PY="
py -3.12 -c "import sys" >nul 2>nul && set "PY=py -3.12"
if not defined PY (
    python -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)" >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo Python 3.12 is required - see README.md.
    goto :failed
)
if not exist ".venv-compare\Scripts\python.exe" (
    echo Creating the test environment...
    %PY% -m venv .venv-compare || goto :failed
)
set "VP=.venv-compare\Scripts\python.exe"

echo Installing packages (first run downloads about 4 GB)...
"%VP%" -m pip install -q --only-binary=:all: -r requirements.txt || goto :failed
where nvidia-smi >nul 2>nul
if not errorlevel 1 (
    "%VP%" -m pip install -q --only-binary=:all: -r requirements-gpu.txt || goto :failed
)
"%VP%" -m pip install -q --only-binary=:all: -r compare\requirements-compare.txt --extra-index-url https://download.pytorch.org/whl/cu126 || goto :failed

"%VP%" -c "import torch; print('PyTorch', torch.__version__, '- GPU available:', torch.cuda.is_available())"
if errorlevel 1 (
    echo.
    echo Windows blocked PyTorch, which Apex conversion and Indic-Transcribe-Flex need.
    echo Only the current model can be tested on this PC.
    "%VP%" compare\compare_models.py %* --engines prime
    goto :end
)

echo.
"%VP%" compare\compare_models.py --convert-apex

echo.
"%VP%" compare\compare_models.py %*

:end
echo.
pause
exit /b 0

:failed
echo.
echo The comparison could not start - see the messages above.
pause
exit /b 1
