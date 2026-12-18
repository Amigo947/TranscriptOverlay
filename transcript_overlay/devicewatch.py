"""Read the Windows default playback device through the Core Audio COM API (ctypes only).

Used to notice when sound moves to another device (headphones plugged in, Bluetooth
headset connected) so system-audio capture can follow it.
"""
import ctypes
from ctypes import POINTER, byref, c_int, c_ulong, c_void_p, c_wchar_p

_ole32 = ctypes.windll.ole32
_HRESULT = ctypes.c_long

CLSCTX_ALL = 0x17
COINIT_MULTITHREADED = 0x0
E_RENDER = 0
E_CONSOLE = 0


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _guid(text):
    g = _GUID()
    hr = _ole32.CLSIDFromString(c_wchar_p(text), byref(g))
    if hr != 0:
        raise OSError(f"CLSIDFromString failed: {hr:#x}")
    return g


_CLSID_MMDeviceEnumerator = _guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
_IID_IMMDeviceEnumerator = _guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")

_Release = ctypes.WINFUNCTYPE(c_ulong, c_void_p)
_GetDefaultAudioEndpoint = ctypes.WINFUNCTYPE(_HRESULT, c_void_p, c_int, c_int, POINTER(c_void_p))
_GetId = ctypes.WINFUNCTYPE(_HRESULT, c_void_p, POINTER(c_wchar_p))


def _method(obj, index, proto):
    vtable = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    return proto(vtable[index])


def default_playback_device_id():
    """Return the endpoint id of the default playback device, or None if there is none."""
    _ole32.CoInitializeEx(None, COINIT_MULTITHREADED)  # S_FALSE / changed-mode are fine
    enumerator = c_void_p()
    hr = _ole32.CoCreateInstance(
        byref(_CLSID_MMDeviceEnumerator), None, CLSCTX_ALL, byref(_IID_IMMDeviceEnumerator), byref(enumerator)
    )
    if hr != 0 or not enumerator:
        return None
    device = c_void_p()
    try:
        # IMMDeviceEnumerator::GetDefaultAudioEndpoint is vtable slot 4.
        if _method(enumerator, 4, _GetDefaultAudioEndpoint)(enumerator, E_RENDER, E_CONSOLE, byref(device)) != 0:
            return None
        device_id = c_wchar_p()
        # IMMDevice::GetId is vtable slot 5.
        if _method(device, 5, _GetId)(device, byref(device_id)) != 0:
            return None
        try:
            return device_id.value
        finally:
            _ole32.CoTaskMemFree(device_id)
    except OSError:
        return None
    finally:
        if device:
            _method(device, 2, _Release)(device)
        _method(enumerator, 2, _Release)(enumerator)
