"""PALMS on a Mac.

The mouse and the keys are sent as events, and windows are reached by way of Accessibility,
which macOS lets a program use only if its owner allows it. All places are in points, for
macOS as for Qt: a sharp screen has two pixels in each.
"""

from __future__ import annotations

import ctypes
import math
import os
import shlex
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import AppKit
import ApplicationServices as AX
import objc
import Quartz

from palms.system.avfoundation import Controls, open_camera
from palms.system import edid
from palms.system.kinds import (Place, Rect, Refused, Screen, Window, believed, fitted, middle)
from palms.system.unix import alone, apart, beep, shelter, when_closed

__all__ = ["NAME", "FONT", "PAUSE", "BARRED", "NO_CAMERA", "prepare", "introduce", "missing",
           "put_in_menu", "take_out_of_menu", "alone", "when_closed", "full_speed", "shelter",
           "apart", "screens", "layout", "Cursor", "Desk",
           "PauseKey", "volume", "light_panel", "beep", "sees_through", "float_above",
           "cover", "come_forward", "picture", "open_camera", "Controls"]

NAME, FONT, PAUSE = "macOS", "Helvetica Neue", "Control+Option+P"
BARRED = "macOS does not let PALMS use {}."
NO_CAMERA = ("Is it connected, is another app using it, or may this terminal not use it? See System "
             "Settings, Privacy & Security, Camera.")


# -- PALMS as a program -----------------------------------------------------
def prepare() -> None:
    """Else Qt gets in front when it starts, and whenever the display does, and the window that is
    in use loses the keyboard. (Places need no care here: Qt and macOS count alike.)"""
    os.environ["QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM"] = "1"
    os.environ["QT_MAC_SET_RAISE_PROCESS"] = "0"


def introduce(_qt) -> None:
    """It has an icon by the clock, so it needs none in the Dock."""
    AppKit.NSApplication.sharedApplication().setActivationPolicy_(
        AppKit.NSApplicationActivationPolicyAccessory)


_ALLOW = """macOS asks its owner first before a program may {what}.

    Open System Settings, Privacy & Security, {where}, and switch on the program that this
    window belongs to, such as Terminal. {then}
"""


def missing() -> str:
    """Asks for what PALMS has to be allowed, and waits for it. What is still missing, or ""."""
    trouble = _camera_allowed()
    if trouble or AX.AXIsProcessTrusted():
        return trouble
    AX.AXIsProcessTrustedWithOptions({AX.kAXTrustedCheckOptionPrompt: True})
    print(_ALLOW.format(what="move the cursor and the windows", where="Accessibility",
                        then="PALMS goes on by itself then."), flush=True)
    while not AX.AXIsProcessTrusted():
        time.sleep(0.5)
    return ""


def _camera_allowed() -> str:
    """Every program has to be allowed to use the camera, once. "" if this one is, or may ask."""
    framework: Dict[str, Any] = {}
    objc.loadBundle("AVFoundation", framework,
                    "/System/Library/Frameworks/AVFoundation.framework")
    objc.registerMetaDataForSelector(
        b"AVCaptureDevice", b"requestAccessForMediaType:completionHandler:",
        {"arguments": {3: {"callable": {"retval": {"type": b"v"}, "arguments": {
            0: {"type": b"^v"}, 1: {"type": b"Z"}}}}}})
    device, video = framework["AVCaptureDevice"], "vide"
    answered = threading.Event()
    asked_not_yet, allowed = 0, 3
    if device.authorizationStatusForMediaType_(video) == asked_not_yet:
        print("macOS asks whether this window may use the camera. PALMS needs that.", flush=True)
        device.requestAccessForMediaType_completionHandler_(video, lambda _yes: answered.set())
        answered.wait(120.0)
    if device.authorizationStatusForMediaType_(video) == allowed:
        return ""
    return _ALLOW.format(what="use the camera", where="Camera", then="Then start PALMS again.")


_APP = Path.home() / "Applications" / "PALMS.app"
_ITS_LIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
    <key>CFBundleName</key><string>PALMS</string>
    <key>CFBundleIdentifier</key><string>io.github.suyash2906.palms</string>
    <key>CFBundleExecutable</key><string>PALMS</string>
    <key>CFBundleIconFile</key><string>PALMS</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>LSUIElement</key><true/>
</dict></plist>
"""


def put_in_menu(folder: Path) -> str:
    """So that PALMS can be started like any other app: from Launchpad and Spotlight. It opens a
    Terminal window. Returns what to say about that."""
    take_out_of_menu()
    inside = _APP / "Contents"
    for part in ("MacOS", "Resources"):
        (inside / part).mkdir(parents=True)
    (inside / "Info.plist").write_text(_ITS_LIST, encoding="utf-8")
    start = inside / "MacOS" / "PALMS"
    start.write_text(f"#!/bin/sh\nexec open -a Terminal {shlex.quote(str(folder / 'PALMS.command'))}\n",
                     encoding="utf-8")
    start.chmod(0o755)
    subprocess.run(["sips", "-s", "format", "icns", str(folder / "palms.png"), "--out",
                    str(inside / "Resources" / "PALMS.icns")], capture_output=True)
    return f"PALMS is in {_APP.parent} now, and in Spotlight."


def take_out_of_menu() -> None:
    shutil.rmtree(_APP, ignore_errors=True)


_busy = []


def full_speed() -> None:
    """Ask macOS not to put this to sleep: PALMS is never in front."""
    _busy.append(AppKit.NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
        AppKit.NSActivityUserInitiatedAllowingIdleSystemSleep | AppKit.NSActivityLatencyCritical,
        "PALMS follows a hand"))


def light_panel() -> bool:
    """Whether the menu bar is light."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Light


# -- the mouse and the keys -------------------------------------------------
_SOURCE = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
# Else the real mouse would do nothing for a quarter of a second after each of these.
Quartz.CGEventSourceSetLocalEventsSuppressionInterval(_SOURCE, 0.0)
# For each button: its number, and what pressing, releasing and dragging it is called.
_BUTTONS = {
    "left": (0, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp,
             Quartz.kCGEventLeftMouseDragged),
    "right": (1, Quartz.kCGEventRightMouseDown, Quartz.kCGEventRightMouseUp,
              Quartz.kCGEventRightMouseDragged),
    "middle": (2, Quartz.kCGEventOtherMouseDown, Quartz.kCGEventOtherMouseUp,
               Quartz.kCGEventOtherMouseDragged)}
_COMMAND, _KEYS = Quartz.kCGEventFlagMaskCommand, {"apps": 55, "tab": 48}
_LARGER, _SMALLER = 69, 78                                # plus and minus, on the number pad
_MEDIA = {"play": 16, "next": 17, "previous": 18, "louder": 0, "quieter": 1}
_POINTS = 1.2                                             # 120ths of a notch for each point


class Cursor:
    """The real mouse, and the few keys that PALMS presses."""

    SAME = 5.0                                            # points: a double-click stays within them

    def __init__(self) -> None:
        self._down: Optional[str] = None                  # this button is held
        self._put = float("-inf"), (0, 0)                 # when PALMS last moved it, and to where
        self._clicks, self._last = 0, (float("-inf"), "", (0, 0))          # the last press
        self._rest = [0.0, 0.0]                           # not yet a whole point: forwards, right
        self._flags = 0                                   # keys that are held
        self._locked, self._asked = False, float("-inf")

    def where(self) -> Optional[Place]:
        """Where the cursor is. None while the screen is locked."""
        now = time.monotonic()
        if now - self._asked > 0.5:
            session = Quartz.CGSessionCopyCurrentDictionary() or {}
            self._locked, self._asked = bool(session.get("CGSSessionScreenIsLocked")), now
        if self._locked:
            return None
        at = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
        return round(at.x), round(at.y)

    def _mouse(self, kind: int, at: Place, number: int = 0, clicks: int = 0) -> None:
        event = Quartz.CGEventCreateMouseEvent(_SOURCE, kind, at, number)
        if clicks:
            Quartz.CGEventSetIntegerValueField(event, Quartz.kCGMouseEventClickState, clicks)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)

    def place(self, x: int, y: int) -> None:
        """Put the cursor on this point of the desktop."""
        self._put = time.monotonic(), (x, y)
        if self._down:
            number, _, _, drags = _BUTTONS[self._down]
            self._mouse(drags, (x, y), number, self._clicks)
        else:
            self._mouse(Quartz.kCGEventMouseMoved, (x, y))

    def button(self, name: str, down: bool) -> None:
        """Press or release the "left" (main), "right" or "middle" button."""
        # macOS takes some 10 ms to get the cursor to where it was put.
        put, at = self._put
        if time.monotonic() - put > 0.1:
            at = self.where() or at
        number, presses, releases, _ = _BUTTONS[name]
        if down:                                          # here it is PALMS that has to count
            now, (then, which, place) = time.monotonic(), self._last
            again = name == which and now - then <= self.twice() and math.dist(at, place) < self.SAME
            self._clicks, self._last = self._clicks + 1 if again else 1, (now, name, at)
        self._down = name if down else None
        self._mouse(presses if down else releases, at, number, self._clicks)

    @staticmethod
    def twice() -> float:
        """Within how many seconds two clicks are a double-click."""
        return AppKit.NSEvent.doubleClickInterval()

    def wheel(self, forwards: int, right: int) -> None:
        """Turn the wheel, and tilt it, in 120ths of a notch, as fine as a touchpad does."""
        points = []
        for i, turn in enumerate((forwards, -right)):     # to macOS, left is the positive way
            self._rest[i] += turn / _POINTS
            points.append(int(self._rest[i]))
            self._rest[i] -= points[-1]
        if any(points):
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateScrollWheelEvent(
                _SOURCE, Quartz.kCGScrollEventUnitPixel, 2, *points))

    def _press(self, code: int, down: bool, flags: int) -> None:
        event = Quartz.CGEventCreateKeyboardEvent(_SOURCE, code, down)
        Quartz.CGEventSetFlags(event, flags)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)

    def zoom(self, forwards: int) -> None:
        """Command and plus, or minus: nearly every program zooms then."""
        code = _LARGER if forwards > 0 else _SMALLER
        self._press(_KEYS["apps"], True, _COMMAND)
        for _ in range(round(abs(forwards) / 120)):
            self._press(code, True, _COMMAND)
            self._press(code, False, _COMMAND)
        self._press(_KEYS["apps"], False, 0)

    def key(self, name: str, down: bool) -> None:
        """Press or release a key: see :mod:`palms.keys`. "apps" is the one that keeps the row
        of apps open."""
        if name in _MEDIA:
            self._media(_MEDIA[name], down)
            return
        if name == "apps":
            self._flags = _COMMAND if down else 0
        self._press(_KEYS[name], down, self._flags)

    @staticmethod
    def _media(code: int, down: bool) -> None:
        """These are not keys to macOS, but events of another kind."""
        with objc.autorelease_pool():
            event = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(  # noqa: E501
                AppKit.NSEventTypeSystemDefined, (0, 0), 0xA00 if down else 0xB00, 0, 0, None, 8,
                code << 16 | (0xA if down else 0xB) << 8, -1)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event.CGEvent())

    @staticmethod
    def overview() -> bool:
        """All windows at a glance: Mission Control. Again: back."""
        subprocess.Popen(["open", "-b", "com.apple.exposelauncher"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True

    @staticmethod
    def follows() -> bool:
        """Whether a page goes the way the fingers go, or the other way: as it is set for the
        trackpad."""
        natural = AppKit.NSUserDefaults.standardUserDefaults().objectForKey_(
            "com.apple.swipescrolldirection")
        return natural is None or bool(natural)


_CARBON = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
_HEARD = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
_P, _CONTROL, _OPTION = 35, 0x1000, 0x0800


class _KIND(ctypes.Structure):
    _fields_ = [("of", ctypes.c_uint32), ("which", ctypes.c_uint32)]


class _KEYID(ctypes.Structure):
    _fields_ = [("whose", ctypes.c_uint32), ("which", ctypes.c_uint32)]


_CARBON.GetApplicationEventTarget.restype = ctypes.c_void_p
_CARBON.InstallEventHandler.argtypes = [ctypes.c_void_p, _HEARD, ctypes.c_ulong,
                                        ctypes.POINTER(_KIND), ctypes.c_void_p, ctypes.c_void_p]
_CARBON.RemoveEventHandler.argtypes = [ctypes.c_void_p]
_CARBON.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, _KEYID, ctypes.c_void_p,
                                        ctypes.c_uint32, ctypes.c_void_p]
_CARBON.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]


class PauseKey:
    NAME = "Meta+Alt+P"                                   # as Qt calls Control and Option

    def __init__(self, pressed: Callable[[], None]) -> None:
        """``pressed`` is called from Qt's thread, which this has to be started from."""
        self._heard = _HEARD(lambda *_: pressed() or 0)   # (it must not be forgotten)
        self._handler, self._key = ctypes.c_void_p(), ctypes.c_void_p()
        self.works = False                                # another program can have it already

    def start(self) -> "PauseKey":
        target, kind = _CARBON.GetApplicationEventTarget(), _KIND(int.from_bytes(b"keyb", "big"), 5)
        _CARBON.InstallEventHandler(target, self._heard, 1, ctypes.byref(kind), None,
                                    ctypes.byref(self._handler))
        self.works = not _CARBON.RegisterEventHotKey(
            _P, _CONTROL | _OPTION, _KEYID(int.from_bytes(b"PALM", "big"), 1), target, 0,
            ctypes.byref(self._key))
        return self

    def stop(self) -> None:
        if self._key:
            _CARBON.UnregisterEventHotKey(self._key)
        if self._handler:
            _CARBON.RemoveEventHandler(self._handler)
        self._key, self._handler = ctypes.c_void_p(), ctypes.c_void_p()


# -- the screens ------------------------------------------------------------
def _displays() -> List[int]:
    return list(Quartz.CGGetActiveDisplayList(32, None, None)[1])


def _rect(box) -> Rect:
    left, top = round(box.origin.x), round(box.origin.y)
    return left, top, left + round(box.size.width), top + round(box.size.height)


def screens() -> List[Screen]:
    """Every active screen, as macOS knows it."""
    found, known = [], {}
    with objc.autorelease_pool():
        for screen in AppKit.NSScreen.screens():
            known[int(screen.deviceDescription()["NSScreenNumber"])] = screen
        high = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID()).size.height
        for display in _displays():
            rect = _rect(Quartz.CGDisplayBounds(display))
            size = Quartz.CGDisplayScreenSize(display)
            size = edid.turned(believed(size.width, size.height), rect[2] - rect[0], rect[3] - rect[1])
            builtin, screen, work = bool(Quartz.CGDisplayIsBuiltin(display)), known.get(display), rect
            if screen:                                    # AppKit counts upwards, from the main one
                free = screen.visibleFrame()
                left, top = round(free.origin.x), round(high - free.origin.y - free.size.height)
                work = left, top, left + round(free.size.width), top + round(free.size.height)
            name = "Laptop screen" if builtin else str(screen.localizedName()) if screen else "Screen"
            found.append(Screen(str(display), name, rect, work,
                                bool(Quartz.CGDisplayIsMain(display)), builtin, size))
    return found


def layout() -> List[Rect]:
    return [_rect(Quartz.CGDisplayBounds(display)) for display in _displays()]


# -- the windows of other programs ------------------------------------------
_NORMAL, _HIGHEST = 0, 8                                  # layers: windows that stay above others
#                                                           lie between; the Dock and menus higher
_LEAST = 60                                               # points: nothing that people call a window
_HANGS = -25204                                           # kAXErrorCannotComplete
_WINDOW_OF = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/"
                         "ApplicationServices")._AXUIElementGetWindow
_WINDOW_OF.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]


class Desk:
    """The windows of other programs. What cannot be done raises :class:`Refused`."""

    # -- looking ------------------------------------------------------------
    @staticmethod
    def _told(which: int, handle: int = 0) -> List[Dict[str, Any]]:
        return Quartz.CGWindowListCopyWindowInfo(which, handle) or []

    @staticmethod
    def _box(told: Dict[str, Any]) -> Rect:
        box = told["kCGWindowBounds"]
        left, top = round(box["X"]), round(box["Y"])
        return left, top, left + round(box["Width"]), top + round(box["Height"])

    def stack(self) -> List[Window]:
        """Those on the screens now that people know as windows, front to back. The display of
        PALMS is not among them: for a moment, it can look like one."""
        found, mine = [], os.getpid()
        with objc.autorelease_pool():
            for told in self._told(Quartz.kCGWindowListOptionOnScreenOnly |
                                   Quartz.kCGWindowListExcludeDesktopElements):
                layer, box = told["kCGWindowLayer"], self._box(told)
                if not _NORMAL <= layer <= _HIGHEST or not told.get("kCGWindowAlpha", 1) or \
                        min(box[2] - box[0], box[3] - box[1]) < _LEAST or \
                        told["kCGWindowOwnerPID"] == mine:
                    continue
                # macOS tells the title only to programs that may record the screen.
                title = str(told.get("kCGWindowName") or told.get("kCGWindowOwnerName") or "")
                if title:
                    found.append(Window(
                        int(told["kCGWindowNumber"]), int(told["kCGWindowOwnerPID"]),
                        " ".join(title.split()), box, layer != _NORMAL,
                        not any(not w.floats for w in found) and layer == _NORMAL))
        return found

    def _about(self, handle: int) -> Optional[Dict[str, Any]]:
        return next(iter(self._told(Quartz.kCGWindowListOptionIncludingWindow, handle)), None)

    def where(self, handle: int) -> Optional[Rect]:
        """Where a window is seen. None if it is not: closed or minimised."""
        with objc.autorelease_pool():
            told = self._about(handle)
            return self._box(told) if told and told.get("kCGWindowIsOnscreen") else None

    def there(self, window: Window) -> bool:
        """Whether this one is still open."""
        with objc.autorelease_pool():
            told = self._about(window.handle)
            return bool(told) and int(told["kCGWindowOwnerPID"]) == window.process

    def hangs(self, handle: int) -> bool:
        with objc.autorelease_pool():
            told = self._about(handle)
            return bool(told) and AX.AXUIElementCopyAttributeValue(
                self._app(told["kCGWindowOwnerPID"]), "AXRole", None)[0] == _HANGS

    def barred(self, _at: Optional[Place]) -> Optional[Window]:
        return None                                       # who may use one, may use them all

    @staticmethod
    def _app(process: int):
        app = AX.AXUIElementCreateApplication(process)
        AX.AXUIElementSetMessagingTimeout(app, 1.5)       # seconds to wait for its answer
        return app

    @staticmethod
    def _get(element, what: str):
        """What a window or a part of it says about itself. None if it does not."""
        wrong, value = AX.AXUIElementCopyAttributeValue(element, what, None)
        return None if wrong else value

    def _window(self, handle: int) -> Tuple[Any, Any]:
        """The app that a window belongs to, and the window, for Accessibility."""
        told = self._about(handle)
        if not told:
            raise Refused("{} is gone already.")
        app = self._app(told["kCGWindowOwnerPID"])
        windows = self._get(app, "AXWindows") or ()
        for window in windows:
            number = ctypes.c_uint32()
            if not _WINDOW_OF(objc.pyobjc_id(window), ctypes.byref(number)) and \
                    number.value == handle:
                return app, window
        raise Refused("macOS does not let PALMS touch {}.")

    # -- doing --------------------------------------------------------------
    def close(self, handle: int) -> Optional[str]:
        """Press its red button. Returns what there is to say if it is still open then."""
        with objc.autorelease_pool():
            _, window = self._window(handle)
            title = str(self._get(window, "AXTitle") or "")
            if "PALMS" in title and _ours(int(self._about(handle)["kCGWindowOwnerPID"])):
                raise Refused("That is the window PALMS runs in, so it stays open. "
                              "Close it with its red button to end PALMS.")
            button = self._get(window, "AXCloseButton")
            if button is None or AX.AXUIElementPerformAction(button, "AXPress"):
                raise Refused("{} cannot be closed.")
        for _ in range(20):
            time.sleep(0.05)
            if self.where(handle) is None:
                return None
        return "{} is still open. Perhaps it asks about unsaved work."

    def maximise(self, handle: int) -> None:
        """As large as the screen allows. (macOS itself knows only full screen.)"""
        with objc.autorelease_pool():
            _, window = self._window(handle)
            if not self._may(window, "AXSize"):
                raise Refused("{} has only one size.")
            here, all_ = middle(self._seen(handle)), screens()
            screen = next((s for s in all_ if s.contains(*here)), all_[0])
            self._place(handle, window, screen.work)
        self.to_front(handle)

    def minimise(self, handle: int) -> None:
        with objc.autorelease_pool():
            _, window = self._window(handle)
            if not self._may(window, "AXMinimized") or \
                    AX.AXUIElementSetAttributeValue(window, "AXMinimized", True):
                raise Refused("{} cannot be minimised.")

    def carry(self, handle: int, screens: Sequence[Screen], to: Screen) -> None:
        """Move it to the same part of another screen."""
        with objc.autorelease_pool():
            _, window = self._window(handle)
            whole = bool(self._get(window, "AXFullScreen"))
            if whole:                                     # it is on a desktop of its own then
                AX.AXUIElementSetAttributeValue(window, "AXFullScreen", False)
                time.sleep(1.2)
            seen = self._seen(handle)
            here = next((s for s in screens if s.contains(*middle(seen))), to)
            self._place(handle, window, fitted(seen, here.work, to.work))
            if whole:
                AX.AXUIElementSetAttributeValue(window, "AXFullScreen", True)
        self.to_front(handle)

    @staticmethod
    def _may(window, what: str) -> bool:
        wrong, yes = AX.AXUIElementIsAttributeSettable(window, what, None)
        return not wrong and bool(yes)

    def _seen(self, handle: int) -> Rect:
        seen = self.where(handle)
        if seen is None:
            raise Refused("{} is gone already.")
        return seen

    def _place(self, handle: int, window, place: Rect) -> None:
        left, top, right, bottom = place
        at = AX.AXValueCreate(AX.kAXValueCGPointType, Quartz.CGPointMake(left, top))
        size = AX.AXValueCreate(AX.kAXValueCGSizeType, Quartz.CGSizeMake(right - left, bottom - top))
        # A window is not made larger than the screen it is on. So it goes there first.
        for what, value in (("AXPosition", at), ("AXSize", size), ("AXPosition", at)):
            if self._may(window, what) and AX.AXUIElementSetAttributeValue(window, what, value):
                raise Refused("macOS does not let PALMS touch {}.")

    def to_front(self, handle: int) -> None:
        """Make it the active window."""
        with objc.autorelease_pool():
            app, window = self._window(handle)
            AX.AXUIElementPerformAction(window, "AXRaise")
            AX.AXUIElementSetAttributeValue(window, "AXMain", True)
            AX.AXUIElementSetAttributeValue(app, "AXFrontmost", True)


def _ours(process: int) -> bool:
    """Whether PALMS was started from this one: a terminal, say."""
    try:
        told = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True,
                              timeout=2.0).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return False
    parent = dict(zip(map(int, told[::2]), map(int, told[1::2])))
    here, seen = parent.get(os.getpid()), set()
    while here and here not in seen:
        if here == process:
            return True
        seen.add(here)
        here = parent.get(here)
    return False


# -- the display ------------------------------------------------------------
_ABOVE_ALL = 1000                                         # NSScreenSaverWindowLevel


def sees_through() -> bool:
    return True


def _window_of(widget):
    return objc.objc_object(c_void_p=int(widget.winId())).window()


def float_above(widget) -> None:
    """Above the menu bar and the Dock, on every desktop, and also while another app is used."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    if QGuiApplication.platformName() != "cocoa":
        return                                            # a test that shows nothing on the screen
    widget.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
    window = _window_of(widget)
    window.setLevel_(_ABOVE_ALL)
    window.setAnimationBehavior_(AppKit.NSWindowAnimationBehaviorNone)      # it fades by itself
    window.setCollectionBehavior_(
        AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces |
        AppKit.NSWindowCollectionBehaviorStationary |
        AppKit.NSWindowCollectionBehaviorIgnoresCycle |
        AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary)
    window.setHidesOnDeactivate_(False)


def cover(widget) -> None:
    """Over the menu bar and the Dock too. (Full screen would get a desktop of its own.)"""
    from PySide6.QtGui import QGuiApplication

    widget.show()
    if QGuiApplication.platformName() == "cocoa":
        _window_of(widget).setLevel_(AppKit.NSPopUpMenuWindowLevel)


def come_forward(widget) -> None:
    AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    widget.raise_()
    widget.activateWindow()


def picture(_window: int, _to: int) -> None:
    return None                                           # PALMS draws some window instead


# -- the volume -------------------------------------------------------------
class _ADDRESS(ctypes.Structure):
    _fields_ = [("what", ctypes.c_uint32), ("where", ctypes.c_uint32), ("part", ctypes.c_uint32)]


_AUDIO = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
_SYSTEM = 1


def _audio(thing: int, what: bytes, where: bytes, value) -> bool:
    """Ask a sound device for something. False if it does not say."""
    address = _ADDRESS(int.from_bytes(what, "big"), int.from_bytes(where, "big"), 0)
    size = ctypes.c_uint32(ctypes.sizeof(value))
    return not _AUDIO.AudioObjectGetPropertyData(ctypes.c_uint32(thing), ctypes.byref(address), 0,
                                                 None, ctypes.byref(size), ctypes.byref(value))


def volume() -> Optional[float]:
    """Between 0 and 1, and 0 if the sound is off. None if this Mac has nothing to play it on, or
    if that has no volume of its own: a TV often has not."""
    device, loud, off = ctypes.c_uint32(), ctypes.c_float(), ctypes.c_uint32()
    if not _audio(_SYSTEM, b"dOut", b"glob", device) or \
            not _audio(device.value, b"vmvc", b"outp", loud):
        return None
    _audio(device.value, b"mute", b"outp", off)
    return 0.0 if off.value else min(max(loud.value, 0.0), 1.0)
