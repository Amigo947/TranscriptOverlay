"""Make native DLLs (VC++ runtime, NVIDIA CUDA libraries) findable before ctranslate2 loads.

Call setup_dll_paths() before importing faster_whisper or ctranslate2.
"""
import ctypes
import glob
import os
import site
import sys
import sysconfig

# Libraries CTranslate2 needs on the GPU. They come from the NVIDIA pip wheels in
# requirements-gpu.txt or from a CUDA 12 / cuDNN 9 install on PATH.
CUDA_DLLS = ("cublas64_12.dll", "cublasLt64_12.dll", "cudnn_ops64_9.dll", "cudnn_cnn64_9.dll")

# Loaded up front from the pip wheels so the cuDNN loader and its sub-libraries come
# from the same release (ctranslate2 ships its own cudnn64_9.dll loader).
_PRELOAD = ("cublasLt64_12.dll", "cublas64_12.dll", "cudnn64_9.dll")

_done = False


def _site_dirs():
    dirs = set()
    try:
        dirs.update(site.getsitepackages())
    except Exception:
        pass
    dirs.add(sysconfig.get_paths()["purelib"])
    return [d for d in dirs if os.path.isdir(d)]


def nvidia_dirs():
    found = []
    bases = _site_dirs()
    if getattr(sys, "frozen", False):
        # The packaged app keeps the wheels' nvidia\<lib>\bin layout in its _internal folder.
        bases.append(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)))
    for base in bases:
        found += glob.glob(os.path.join(base, "nvidia", "*", "bin"))
    return sorted(set(found))


def setup_dll_paths():
    global _done
    if _done or os.name != "nt":
        return
    _done = True

    # sys.prefix holds msvcp140.dll from the msvc-runtime wheel (machines without the
    # Visual C++ redistributable need it).
    added = []
    for d in [sys.prefix] + nvidia_dirs():
        if not os.path.isdir(d):
            continue
        try:
            os.add_dll_directory(d)
        except OSError:
            continue
        added.append(d)
    os.environ["PATH"] = os.pathsep.join(added + [os.environ.get("PATH", "")])

    nv = nvidia_dirs()
    for name in _PRELOAD:
        for d in nv:
            path = os.path.join(d, name)
            if os.path.isfile(path):
                try:
                    ctypes.WinDLL(path)
                except OSError:
                    pass
                break


def missing_cuda_dlls():
    dirs = [d for d in os.environ.get("PATH", "").split(os.pathsep) if d]
    return [name for name in CUDA_DLLS if not any(os.path.isfile(os.path.join(d, name)) for d in dirs)]
