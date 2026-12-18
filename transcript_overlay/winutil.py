"""Windows window tricks (ctypes): hide from screen capture, hide from the taskbar,
click-through, and global hotkeys."""
import ctypes
import logging
import threading
from ctypes import wintypes

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LONG_PTR = ctypes.c_ssize_t
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_LAYERED = 0x00080000
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x1, 0x2, 0x4, 0x10, 0x20
GA_ROOT = 2
WDA_NONE = 0x0
WDA_MONITOR = 0x1
WDA_EXCLUDEFROMCAPTURE = 0x11  # Windows 10 2004 and later
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000

user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = LONG_PTR
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, LONG_PTR]
user32.SetWindowLongPtrW.restype = LONG_PTR
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, wintypes.UINT]
user32.SetWindowPos.restype = wintypes.BOOL
user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
user32.GetWindowDisplayAffinity.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowDisplayAffinity.restype = wintypes.BOOL
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
kernel32.GetCurrentThreadId.restype = wintypes.DWORD


def enable_dpi_awareness():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def toplevel_hwnd(widget_hwnd):
    return user32.GetAncestor(widget_hwnd, GA_ROOT) or widget_hwnd


def _change_exstyle(hwnd, add=0, remove=0):
    style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    new = (style | add) & ~remove
    if new != style:
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, new)
        user32.SetWindowPos(hwnd, None, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)


def hide_from_capture(hwnd, enable=True):
    """Keep the window out of screenshots, recordings and screen sharing.

    Returns "excluded" (invisible to capture), "blacked-out" (older Windows: shows as a
    black box), "off" or "failed".
    """
    if not enable:
        user32.SetWindowDisplayAffinity(hwnd, WDA_NONE)
        return "off"
    if user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE):
        return "excluded"
    if user32.SetWindowDisplayAffinity(hwnd, WDA_MONITOR):
        return "blacked-out"
    log.warning("SetWindowDisplayAffinity failed: %s", ctypes.get_last_error())
    return "failed"


def capture_affinity(hwnd):
    value = wintypes.DWORD()
    if user32.GetWindowDisplayAffinity(hwnd, ctypes.byref(value)):
        return value.value
    return None


def hide_from_taskbar(hwnd):
    """No taskbar button and no Alt+Tab entry."""
    _change_exstyle(hwnd, add=WS_EX_TOOLWINDOW, remove=WS_EX_APPWINDOW)


def set_click_through(hwnd, enabled):
    """Let mouse clicks pass through the window to whatever is underneath."""
    if enabled:
        _change_exstyle(hwnd, add=WS_EX_LAYERED | WS_EX_TRANSPARENT)
    else:
        _change_exstyle(hwnd, remove=WS_EX_TRANSPARENT)


_MODS = {"ctrl": MOD_CONTROL, "control": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "win": MOD_WIN}


ERROR_ALREADY_EXISTS = 183
INFINITE = 0xFFFFFFFF
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.SetEvent.argtypes = [wintypes.HANDLE]
kernel32.SetEvent.restype = wintypes.BOOL
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD


class SingleInstance:
    """One running copy per user session. A second launch calls notify_running() so the
    first copy brings its window back (see listen())."""

    def __init__(self, name="TranscriptOverlay"):
        self._mutex = kernel32.CreateMutexW(None, False, f"Local\\{name}.Instance")
        self.first = not (self._mutex and ctypes.get_last_error() == ERROR_ALREADY_EXISTS)
        self._show = kernel32.CreateEventW(None, False, False, f"Local\\{name}.Show")

    def notify_running(self):
        if self._show:
            kernel32.SetEvent(self._show)

    def listen(self, callback):
        """Call callback (on a background thread) each time another launch is attempted."""
        if not self._show:
            return

        def wait():
            while kernel32.WaitForSingleObject(self._show, INFINITE) == 0:
                callback()

        threading.Thread(target=wait, name="single-instance", daemon=True).start()


def parse_hotkey(combo):
    mods, vk = 0, None
    for part in (p.strip().lower() for p in combo.split("+")):
        if not part:
            continue
        if part in _MODS:
            mods |= _MODS[part]
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        elif part[0] == "f" and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
            vk = 0x6F + int(part[1:])
        elif part == "space":
            vk = 0x20
        else:
            raise ValueError(f"Unknown key '{part}' in hotkey '{combo}'")
    if vk is None:
        raise ValueError(f"Hotkey '{combo}' has no key")
    return mods | MOD_NOREPEAT, vk


class HotkeyListener(threading.Thread):
    """Registers global hotkeys and calls the matching callback (on this thread)."""

    def __init__(self, bindings):
        super().__init__(name="hotkeys", daemon=True)
        self.bindings = dict(bindings)   # combo -> callback
        self.failed = []
        self._tid = None
        self._ready = threading.Event()

    def run(self):
        self._tid = kernel32.GetCurrentThreadId()
        callbacks = {}
        for i, (combo, callback) in enumerate(self.bindings.items(), 1):
            try:
                mods, vk = parse_hotkey(combo)
            except ValueError as e:
                log.warning("%s", e)
                self.failed.append(combo)
                continue
            if user32.RegisterHotKey(None, i, mods, vk):
                callbacks[i] = callback
            else:
                log.warning("Hotkey %s is already used by another app", combo)
                self.failed.append(combo)
        self._ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                callback = callbacks.get(msg.wParam)
                if callback:
                    try:
                        callback()
                    except Exception:
                        log.exception("Hotkey callback failed")
        for i in callbacks:
            user32.UnregisterHotKey(None, i)

    def wait_ready(self, timeout=2.0):
        self._ready.wait(timeout)

    def stop(self):
        if self._ready.wait(2.0) and self._tid:
            user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
