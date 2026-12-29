"""The mouse, the keys, the windows and the screens of a Linux desktop that runs on X11.

Windows are never touched themselves. PALMS asks the window manager instead, as a taskbar does
(EWMH). So a program still asks about unsaved work when its window is closed.
"""

from __future__ import annotations

import os
import select
import threading
import time
from typing import Callable, Dict, List, Optional, Sequence, Set

from Xlib import X, display, error
from Xlib.ext import randr, xtest                         # noqa: F401 - Xlib looks for them
from Xlib.protocol import event, rq

from palms.system import edid
from palms.system.kinds import (UNKNOWN_SIZE, Place, Rect, Refused, Screen, Window, believed,
                                fitted, middle)
from palms.system.session import DESKTOP, Bus, Lock, NoAnswer

PAUSE = "Ctrl+Alt+P"
_mine = threading.local()


class _X:
    """A connection to the X server."""

    def __init__(self) -> None:
        self.display = display.Display()
        self.display.set_error_handler(lambda *_: None)   # a window may be gone by now
        self.root = self.display.screen().root
        self._atoms: Dict[str, int] = {}

    def atom(self, name: str) -> int:
        if name not in self._atoms:
            self._atoms[name] = self.display.intern_atom(name)
        return self._atoms[name]

    def window(self, handle: int):
        return self.display.create_resource_object("window", handle)

    def get(self, window, name: str) -> Sequence[int]:
        """What is written on a window under this name: numbers, or none."""
        try:
            found = window.get_full_property(self.atom(name), X.AnyPropertyType)
        except error.XError:
            return ()
        return found.value if found is not None else ()

    def ask(self, what: str, handle: int, *more: int) -> None:
        """Ask the window manager to do something with a window."""
        data = [n & 0xFFFFFFFF for n in (*more, 0, 0, 0, 0, 0)[:5]]
        self.root.send_event(
            event.ClientMessage(window=handle, client_type=self.atom(what), data=(32, data)),
            event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
        self.display.flush()


def _x() -> _X:
    """The connection of this thread. With one for all, they would have to wait for each other."""
    if not hasattr(_mine, "x"):
        _mine.x = _X()
    return _mine.x


# -- the mouse and the keys -------------------------------------------------
_BUTTONS = {"left": 1, "middle": 2, "right": 3}
_FORWARDS, _BACKWARDS, _LEFT, _RIGHT = 4, 5, 6, 7         # to X, turning the wheel is a button too
_KEYS = {"apps": 0xFFE9, "tab": 0xFF09, "ctrl": 0xFFE3, "super": 0xFFEB, "down": 0xFF54,
         "play": 0x1008FF14, "next": 0x1008FF17, "previous": 0x1008FF16,
         "louder": 0x1008FF13, "quieter": 0x1008FF11}
# What shows all windows, where that takes keys.
_OVERVIEW = {"gnome": ("super",), "cinnamon": ("ctrl", "apps", "down"), "pantheon": ("super", "down")}


class Cursor:
    """The real mouse, and the few keys that PALMS presses."""

    _lock: Optional[Lock] = None

    def __init__(self) -> None:
        self._turned = [0, 0]                             # not yet a whole notch: forwards, right
        if Cursor._lock is None:
            Cursor._lock = Lock()

    def where(self) -> Optional[Place]:
        """Where the cursor is. None while the screen is locked."""
        if self._lock.on:
            return None
        at = _x().root.query_pointer()
        return at.root_x, at.root_y

    @staticmethod
    def _send(kind: int, detail: int = 0, x: int = 0, y: int = 0) -> None:
        _x().display.xtest_fake_input(kind, detail, x=x, y=y)

    def place(self, x: int, y: int) -> None:
        """Put the cursor on this pixel of the desktop."""
        self._send(X.MotionNotify, 0, x, y)
        _x().display.flush()

    def button(self, name: str, down: bool) -> None:
        """Press or release the "left" (main), "right" or "middle" button."""
        self._send(X.ButtonPress if down else X.ButtonRelease, _BUTTONS[name])
        _x().display.flush()

    @staticmethod
    def twice() -> float:
        """Within how many seconds two clicks are a double-click."""
        return 0.4

    def wheel(self, forwards: int, right: int) -> None:
        """Turn the wheel, and tilt it, in 120ths of a notch. X knows only whole ones."""
        for i, (turn, one, other) in enumerate(((forwards, _FORWARDS, _BACKWARDS),
                                                (right, _RIGHT, _LEFT))):
            self._turned[i] += turn
            notches = int(self._turned[i] / 120)
            self._turned[i] -= 120 * notches
            self._notches(one if notches > 0 else other, abs(notches))
        _x().display.flush()

    def _notches(self, button: int, many: int) -> None:
        for _ in range(many):
            self._send(X.ButtonPress, button)
            self._send(X.ButtonRelease, button)

    def zoom(self, forwards: int) -> None:
        """Turn the wheel with the Ctrl key held down: nearly every program zooms then."""
        self.key("ctrl", True)
        self._notches(_FORWARDS if forwards > 0 else _BACKWARDS, round(abs(forwards) / 120))
        self.key("ctrl", False)

    def key(self, name: str, down: bool) -> None:
        """Press or release a key: see :mod:`palms.keys`. "apps" is the one that keeps the row
        of apps open."""
        code = _x().display.keysym_to_keycode(_KEYS[name])
        if code:                                          # else this keyboard has none
            self._send(X.KeyPress if down else X.KeyRelease, code)
        _x().display.flush()

    def overview(self) -> bool:
        """All windows at a glance. Again: back. False if this desktop has nothing like that."""
        if DESKTOP == "kde":
            try:
                Bus().ask("org.kde.kglobalaccel", "/component/kwin",
                          "org.kde.kglobalaccel.Component.invokeShortcut", "s", "Overview")
            except NoAnswer:
                return False
            return True
        keys = _OVERVIEW.get(DESKTOP, ())
        for down, row in ((True, keys), (False, keys[::-1])):
            for name in row:
                self.key(name, down)
        return bool(keys)

    @staticmethod
    def follows() -> bool:
        """Whether a page goes the way the fingers go, or the other way."""
        from palms.system.linux import pages_follow

        return pages_follow()


class PauseKey:
    NAME = PAUSE

    def __init__(self, pressed: Callable[[], None]) -> None:
        """``pressed`` is called from a thread of its own."""
        self._pressed, self._ready = pressed, threading.Event()
        self._ended = threading.Event()
        self.works = False                                # another program can have it already
        self._thread = threading.Thread(target=self._listen, name="pause key", daemon=True)

    def start(self) -> "PauseKey":
        self._thread.start()
        self._ready.wait(2.0)
        return self

    def stop(self) -> None:
        self._ended.set()
        self._thread.join(timeout=1.0)

    def _listen(self) -> None:
        x = _x()
        code, refused = x.display.keysym_to_keycode(ord("p")), error.CatchError(error.BadAccess)
        # To X, it is another key while Caps Lock (2) or Num Lock (16) is on.
        for also in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):
            x.root.grab_key(code, X.ControlMask | X.Mod1Mask | also, True, X.GrabModeAsync,
                            X.GrabModeAsync, onerror=refused)
        x.display.sync()
        self.works = refused.get_error() is None
        self._ready.set()
        released = None
        while not self._ended.is_set():
            if not x.display.pending_events():
                select.select([x.display.fileno()], [], [], 0.2)
                continue
            now = x.display.next_event()
            if now.type == X.KeyRelease:
                released = now.time
            elif now.type == X.KeyPress and now.time != released:      # else it is held down
                self._pressed()
        x.display.close()


# -- the screens ------------------------------------------------------------
def _monitors():
    return _x().root.xrandr_get_monitors().monitors


def screens() -> List[Screen]:
    """Every active screen, as the X server knows it."""
    x, found = _x(), []
    outputs = _outputs(x)
    for m in _monitors():
        device = x.display.get_atom_name(m.name)
        rect = m.x, m.y, m.x + m.width_in_pixels, m.y + m.height_in_pixels
        told = outputs.get(device, b"")
        size = edid.size(told)
        if size == UNKNOWN_SIZE:
            size = believed(m.width_in_millimeters, m.height_in_millimeters)
        builtin = device.upper().startswith(("EDP", "LVDS", "DSI"))
        found.append(Screen(device, "Laptop screen" if builtin else edid.name(told) or "Screen",
                            rect, _work(x, rect), bool(m.primary), builtin,
                            edid.turned(size, m.width_in_pixels, m.height_in_pixels)))
    return found


def layout() -> List[Rect]:
    return [(m.x, m.y, m.x + m.width_in_pixels, m.y + m.height_in_pixels) for m in _monitors()]


def _outputs(x: _X) -> Dict[str, bytes]:
    """What the screen at each socket reports about itself."""
    found = {}
    try:
        known = x.root.xrandr_get_screen_resources_current()
        for output in known.outputs:
            told = x.display.xrandr_get_output_property(output, x.atom("EDID"), X.AnyPropertyType,
                                                        0, 64)
            name = x.display.xrandr_get_output_info(output, known.config_timestamp).name
            found[name] = bytes(told.value)
    except (error.XError, rq.BadDataError):
        pass
    return found


def _work(x: _X, rect: Rect) -> Rect:
    """The part of a screen that panels leave free."""
    here = (x.get(x.root, "_NET_CURRENT_DESKTOP") or (0,))[0]
    told = x.get(x.root, f"_GTK_WORKAREAS_D{here}")       # not every desktop says it like this
    for left, top, wide, high in zip(*[iter(told)] * 4):
        if rect[0] <= left < rect[2] and rect[1] <= top < rect[3]:
            return left, top, left + wide, top + high
    left, top, right, bottom = rect
    whole = x.root.get_geometry()
    for handle in x.get(x.root, "_NET_CLIENT_LIST"):
        takes = x.get(x.window(handle), "_NET_WM_STRUT_PARTIAL")
        if len(takes) < 12:
            continue
        # How much it takes of the edges of all screens together, and from where to where.
        for much, edge, a, b in zip(takes[:4], ("left", "right", "top", "bottom"), takes[4::2],
                                    takes[5::2]):
            low, high = (rect[1], rect[3]) if edge in ("left", "right") else (rect[0], rect[2])
            if not much or b < low or a >= high:
                continue
            if edge == "left" and much < rect[2]:
                left = max(left, much)
            elif edge == "top" and much < rect[3]:
                top = max(top, much)
            elif edge == "right" and whole.width - much > rect[0]:
                right = min(right, whole.width - much)
            elif edge == "bottom" and whole.height - much > rect[1]:
                bottom = min(bottom, whole.height - much)
    return left, top, right, bottom


# -- the windows of other programs ------------------------------------------
# Panels, menus and the like are windows too, but nobody means them.
_OTHERS = ("DESKTOP", "DOCK", "TOOLBAR", "MENU", "SPLASH", "DROPDOWN_MENU", "POPUP_MENU", "TOOLTIP",
           "NOTIFICATION", "COMBO", "DND")
_LARGE = "FULLSCREEN", "MAXIMIZED_VERT", "MAXIMIZED_HORZ"
_REMOVE, _ADD, _FROM_A_TASKBAR = 0, 1, 2
_AS_IT_IS, _ICON = 10, 3                                  # StaticGravity, IconicState


class Desk:
    """The windows of other programs. What cannot be done raises :class:`Refused`."""

    # -- looking ------------------------------------------------------------
    def stack(self) -> List[Window]:
        """Those on the screens now that people know as windows, front to back."""
        x, found = _x(), []
        active = (x.get(x.root, "_NET_ACTIVE_WINDOW") or (0,))[0]
        here = (x.get(x.root, "_NET_CURRENT_DESKTOP") or (0,))[0]
        for handle in reversed(x.get(x.root, "_NET_CLIENT_LIST_STACKING") or
                               x.get(x.root, "_NET_CLIENT_LIST")):
            window = x.window(handle)
            on, states = (x.get(window, "_NET_WM_DESKTOP") or (here,))[0], self._states(handle)
            if on not in (here, 0xFFFFFFFF) or states & {"HIDDEN", "SKIP_TASKBAR"}:
                continue
            kinds, title, box = x.get(window, "_NET_WM_WINDOW_TYPE"), _title(handle), self.where(handle)
            if not title or box is None or \
                    set(kinds) & {x.atom(f"_NET_WM_WINDOW_TYPE_{name}") for name in _OTHERS}:
                continue
            found.append(Window(handle, _process(handle), title, box, "ABOVE" in states,
                                handle == active))
        return found

    @staticmethod
    def _states(handle: int) -> Set[str]:
        x = _x()
        found = set(x.get(x.window(handle), "_NET_WM_STATE"))
        return {name for name in (*_LARGE, "HIDDEN", "ABOVE", "MODAL", "SKIP_TASKBAR")
                if x.atom(f"_NET_WM_STATE_{name}") in found}

    @staticmethod
    def _inside(handle: int) -> Optional[Rect]:
        """Where it is, without the frame that the window manager puts around it."""
        x = _x()
        window = x.window(handle)
        try:
            if window.get_attributes().map_state != X.IsViewable:
                return None
            size, at = window.get_geometry(), x.root.translate_coords(window, 0, 0)
        except error.XError:
            return None
        return at.x, at.y, at.x + size.width, at.y + size.height

    def where(self, handle: int) -> Optional[Rect]:
        """Where a window is seen. None if it is not: closed or minimised."""
        x, inside = _x(), self._inside(handle)
        if inside is None:
            return None
        window = x.window(handle)
        # A frame around it, or a shadow that the program itself draws as part of it.
        frame, shadow = x.get(window, "_NET_FRAME_EXTENTS"), x.get(window, "_GTK_FRAME_EXTENTS")
        if len(shadow) == 4:
            frame = [-n for n in shadow]
        left, right, top, bottom = frame if len(frame) == 4 else (0, 0, 0, 0)
        return inside[0] - left, inside[1] - top, inside[2] + right, inside[3] + bottom

    def there(self, window: Window) -> bool:
        """Whether this one is still open."""
        try:
            _x().window(window.handle).get_attributes()
        except error.XError:
            return False
        return _process(window.handle) == window.process

    def hangs(self, _handle: int) -> bool:
        return False                                      # nobody here can tell

    def barred(self, _at: Optional[Place]) -> Optional[Window]:
        return None                                       # all windows let PALMS use them

    # -- doing --------------------------------------------------------------
    @staticmethod
    def _may(handle: int, what: str) -> bool:
        """Whether the window manager would do that with this window."""
        x = _x()
        allowed = x.get(x.window(handle), "_NET_WM_ALLOWED_ACTIONS")
        return not allowed or x.atom(f"_NET_WM_ACTION_{what}") in allowed

    def close(self, handle: int) -> Optional[str]:
        """Press its X. Returns what there is to say if it is still open then."""
        x = _x()
        for other in x.get(x.root, "_NET_CLIENT_LIST"):
            if handle in x.get(x.window(other), "WM_TRANSIENT_FOR") and "MODAL" in self._states(other):
                raise Refused("{} is waiting for an answer in another window first.")
        if str(handle) == os.environ.get("WINDOWID"):
            raise Refused("That is the window PALMS runs in, so it stays open. "
                          "Close it with its X to end PALMS.")
        x.ask("_NET_CLOSE_WINDOW", handle, X.CurrentTime, _FROM_A_TASKBAR)
        for _ in range(20):
            time.sleep(0.05)
            if self._inside(handle) is None:
                return None
        return "{} is still open. Perhaps it asks about unsaved work."

    def maximise(self, handle: int) -> None:
        if not self._may(handle, "MAXIMIZE_VERT"):
            raise Refused("{} has only one size.")
        self._change(handle, _ADD, "MAXIMIZED_VERT", "MAXIMIZED_HORZ")
        self.to_front(handle)

    def minimise(self, handle: int) -> None:
        if not self._may(handle, "MINIMIZE"):
            raise Refused("{} cannot be minimised.")
        _x().ask("WM_CHANGE_STATE", handle, _ICON)

    @staticmethod
    def _change(handle: int, how: int, *states: str) -> None:
        x = _x()
        names = [x.atom(f"_NET_WM_STATE_{name}") for name in states]
        for i in range(0, len(names), 2):                 # two at once, not more
            x.ask("_NET_WM_STATE", handle, how, *(names[i:i + 2] + [0])[:2], _FROM_A_TASKBAR)

    def carry(self, handle: int, screens: Sequence[Screen], to: Screen) -> None:
        """Move it to the same part of another screen."""
        large = [name for name in _LARGE if name in self._states(handle)]
        if large:
            self._change(handle, _REMOVE, *large)
        seen = self._settled(handle)
        here = next((s for s in screens if s.contains(*middle(seen))), to)
        self._place(handle, fitted(seen, here.work, to.work))
        if large:
            self._change(handle, _ADD, *large)
        self.to_front(handle)

    def _settled(self, handle: int) -> Rect:
        """Where it is seen, as soon as it stays there: the window manager takes a moment."""
        end, last, since = time.monotonic() + 0.6, None, 0.0
        while True:
            seen, now = self.where(handle), time.monotonic()
            if seen is None:
                raise Refused("{} is gone already.")
            if seen != last:
                last, since = seen, now
            elif now - since > 0.08 or now > end:
                return seen
            time.sleep(0.01)

    def _place(self, handle: int, place: Rect) -> None:
        """Put its edges where ``place`` says, as they are seen."""
        x, seen, inside = _x(), self._settled(handle), self._inside(handle) or place
        ask = [p + i - s for p, i, s in zip(place, inside, seen)]
        for _ in range(3):                                # what is off then is put right
            left, top, right, bottom = ask
            size = (right - left, bottom - top) if self._may(handle, "RESIZE") else (0, 0)
            which = 0xF00 if any(size) else 0x300
            x.ask("_NET_MOVERESIZE_WINDOW", handle, _AS_IT_IS | which | _FROM_A_TASKBAR << 12,
                  left, top, *size)
            off = [p - s for p, s in zip(place, self._settled(handle))]
            if not any(off[:2] if not any(size) else off):
                return
            ask = [a + o for a, o in zip(ask, off)]

    @staticmethod
    def to_front(handle: int) -> None:
        """Make it the active window."""
        _x().ask("_NET_ACTIVE_WINDOW", handle, _FROM_A_TASKBAR, X.CurrentTime)


def _title(handle: int) -> str:
    x = _x()
    window = x.window(handle)
    text = bytes(x.get(window, "_NET_WM_NAME")).decode("utf-8", "replace") or \
        bytes(x.get(window, "WM_NAME")).decode("latin1")
    return " ".join(text.split())


def _process(handle: int) -> int:
    x = _x()
    return (x.get(x.window(handle), "_NET_WM_PID") or (0,))[0]


# -- the display ------------------------------------------------------------
def missing() -> str:
    try:
        _x()
    except error.DisplayError as problem:
        return f"The desktop does not let PALMS in: {problem}"
    return ""


def sees_through() -> bool:
    """Whether this desktop can show windows that are seen through."""
    x = _x()
    return bool(x.display.get_selection_owner(x.atom("_NET_WM_CM_S0")))


def come_forward(widget) -> None:
    Desk.to_front(int(widget.winId()))
