"""PALMS on Windows, with nothing but what Windows brings along.

Everything is done the way a mouse, a keyboard and the buttons of a window do it. So a
program still asks about unsaved work when its window is closed, and one without an X stays.
Windows refuses all of this for programs that run as administrator, unless PALMS does too.
"""

from __future__ import annotations

import ctypes
import os
import threading
import time
import uuid
import winreg
from ctypes import wintypes
from functools import lru_cache
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from palms.system import edid
from palms.system.directshow import Controls, guid, method, open_camera
from palms.system.kinds import (UNKNOWN_SIZE, Place, Rect, Refused, Screen, Window, fills, fitted,
                                middle)

__all__ = ["NAME", "FONT", "PAUSE", "BARRED", "NO_CAMERA", "prepare", "introduce", "missing",
           "put_in_menu", "take_out_of_menu", "alone", "when_closed", "full_speed", "shelter",
           "apart", "screens", "layout", "Cursor", "Desk",
           "PauseKey", "volume", "light_panel", "beep", "sees_through", "float_above",
           "cover", "come_forward", "picture", "open_camera", "Controls"]

NAME, FONT, PAUSE = "Windows", "Segoe UI", "Ctrl+Alt+P"
BARRED = "{} runs as administrator, so Windows does not let PALMS use it."
NO_CAMERA = ("Is it connected, is another app using it, or is camera access switched off in the "
             "privacy settings of Windows?")

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
_dwm = ctypes.WinDLL("dwmapi")
_VISIT = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_HWND = wintypes.HWND
for _name, _result, *_takes in (
        ("EnumWindows", wintypes.BOOL, _VISIT, wintypes.LPARAM),
        ("GetForegroundWindow", _HWND), ("SetForegroundWindow", wintypes.BOOL, _HWND),
        ("BringWindowToTop", wintypes.BOOL, _HWND), ("IsWindow", wintypes.BOOL, _HWND),
        ("IsWindowVisible", wintypes.BOOL, _HWND), ("IsWindowEnabled", wintypes.BOOL, _HWND),
        ("IsIconic", wintypes.BOOL, _HWND), ("IsZoomed", wintypes.BOOL, _HWND),
        ("IsHungAppWindow", wintypes.BOOL, _HWND),
        ("GetAncestor", _HWND, _HWND, wintypes.UINT), ("WindowFromPoint", _HWND, wintypes.POINT),
        ("GetWindowLongW", wintypes.LONG, _HWND, ctypes.c_int),
        ("GetClassNameW", ctypes.c_int, _HWND, wintypes.LPWSTR, ctypes.c_int),
        ("GetWindowTextW", ctypes.c_int, _HWND, wintypes.LPWSTR, ctypes.c_int),
        ("GetWindowRect", wintypes.BOOL, _HWND, ctypes.POINTER(wintypes.RECT)),
        ("GetWindowThreadProcessId", wintypes.DWORD, _HWND, ctypes.POINTER(wintypes.DWORD)),
        ("AttachThreadInput", wintypes.BOOL, wintypes.DWORD, wintypes.DWORD, wintypes.BOOL),
        ("SetWindowPos", wintypes.BOOL, _HWND, _HWND, ctypes.c_int, ctypes.c_int,
         ctypes.c_int, ctypes.c_int, wintypes.UINT),
        ("ShowWindow", wintypes.BOOL, _HWND, ctypes.c_int),
        ("PostMessageW", wintypes.BOOL, _HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)):
    _function = getattr(_user32, _name)
    _function.restype, _function.argtypes = _result, _takes
_dwm.DwmGetWindowAttribute.argtypes = [_HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
_kernel32.GetConsoleWindow.restype = _HWND
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.GetCurrentProcess.restype = wintypes.HANDLE
_advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                       ctypes.POINTER(wintypes.HANDLE)]
_advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                          wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]


# -- PALMS as a program -----------------------------------------------------
def prepare() -> None:
    """Pin this process to real pixels. A program that does not say it understands scaled
    screens is shown a made-up desktop, and a cursor position worked out there lands in the
    wrong place. Safe to call more than once."""
    # Qt would otherwise scale coordinates again on top.
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
    try:
        if _user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):       # for each screen
            return
    except (AttributeError, OSError):
        pass                                              # Windows before 10
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass


def introduce(_qt) -> None:
    """The taskbar shows the logo of PALMS then, for the practice, and not the one of Python."""
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PALMS")


def missing() -> str:
    return ""                                             # Windows has everybody move the cursor


_START_MENU, _DESKTOP = "A77F5D77-2E2B-44C3-A6A2-ABA601054A51", "B4BFCC3A-DB2C-424C-B029-7FE99A87C641"


def _entries() -> List[Path]:
    """Where a shortcut to PALMS belongs: in the Start menu, and on the desktop."""
    found, folder = [], ctypes.c_wchar_p()
    for which in (_START_MENU, _DESKTOP):
        if not ctypes.windll.shell32.SHGetKnownFolderPath(guid(which), 0, None, ctypes.byref(folder)):
            found.append(Path(folder.value) / "PALMS.lnk")
            ctypes.windll.ole32.CoTaskMemFree(folder)
    return found


def put_in_menu(folder: Path) -> str:
    """So that PALMS can be started like any other program. Returns what to say about that."""
    for entry in _entries():
        shortcut(entry, folder / "palms.bat", folder / "palms.ico")
    return "PALMS is in the Start menu now, and on the desktop."


def take_out_of_menu() -> None:
    for entry in _entries():
        entry.unlink(missing_ok=True)


def shortcut(entry: Path, to: Path, icon: Path) -> None:
    """Make a shortcut. (With PowerShell that fails if a folder has an unusual name.)"""
    ole32, link, file = ctypes.OleDLL("ole32"), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        ole32.CoInitializeEx(None, 2)
    except OSError:
        pass                                              # already started, another way
    ole32.CoCreateInstance(guid("00021401-0000-0000-C000-000000000046"), None, 1,
                           guid("000214F9-0000-0000-C000-000000000046"), ctypes.byref(link))
    text = ctypes.c_wchar_p
    method(link, 20, text)(link, str(to))
    method(link, 9, text)(link, str(to.parent))
    method(link, 17, text, ctypes.c_int)(link, str(icon), 0)
    method(link, 7, text)(link, "Use this PC with your hands")
    method(link, 0, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
        link, guid("0000010B-0000-0000-C000-000000000046"), ctypes.byref(file))
    method(file, 6, text, wintypes.BOOL)(file, str(entry), True)
    for thing in (file, link):
        method(thing, 2, result=ctypes.c_ulong)(thing)    # done with it


def alone(name: str) -> Optional[Callable[[], None]]:
    """Two of these would fight over the cursor. Windows forgets the name when PALMS ends."""
    ctypes.set_last_error(0)
    mutex = _kernel32.CreateMutexW(None, False, f"Local\\{name}")
    if ctypes.get_last_error() == 183:                    # it exists already
        _kernel32.CloseHandle(mutex)
        return None
    return lambda: _kernel32.CloseHandle(mutex)


_CTRL_C = 0


def when_closed(ended: threading.Event, tidy: threading.Event) -> Callable[[], None]:
    """Sets ``ended`` when the window is closed that PALMS runs in, and waits for ``tidy``.
    Returns what undoes this."""
    def closing(event: int) -> bool:
        """Windows calls this, and ends PALMS as soon as it returns, or after 5 seconds."""
        if event != _CTRL_C:
            ended.set()
            tidy.wait(4.0)
        return False

    handler = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_ulong)(closing)
    _kernel32.SetConsoleCtrlHandler(handler, True)
    return lambda: _kernel32.SetConsoleCtrlHandler(handler, False)


class _Throttling(ctypes.Structure):
    _fields_ = [("version", ctypes.c_ulong), ("control", ctypes.c_ulong),
                ("state", ctypes.c_ulong)]


def full_speed() -> None:
    """Ask Windows not to park this on the slow cores: PALMS is never in front."""
    me = wintypes.HANDLE(_kernel32.GetCurrentProcess())
    state = _Throttling(1, 1, 0)                          # execution speed: never throttle
    _kernel32.SetProcessInformation(me, 4, ctypes.byref(state), ctypes.sizeof(state))
    _kernel32.SetPriorityClass(me, 0x00008000)            # above normal


def shelter() -> None:
    """Only macOS and Linux need this: see :mod:`palms.system.unix`."""


def apart() -> None:
    """Closing the window PALMS runs in would end the camera's process on the spot, with the
    camera still set up for PALMS. Without a window it ends when its pipe does, in order."""
    _kernel32.FreeConsole()


_THEME = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def light_panel() -> bool:
    """Whether the taskbar is light."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _THEME) as key:
            return bool(winreg.QueryValueEx(key, "SystemUsesLightTheme")[0])
    except OSError:
        return False


def beep(pitch: int, ms: int) -> None:
    import winsound

    threading.Thread(target=winsound.Beep, args=(pitch, ms), daemon=True).start()


# -- the mouse and the keys -------------------------------------------------
class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("data", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("extra", ctypes.c_size_t)]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("key", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _EITHER(ctypes.Union):
    _fields_ = [("mouse", _MOUSEINPUT), ("key", _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("of", _EITHER)]


_MOVE, _ABSOLUTE, _ALL_SCREENS = 0x0001, 0x8000, 0x4000
_BUTTONS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}
_WHEEL, _TILT, _KEY_UP = 0x0800, 0x1000, 0x0002
_KEYS = {"apps": 0x12, "tab": 0x09, "windows": 0x5B, "ctrl": 0x11, "play": 0xB3, "next": 0xB0,
         "previous": 0xB1, "louder": 0xAF, "quieter": 0xAE}
_SWAPPED, _LEFT_EDGE, _TOP_EDGE, _WIDTH, _HEIGHT = 23, 76, 77, 78, 79      # to ask Windows for
_TOUCHPAD = r"Software\Microsoft\Windows\CurrentVersion\PrecisionTouchPad"


class Cursor:
    """The real mouse, and the few keys that PALMS presses."""

    @staticmethod
    def _mouse(flags: int, x: int = 0, y: int = 0, data: int = 0) -> _INPUT:
        return _INPUT(0, _EITHER(mouse=_MOUSEINPUT(x, y, data & 0xFFFFFFFF, flags, 0, 0)))

    @staticmethod
    def _key(name: str, down: bool) -> _INPUT:
        return _INPUT(1, _EITHER(key=_KEYBDINPUT(_KEYS[name], 0, 0 if down else _KEY_UP, 0, 0)))

    @staticmethod
    def _send(*events: _INPUT) -> None:
        """All of these at once: nothing comes in between."""
        row = (_INPUT * len(events))(*events)
        _user32.SendInput(len(events), row, ctypes.sizeof(_INPUT))

    @staticmethod
    def where() -> Optional[Place]:
        """Where the cursor is. None while Windows shows the lock screen or a permission
        prompt."""
        point = wintypes.POINT()
        return (point.x, point.y) if _user32.GetCursorPos(ctypes.byref(point)) else None

    def place(self, x: int, y: int) -> None:
        """Put the cursor on this pixel of the desktop."""
        left, top, width, height = (_user32.GetSystemMetrics(n) for n in
                                    (_LEFT_EDGE, _TOP_EDGE, _WIDTH, _HEIGHT))
        # Windows counts 65536 steps across all screens together and rounds down to a
        # pixel. Rounding up here lands on exactly the one that is meant.
        self._send(self._mouse(_MOVE | _ABSOLUTE | _ALL_SCREENS,
                               ((x - left) * 65536 + width - 1) // width,
                               ((y - top) * 65536 + height - 1) // height))

    def button(self, name: str, down: bool) -> None:
        """Press or release the "left" (main), "right" or "middle" button."""
        if name != "middle" and _user32.GetSystemMetrics(_SWAPPED):       # a left-hander's mouse
            name = "left" if name == "right" else "right"
        self._send(self._mouse(_BUTTONS[name][0 if down else 1]))

    @staticmethod
    def twice() -> float:
        """Within how many seconds two clicks are a double-click."""
        return _user32.GetDoubleClickTime() / 1000

    def wheel(self, forwards: int, right: int) -> None:
        """Turn the wheel, and tilt it. 120 is one notch, in most programs three lines.
        Smaller steps are what a touchpad sends."""
        if forwards:
            self._send(self._mouse(_WHEEL, data=forwards))
        if right:
            self._send(self._mouse(_TILT, data=right))

    def zoom(self, forwards: int) -> None:
        """Turn the wheel with the Ctrl key held down: nearly every program zooms then."""
        self._send(self._key("ctrl", True), self._mouse(_WHEEL, data=forwards),
                   self._key("ctrl", False))

    def key(self, name: str, down: bool) -> None:
        """Press or release a key: see :mod:`palms.keys`. "apps" is the one that keeps the row
        of apps open."""
        self._send(self._key(name, down))

    def overview(self) -> bool:
        """All windows at a glance. Again: back. False if this system has nothing like that."""
        self._send(self._key("windows", True), self._key("tab", True), self._key("tab", False),
                   self._key("windows", False))
        return True

    @staticmethod
    def follows() -> bool:
        """Whether a page goes the way the fingers go, or the other way: as it is set for
        the touchpad."""
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _TOUCHPAD) as key:
                return winreg.QueryValueEx(key, "ScrollDirection")[0] == 0
        except OSError:
            return True


_PRESSED, _QUIT = 0x0312, 0x0012
_ALT, _CTRL, _ONCE = 0x0001, 0x0002, 0x4000


class PauseKey:
    NAME = PAUSE

    def __init__(self, pressed: Callable[[], None]) -> None:
        """``pressed`` is called from a thread of its own."""
        self._pressed, self._ready = pressed, threading.Event()
        self._id = 0
        self.works = False                                # another program can have it already
        self._thread = threading.Thread(target=self._listen, name="pause key", daemon=True)

    def start(self) -> "PauseKey":
        self._thread.start()
        self._ready.wait(2.0)
        return self

    def stop(self) -> None:
        _user32.PostThreadMessageW(self._id, _QUIT, 0, 0)
        self._thread.join(timeout=1.0)

    def _listen(self) -> None:
        self._id = _kernel32.GetCurrentThreadId()
        message = wintypes.MSG()
        _user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)     # from now on it gets some
        self.works = bool(_user32.RegisterHotKey(None, 1, _CTRL | _ALT | _ONCE, ord("P")))
        self._ready.set()
        while _user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == _PRESSED:
                self._pressed()
        _user32.UnregisterHotKey(None, 1)


# -- the screens ------------------------------------------------------------
class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", _RECT), ("rcWork", _RECT),
                ("dwFlags", wintypes.DWORD), ("szDevice", ctypes.c_wchar * 32)]


class _LUID(ctypes.Structure):
    _fields_ = [("low", wintypes.DWORD), ("high", ctypes.c_long)]


class _SOURCE(ctypes.Structure):
    _fields_ = [("adapter", _LUID), ("id", ctypes.c_uint32), ("mode", ctypes.c_uint32),
                ("status", ctypes.c_uint32)]


class _TARGET(ctypes.Structure):
    _fields_ = [("adapter", _LUID), ("id", ctypes.c_uint32), ("mode", ctypes.c_uint32),
                ("technology", ctypes.c_uint32), ("rotation", ctypes.c_uint32),
                ("scaling", ctypes.c_uint32), ("refresh", ctypes.c_uint32 * 2),
                ("scanline", ctypes.c_uint32), ("available", wintypes.BOOL),
                ("status", ctypes.c_uint32)]


class _PATH(ctypes.Structure):
    _fields_ = [("source", _SOURCE), ("target", _TARGET), ("flags", ctypes.c_uint32)]


class _MODE(ctypes.Structure):
    _fields_ = [("raw", ctypes.c_uint32 * 16)]            # not read, only received


class _HEADER(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("size", ctypes.c_uint32),
                ("adapter", _LUID), ("id", ctypes.c_uint32)]


class _SOURCE_NAME(ctypes.Structure):
    _fields_ = [("header", _HEADER), ("gdi", ctypes.c_wchar * 32)]


class _TARGET_NAME(ctypes.Structure):
    _fields_ = [("header", _HEADER), ("flags", ctypes.c_uint32),
                ("technology", ctypes.c_uint32), ("maker", ctypes.c_uint16),
                ("product", ctypes.c_uint16), ("connector", ctypes.c_uint32),
                ("name", ctypes.c_wchar * 64), ("path", ctypes.c_wchar * 128)]


_ONLY_ACTIVE = 2
_BUILT_IN = {0x80000000, 11, 13, 6}       # internal, embedded DisplayPort, UDI, LVDS
_EACH = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(_RECT),
                           wintypes.LPARAM)


def _connections() -> Dict[str, Tuple[str, bool, Tuple[float, float]]]:
    """GDI device name -> (friendly name, built in, size in mm)."""
    paths, modes = ctypes.c_uint32(), ctypes.c_uint32()
    if _user32.GetDisplayConfigBufferSizes(_ONLY_ACTIVE, ctypes.byref(paths),
                                           ctypes.byref(modes)):
        return {}
    path, mode = (_PATH * paths.value)(), (_MODE * modes.value)()
    if _user32.QueryDisplayConfig(_ONLY_ACTIVE, ctypes.byref(paths), path,
                                  ctypes.byref(modes), mode, None):
        return {}
    out = {}
    for p in path[:paths.value]:
        source, target = _SOURCE_NAME(), _TARGET_NAME()
        source.header = _HEADER(1, ctypes.sizeof(source), p.source.adapter, p.source.id)
        target.header = _HEADER(2, ctypes.sizeof(target), p.target.adapter, p.target.id)
        if _user32.DisplayConfigGetDeviceInfo(ctypes.byref(source)) or \
                _user32.DisplayConfigGetDeviceInfo(ctypes.byref(target)):
            continue
        out[source.gdi] = (target.name, p.target.technology in _BUILT_IN,
                           _reported_size(target.path))
    return out


def _reported_size(path: str) -> Tuple[float, float]:
    r"""Its size in millimetres. ``path`` looks like
    ``\\?\DISPLAY#ABC1234#5&12345678&0&UID256#{...}``."""
    parts = path.split("#")
    if len(parts) < 3:
        return UNKNOWN_SIZE
    key = rf"SYSTEM\CurrentControlSet\Enum\DISPLAY\{parts[1]}\{parts[2]}\Device Parameters"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
            return edid.size(winreg.QueryValueEx(handle, "EDID")[0])
    except OSError:
        return UNKNOWN_SIZE


def screens() -> List[Screen]:
    """Every active screen, as Windows knows it."""
    known, found = _connections(), []

    def visit(handle, _dc, _rect, _data):
        info = _MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        if _user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            m, w = info.rcMonitor, info.rcWork
            name, builtin, size = known.get(info.szDevice, ("", False, UNKNOWN_SIZE))
            size = edid.turned(size, m.right - m.left, m.bottom - m.top)
            found.append(Screen(info.szDevice, name or ("Laptop screen" if builtin else "Screen"),
                                (m.left, m.top, m.right, m.bottom),
                                (w.left, w.top, w.right, w.bottom),
                                bool(info.dwFlags & 1), builtin, size))
        return True

    _user32.EnumDisplayMonitors(None, None, _EACH(visit), 0)
    return found


def layout() -> List[Rect]:
    found: List[Rect] = []

    def visit(_handle, _dc, rect, _data):
        r = rect.contents
        found.append((r.left, r.top, r.right, r.bottom))
        return True

    _user32.EnumDisplayMonitors(None, None, _EACH(visit), 0)
    return found


# -- the windows of other programs ------------------------------------------
_LOOKS, _MORE_LOOKS = -16, -20           # what to ask GetWindowLong for
_MINIMISES, _MAXIMISES = 0x00020000, 0x00010000                     # has a button for it
_TOPMOST, _CLICKED_THROUGH, _TOOL, _NEVER_ACTIVE = 0x8, 0x20, 0x80, 0x08000000
_SEEN_EDGES, _CLOAKED = 9, 14            # what to ask the window manager for
_COMMAND, _CLOSE, _MINIMISE, _MAXIMISE = 0x0112, 0xF060, 0xF020, 0xF030
_SHOW_MAXIMISED, _RESTORE = 3, 9
_SAME_ORDER, _STAY_INACTIVE = 0x0004, 0x0010
_DENIED, _ELEVATED = 5, 20               # an error, and what to ask a process for
# The desktop, the taskbar, the Start menu, the overview of all windows: Windows itself.
_WINDOWS_ITSELF = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                   "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow",
                   "MultitaskingViewFrame", "ForegroundStaging"}
_NOT_ALLOWED = "Windows does not let PALMS touch {}: it runs as administrator."


class Desk:
    """The windows of other programs. What cannot be done raises :class:`Refused`."""

    # -- looking ------------------------------------------------------------
    def stack(self) -> List[Window]:
        """Those on the screens now that people know as windows, front to back."""
        active, found = _user32.GetForegroundWindow(), []

        def visit(handle: int, _more: int) -> bool:
            if self._counts(handle):
                found.append(Window(
                    handle, _process(handle), _title(handle), self._seen(handle),
                    bool(_user32.GetWindowLongW(handle, _MORE_LOOKS) & _TOPMOST), handle == active))
            return True

        _user32.EnumWindows(_VISIT(visit), 0)
        return found

    def where(self, handle: int) -> Optional[Rect]:
        """Where a window is seen. None if it is not: closed or minimised."""
        if not _user32.IsWindowVisible(handle) or _user32.IsIconic(handle):
            return None
        return self._seen(handle)

    def there(self, window: Window) -> bool:
        """Whether this one is still open."""
        return bool(_user32.IsWindow(window.handle)) and _process(window.handle) == window.process

    def hangs(self, handle: int) -> bool:
        return bool(_user32.IsHungAppWindow(handle))

    def barred(self, at: Optional[Place]) -> Optional[Window]:
        """The active window, or the one at that place, if it runs as administrator and PALMS
        does not. Windows then ignores what PALMS does with the mouse and the keys there."""
        for handle in (_user32.GetForegroundWindow(),
                       at and _user32.GetAncestor(_user32.WindowFromPoint(wintypes.POINT(*at)), 2)):
            process = _process(handle) if handle else 0
            if process and _is_admin(process) and not _is_admin(os.getpid()):
                return Window(handle, process, _title(handle) or "This window")
        return None

    @staticmethod
    def _counts(handle: int) -> bool:
        """Whether this is a window as people know them, on the screen now."""
        if not _user32.IsWindowVisible(handle) or _user32.IsIconic(handle) or \
                _user32.GetWindowLongW(handle, _MORE_LOOKS) & (
                    _TOOL | _NEVER_ACTIVE | _CLICKED_THROUGH) or not _title(handle):
            return False
        cloaked = wintypes.DWORD()                        # an app that sleeps, or on another desktop
        _dwm.DwmGetWindowAttribute(handle, _CLOAKED, ctypes.byref(cloaked), 4)
        kind = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(handle, kind, 64)
        return not cloaked.value and kind.value not in _WINDOWS_ITSELF

    @staticmethod
    def _box(handle: int) -> Rect:
        box = wintypes.RECT()
        _user32.GetWindowRect(handle, ctypes.byref(box))
        return box.left, box.top, box.right, box.bottom

    def _seen(self, handle: int) -> Rect:
        """Where its edges are seen. To Windows it is a little bigger, by invisible borders."""
        box = wintypes.RECT()
        if _dwm.DwmGetWindowAttribute(handle, _SEEN_EDGES, ctypes.byref(box),
                                      ctypes.sizeof(box)):
            return self._box(handle)
        return box.left, box.top, box.right, box.bottom

    # -- doing --------------------------------------------------------------
    @staticmethod
    def _command(handle: int, command: int) -> None:
        """What its own buttons and its menu send."""
        if not _user32.PostMessageW(handle, _COMMAND, command, 0):
            raise Refused(_NOT_ALLOWED)

    def close(self, handle: int) -> Optional[str]:
        """Press its X. Returns what there is to say if it is still open then."""
        if not _user32.IsWindowEnabled(handle):
            raise Refused("{} is waiting for an answer in another window first.")
        if handle == _own_window():
            raise Refused("That is the window PALMS runs in, so it stays open. "
                          "Close it with its X to end PALMS.")
        self._command(handle, _CLOSE)
        for _ in range(20):
            time.sleep(0.05)
            if not _user32.IsWindow(handle) or not _user32.IsWindowVisible(handle):
                return None
        return "{} is still open. Perhaps it asks about unsaved work."

    def maximise(self, handle: int) -> None:
        if not _user32.GetWindowLongW(handle, _LOOKS) & _MAXIMISES:
            raise Refused("{} has only one size.")
        self._command(handle, _MAXIMISE)
        self.to_front(handle)

    def minimise(self, handle: int) -> None:
        if not _user32.GetWindowLongW(handle, _LOOKS) & _MINIMISES:
            raise Refused("{} cannot be minimised.")
        self._command(handle, _MINIMISE)

    def carry(self, handle: int, screens: Sequence[Screen], to: Screen) -> None:
        """Move it to the same part of another screen."""
        seen = self._seen(handle)
        here = next((s for s in screens if s.contains(*middle(seen))), to)
        whole, maximised = fills(seen, here), bool(_user32.IsZoomed(handle))
        if maximised and not whole:
            _user32.ShowWindow(handle, _RESTORE)
            seen = self._seen(handle)
        self._place(handle, to.rect if whole else fitted(seen, here.work, to.work))
        if maximised and not whole:
            _user32.ShowWindow(handle, _SHOW_MAXIMISED)
        self.to_front(handle)

    def _place(self, handle: int, place: Rect) -> None:
        """Put its edges where ``place`` says, as they are seen."""
        # On a screen with another scale a window changes its size as it arrives. So this
        # is done twice: the second time puts that right.
        for _ in range(2):
            box, seen = self._box(handle), self._seen(handle)
            left, top, right, bottom = (p + b - s for p, b, s in zip(place, box, seen))
            if not _user32.SetWindowPos(handle, None, left, top, right - left, bottom - top,
                                        _SAME_ORDER | _STAY_INACTIVE):
                raise Refused(_NOT_ALLOWED)

    @staticmethod
    def to_front(handle: int) -> None:
        """Make it the active window."""
        _user32.SetForegroundWindow(handle)
        front = _user32.GetForegroundWindow()
        if front == handle or not front or _user32.IsHungAppWindow(front):
            return
        # Windows does not let every program do that. But it lets one that shares its
        # keyboard and mouse with the active window, so they do for a moment.
        ours, theirs = _kernel32.GetCurrentThreadId(), _user32.GetWindowThreadProcessId(front, None)
        shared = theirs and theirs != ours and _user32.AttachThreadInput(ours, theirs, True)
        try:
            _user32.BringWindowToTop(handle)
            _user32.SetForegroundWindow(handle)
        finally:
            if shared:
                _user32.AttachThreadInput(ours, theirs, False)


def _title(handle: int) -> str:
    text = ctypes.create_unicode_buffer(200)
    _user32.GetWindowTextW(handle, text, 200)
    return " ".join(text.value.split())


def _process(handle: int) -> int:
    process = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(handle, ctypes.byref(process))
    return process.value


@lru_cache(maxsize=256)
def _is_admin(process: int) -> bool:
    """Whether it runs as administrator. Windows does not even say so to one that does not."""
    handle, token = _kernel32.OpenProcess(0x1000, False, process), wintypes.HANDLE()
    if not handle:
        return ctypes.get_last_error() == _DENIED
    try:
        if not _advapi32.OpenProcessToken(handle, 0x0008, ctypes.byref(token)):
            return ctypes.get_last_error() == _DENIED
        yes, size = wintypes.DWORD(), wintypes.DWORD()
        _advapi32.GetTokenInformation(token, _ELEVATED, ctypes.byref(yes), 4, ctypes.byref(size))
        _kernel32.CloseHandle(token)
        return bool(yes.value)
    finally:
        _kernel32.CloseHandle(handle)


def _own_window() -> Optional[int]:
    """The window PALMS prints in. Windows Terminal only lends it one: then that is its owner."""
    console = _kernel32.GetConsoleWindow()
    return _user32.GetAncestor(console, 3) if console else None


# -- the display ------------------------------------------------------------
def sees_through() -> bool:
    return True


def float_above(_widget) -> None:
    """What Qt does by itself is enough here."""


def cover(widget) -> None:
    """One that stays on top lies over the taskbar too."""
    widget.show()


def come_forward(widget) -> None:
    Desk.to_front(int(widget.winId()))


class _Properties(ctypes.Structure):
    _fields_ = [("which", wintypes.DWORD), ("to", wintypes.RECT), ("of", wintypes.RECT),
                ("opacity", ctypes.c_ubyte), ("visible", wintypes.BOOL), ("inside", wintypes.BOOL)]


_dwm.DwmRegisterThumbnail.argtypes = [_HWND, _HWND, ctypes.POINTER(ctypes.c_void_p)]
_dwm.DwmUnregisterThumbnail.argtypes = [ctypes.c_void_p]
_dwm.DwmUpdateThumbnailProperties.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Properties)]
_dwm.DwmQueryThumbnailSourceSize.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.SIZE)]


class _Picture:
    """Windows shows a live picture of one window in another. PALMS itself gets nothing to
    see of it."""

    def __init__(self, picture: ctypes.c_void_p) -> None:
        self._picture, size = picture, wintypes.SIZE()
        _dwm.DwmQueryThumbnailSourceSize(picture, ctypes.byref(size))
        self.shape = min(max(size.cx / max(size.cy, 1), 0.5), 3.0)         # its width for its height

    def show(self, box: Rect) -> None:
        how = _Properties(0x1 | 0x4 | 0x8, wintypes.RECT(*box), wintypes.RECT(), 255, True, False)
        _dwm.DwmUpdateThumbnailProperties(self._picture, ctypes.byref(how))

    def close(self) -> None:
        _dwm.DwmUnregisterThumbnail(self._picture)


def picture(window: int, to: int) -> Optional[_Picture]:
    found = ctypes.c_void_p()
    return None if _dwm.DwmRegisterThumbnail(to, window, ctypes.byref(found)) else _Picture(found)


# -- the volume -------------------------------------------------------------
_ole32 = ctypes.OleDLL("ole32")                           # raises OSError when something fails
_ENUMERATOR, _ENUMERATES, _ENDPOINT = (
    ctypes.create_string_buffer(uuid.UUID(name).bytes_le, 16) for name in (
        "bcde0395-e52f-467c-8e3d-c4579291692e", "a95664d2-9614-4f35-a746-de8db63617e6",
        "5cdf2c82-841e-4546-9722-0cf74078229a"))
_ANYWHERE, _PLAYS, _MULTIMEDIA, _ONE_THREAD = 23, 0, 1, 2


def volume() -> Optional[float]:
    """Between 0 and 1, and 0 if the sound is off. None if this PC has nothing to play it on.
    Always ask this from the same thread."""
    things = []

    def call(thing: ctypes.c_void_p, number: int, *arguments) -> None:
        """The ``number``th of the functions that this thing brings along."""
        table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        kinds = [ctypes.c_void_p, *(type(a) for a in arguments)]
        ctypes.WINFUNCTYPE(ctypes.HRESULT, *kinds)(table[number])(thing, *arguments)

    def another() -> ctypes.c_void_p:
        things.append(ctypes.c_void_p())
        return things[-1]

    ctypes.windll.ole32.CoInitializeEx(None, _ONE_THREAD)          # more than once does no harm
    try:
        devices = another()
        _ole32.CoCreateInstance(_ENUMERATOR, None, _ANYWHERE, _ENUMERATES, ctypes.byref(devices))
        speaker = another()
        call(devices, 4, ctypes.c_int(_PLAYS), ctypes.c_int(_MULTIMEDIA),
             ctypes.pointer(speaker))
        endpoint = another()
        call(speaker, 3, ctypes.cast(_ENDPOINT, ctypes.c_void_p), wintypes.DWORD(_ANYWHERE),
             ctypes.c_void_p(), ctypes.pointer(endpoint))
        loud, off = ctypes.c_float(), wintypes.BOOL()
        call(endpoint, 9, ctypes.pointer(loud))
        call(endpoint, 15, ctypes.pointer(off))
        return 0.0 if off.value else loud.value
    except OSError:
        return None
    finally:
        for thing in things:
            if thing:
                table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(thing)       # done with it
