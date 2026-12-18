# PyInstaller build of the installed app. Run build.bat rather than this directly.
#
# Produces dist\TranscriptOverlay\ with two programs sharing one runtime:
#   Transcript Overlay.exe       the overlay (no console window)
#   transcript-overlay-cli.exe   the same app with a console, for --check-gpu, --transcribe, ...
# The NVIDIA CUDA libraries are bundled when requirements-gpu.txt is installed in the
# build environment, so build on (or for) the GPU machine.
import glob
import os
import re
import site
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                 VarFileInfo, VarStruct, VSVersionInfo)

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
ICON = os.path.join(SPECPATH, "app.ico")

with open(os.path.join(ROOT, "transcript_overlay", "__init__.py"), encoding="utf-8") as f:
    VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', f.read()).group(1)
_parts = tuple(int(p) for p in (VERSION.split(".") + ["0", "0", "0"])[:4])

binaries = collect_dynamic_libs("ctranslate2")
datas = collect_data_files("faster_whisper")   # Silero VAD model

# Visual C++ runtime from the msvc-runtime wheel (venv root), for PCs without the redistributable.
for pattern in ("msvcp140*.dll", "concrt140.dll", "vcomp140.dll", "vcruntime140*.dll"):
    for path in glob.glob(os.path.join(sys.prefix, pattern)):
        binaries.append((path, "."))

# NVIDIA CUDA libraries, keeping the wheels' nvidia\<lib>\bin layout (dll_setup.py looks there).
_site = set(site.getsitepackages())
for sp in _site:
    for bin_dir in glob.glob(os.path.join(sp, "nvidia", "*", "bin")):
        rel = os.path.relpath(bin_dir, sp)
        for dll in glob.glob(os.path.join(bin_dir, "*.dll")):
            binaries.append((dll, rel))

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=["hf_xet"],
    excludes=["matplotlib", "PIL", "pytest", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)


def version_info(description, filename):
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=_parts, prodvers=_parts),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("FileDescription", description),
                StringStruct("FileVersion", VERSION),
                StringStruct("InternalName", filename),
                StringStruct("OriginalFilename", filename + ".exe"),
                StringStruct("ProductName", "Transcript Overlay"),
                StringStruct("ProductVersion", VERSION),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    )


gui = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Transcript Overlay",
    icon=ICON,
    console=False,
    upx=False,
    version=version_info("Transcript Overlay", "Transcript Overlay"),
)
cli = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="transcript-overlay-cli",
    icon=ICON,
    console=True,
    upx=False,
    version=version_info("Transcript Overlay (command line)", "transcript-overlay-cli"),
)
COLLECT(gui, cli, a.binaries, a.datas, name="TranscriptOverlay", upx=False)
