"""The mouse, the keys, the windows and the screens of KDE Plasma 6 on Wayland.

No ordinary program may touch them there. For the windows, KWin, KDE's window manager, runs a small
script of PALMS: see kwin-script.js. For the mouse and the keys there is a way of KDE's own: see
:mod:`palms.system.fakeinput`. KDE grants that to programs whose entry in the menu asks for it, so
PALMS puts one there, which nobody sees. Nothing else is changed, and the script is gone when PALMS
ends.
"""

from __future__ import annotations

import atexit
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, List, Optional

from palms.system import edid, shell, x11
from palms.system.fakeinput import FakeInput, NotAllowed
from palms.system.kinds import UNKNOWN_SIZE, Place, Rect, Screen
from palms.system.session import Bus, Lock, NoAnswer
from palms.system.shell import PAUSE, exact, here, measure                    # noqa: F401
from palms.system.x11 import come_forward, sees_through                       # noqa: F401

_KWIN, _SCRIPTS = "org.kde.KWin", "org.kde.kwin.Scripting"


class _Script:
    """The script within KWin. It asks PALMS what there is to do, and with the next question it
    says what came of that. So one question is always open. Any thread may use this."""

    _FILE = Path(__file__).parent / "kwin-script.js"
    _IDLE = 8.0                                           # KWin waits for an answer for 25 seconds

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._bus: Optional[Bus] = None
        self._question = None
        self._used = 0.0
        self.times = 0                                    # that it was loaded

    def ask(self, what: str, *values: Any) -> Any:
        """Have it do something. Raises :class:`NoAnswer`."""
        with self._lock:
            fresh = self._question is None
            if fresh:
                self._load()
            try:
                told = self._tell(what, values)
            except NoAnswer:                              # KWin was started anew, say
                self._question = None
                if fresh:
                    raise
                self._load()
                told = self._tell(what, values)
        if "failed" in told:
            raise NoAnswer(told["failed"])
        return told.get("told")

    def _tell(self, what: str, values) -> dict:
        self._bus.answer(self._question, json.dumps([what, *values]))
        self._question = self._bus.asked("Next", 2.0)
        self._used = time.monotonic()
        return json.loads(self._question.body[0])

    def _load(self) -> None:
        if self._bus:
            self._bus.close()
        else:
            atexit.register(self.stop)
            threading.Thread(target=self._keep, name="kwin script", daemon=True).start()
        self._bus, helper = Bus(), Bus()
        file = Path(os.environ.get("XDG_RUNTIME_DIR", ".")) / f"palms-{os.getpid()}.js"
        file.write_text(self._FILE.read_text(encoding="utf-8").replace("@PALMS@", self._bus.name),
                        encoding="utf-8")
        try:
            helper.ask(_KWIN, "/Scripting", f"{_SCRIPTS}.unloadScript", "s", "palms")
            number, = helper.ask(_KWIN, "/Scripting", f"{_SCRIPTS}.loadScript", "ss", str(file), "palms")
            helper.ask(_KWIN, f"/Scripting/Script{number}", "org.kde.kwin.Script.run")
            self._question = self._bus.asked("Next", 5.0)
            self.times += 1
        finally:
            helper.close()
            file.unlink(missing_ok=True)

    def _keep(self) -> None:
        while True:
            time.sleep(2.0)
            if self._question is not None and time.monotonic() - self._used > self._IDLE:
                try:
                    self.ask("hello")
                except NoAnswer:
                    pass

    @staticmethod
    def stop() -> None:
        try:
            Bus().ask(_KWIN, "/Scripting", f"{_SCRIPTS}.unloadScript", "s", "palms")
        except NoAnswer:
            pass


_script, _input, _lock = _Script(), FakeInput(), None
_ask = _script.ask


# -- what KDE has to allow --------------------------------------------------
_REFUSED = """KDE does not let PALMS move the cursor yet. Log out, log in again, and start PALMS once more.
"""
_SILENT = """KDE's window manager does not answer PALMS. This needs Plasma 6. With an older one, log out, and
before you log in again choose the session that says X11.
"""


def _entry() -> Path:
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return data / "applications" / "palms-input.desktop"


def missing() -> str:
    """What its owner has to do first, or ""."""
    if not _may():
        _entry().parent.mkdir(parents=True, exist_ok=True)
        # KDE looks for the entry of the program that asks. That is the Python of PALMS.
        _entry().write_text("\n".join((
            "[Desktop Entry]", "Type=Application", "Name=PALMS moves the cursor", "NoDisplay=true",
            f'Exec="{os.path.realpath(sys.executable)}"',
            "X-KDE-Wayland-Interfaces=org_kde_kwin_fake_input", "")), encoding="utf-8")
        _tell_kde()
        end = time.monotonic() + 6.0                      # it looks there only now and then
        while not _may():
            if time.monotonic() > end:
                return _REFUSED
            time.sleep(0.5)
    try:
        _ask("hello")
    except NoAnswer:
        return _SILENT
    return ""


def _may() -> bool:
    try:
        FakeInput().try_out()
    except NotAllowed:
        return False
    return True


def remove() -> None:
    """Take away what PALMS put there."""
    _entry().unlink(missing_ok=True)
    _tell_kde()
    _script.stop()
    try:
        Bus().ask(_KEEPER, _AT, f"{_KEEPS}.unregister", "ss", "kwin", "PALMS")
    except NoAnswer:
        pass


def _tell_kde() -> None:
    try:
        subprocess.run(["kbuildsycoca6"], timeout=20.0, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass                                              # it finds out by itself


# -- the mouse and the keys -------------------------------------------------
_BUTTONS = {"left": 0x110, "right": 0x111, "middle": 0x112}
_KEYS = {"apps": 56, "tab": 15, "ctrl": 29, "play": 164, "next": 163, "previous": 165,
         "quieter": 114, "louder": 115}


def _do(what: str, *values: Any) -> None:
    try:
        getattr(_input, what)(*values)
    except NotAllowed:
        pass                                              # KDE is just starting anew, say


class Cursor:
    """The real mouse, and the few keys that PALMS presses."""

    def __init__(self) -> None:
        global _lock
        _lock = _lock or Lock()

    def where(self) -> Optional[Place]:
        """Where the cursor is. None while the screen is locked."""
        if _lock.on:
            return None
        try:
            x, y = here(_ask("where"))
        except NoAnswer:
            return None
        return x, y

    def place(self, x: int, y: int) -> None:
        """Put the cursor on this pixel of the desktop."""
        _do("place", *exact(x, y))

    def button(self, name: str, down: bool) -> None:
        """Press or release the "left" (main), "right" or "middle" button."""
        _do("button", _BUTTONS[name], down)

    @staticmethod
    def twice() -> float:
        """Within how many seconds two clicks are a double-click."""
        return 0.4

    def wheel(self, forwards: int, right: int) -> None:
        """Turn the wheel, and tilt it, in 120ths of a notch, as fine as a touchpad does."""
        _do("scroll", right / 12, -forwards / 12)

    def zoom(self, forwards: int) -> None:
        """Turn the wheel with the Ctrl key held down: nearly every program zooms then."""
        self.key("ctrl", True)
        self.wheel(forwards, 0)
        self.key("ctrl", False)

    def key(self, name: str, down: bool) -> None:
        """Press or release a key: see :mod:`palms.keys`. "apps" is the one that keeps the row
        of apps open."""
        _do("key", _KEYS[name], down)

    def overview(self) -> bool:
        """All windows at a glance. Again: back."""
        try:
            Bus().ask("org.kde.kglobalaccel", "/component/kwin",
                      "org.kde.kglobalaccel.Component.invokeShortcut", "s", "Overview")
        except NoAnswer:
            return False
        return True

    @staticmethod
    def follows() -> bool:
        """Whether a page goes the way the fingers go, or the other way."""
        from palms.system.linux import pages_follow

        return pages_follow()


_KEEPER, _AT, _KEEPS = "org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel"


class PauseKey(shell.PauseKey):
    def _begin(self) -> Bus:
        bus = Bus()
        _ask("listen", bus.name)
        self._times, self.works = _script.times, self._granted(bus)
        return bus

    @staticmethod
    def _granted(bus: Bus) -> bool:
        """Whether KDE gave the keys to PALMS. Another program can have them already."""
        for _ in range(10):
            try:
                keys, = bus.ask(_KEEPER, _AT, f"{_KEEPS}.shortcutKeys", "as", ["kwin", "PALMS", "", ""])
            except NoAnswer:
                return False
            if any(any(codes) for codes, in keys):
                return True
            time.sleep(0.05)
        return False

    def _still_there(self, _bus: Bus) -> None:
        if self._times != _script.times:
            raise NoAnswer("The script was loaded anew.")


# -- the screens ------------------------------------------------------------
def screens() -> List[Screen]:
    """Every active screen, as KWin knows it."""
    told, found = _ask("screens"), []
    measure(told["size"])
    sizes = {screen.device: screen.size_mm for screen in x11.screens()}
    for one in told["all"]:
        rect, size = here(one["box"]), sizes.get(one["name"], UNKNOWN_SIZE)
        size = edid.turned(size, rect[2] - rect[0], rect[3] - rect[1])
        builtin = one["name"].startswith(("eDP", "LVDS", "DSI"))
        name = " ".join(f"{one['maker']} {one['model']}".split()) or one["name"]
        found.append(Screen(one["name"], "Laptop screen" if builtin else name, rect,
                            here(one["work"]), one["primary"], builtin, size))
    return found


def layout() -> List[Rect]:
    try:
        told = _ask("screens")
    except NoAnswer:
        return []
    measure(told["size"])
    return [here(one["box"]) for one in told["all"]]


class Desk(shell.Desk):
    """The windows of other programs. What cannot be done raises :class:`Refused`."""

    _ask = staticmethod(_ask)
