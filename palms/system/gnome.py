"""The mouse, the keys, the windows and the screens of GNOME on Wayland.

No ordinary program may touch them there. So PALMS brings a small extension of GNOME along, which
may, and which answers nobody else: see gnome-extension/extension.js. GNOME has to load it once,
and does so when its owner logs in the next time.
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from palms.config import ROOT
from palms.system import edid, shell
from palms.system.kinds import UNKNOWN_SIZE, Place, Rect, Screen, believed
from palms.system.session import Bus, NoAnswer
from palms.system.shell import PAUSE, exact, here, measure                    # noqa: F401
from palms.system.x11 import come_forward, sees_through                       # noqa: F401

_WHO, _WHERE, _WHAT = "org.palms.Desktop", "/org/palms/Desktop", "org.palms.Desktop.Ask"
_mine = threading.local()


def _ask(what: str, *values: Any) -> Any:
    """Ask the extension for something. Raises :class:`NoAnswer`, also while the screen is
    locked. Each thread has a connection of its own."""
    if not hasattr(_mine, "bus"):
        _mine.bus = Bus()
    try:
        return json.loads(_mine.bus.ask(_WHO, _WHERE, _WHAT, "ss", what, json.dumps(values))[0])
    except NoAnswer as problem:
        if "NoReply" in str(problem) or "Broken" in str(problem):
            del _mine.bus
        raise


def _try(what: str, *values: Any) -> None:
    """The same, for what does not matter while nobody can see it."""
    try:
        _ask(what, *values)
    except NoAnswer:
        pass


# -- the extension ----------------------------------------------------------
_ITS_FILES = Path(__file__).parent / "gnome-extension"
_ABOUT = json.loads((_ITS_FILES / "metadata.json").read_text(encoding="utf-8"))
_UUID = _ABOUT["uuid"]
_LOG_IN = """PALMS has put a small extension into GNOME. On Wayland only such an extension may move the cursor
and the windows. GNOME loads it when you log in:

    Log out, log in again, and start PALMS once more. That is needed only this once.
"""
_SWITCHED_OFF = """GNOME does not load extensions right now, but PALMS needs one of its own to move the cursor.
Switch them on with this, then log out, log in again, and start PALMS:

    gsettings set org.gnome.shell disable-user-extensions false
"""


def missing() -> str:
    """What its owner has to do first, or ""."""
    if _answers():
        return ""
    install()
    if _answers():
        return ""                                         # PALMS only lies in another folder now
    off = _setting("get", "disable-user-extensions") == "true"
    return _SWITCHED_OFF if off else _LOG_IN


def _answers() -> bool:
    try:
        return _ask("hello") == _ABOUT["version-name"]
    except NoAnswer:
        return False


def install() -> None:
    """Put the extension where GNOME looks for it, and switch it on."""
    shutil.copytree(_ITS_FILES, _place(), dirs_exist_ok=True)
    (_place() / "folder").write_text(f"{ROOT}\n", encoding="utf-8")    # who may use it
    on = _switched_on()
    if on is not None and _UUID not in on:
        _setting("set", "enabled-extensions", str([*on, _UUID]))


def remove() -> None:
    """And take it away again."""
    on = _switched_on()
    if on and _UUID in on:
        _setting("set", "enabled-extensions", str([one for one in on if one != _UUID]))
    shutil.rmtree(_place(), ignore_errors=True)


def _place() -> Path:
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return data / "gnome-shell/extensions" / _UUID


def _switched_on() -> Optional[List[str]]:
    """The extensions that GNOME loads. None if it does not say: then leave them alone."""
    try:
        return list(ast.literal_eval(_setting("get", "enabled-extensions").removeprefix("@as ")))
    except (SyntaxError, ValueError):
        return None


def _setting(*what: str) -> str:
    try:
        return subprocess.run(["gsettings", what[0], "org.gnome.shell", *what[1:]], timeout=5.0,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


# -- the mouse and the keys -------------------------------------------------
class Cursor:
    """The real mouse, and the few keys that PALMS presses."""

    def where(self) -> Optional[Place]:
        """Where the cursor is. None while the screen is locked."""
        try:
            x, y = here(_ask("where"))
        except NoAnswer:
            return None
        return x, y

    def place(self, x: int, y: int) -> None:
        """Put the cursor on this pixel of the desktop."""
        # In the middle of it: the shell cuts off what is beyond the point.
        _try("place", *exact(x, y, 0.5))

    def button(self, name: str, down: bool) -> None:
        """Press or release the "left" (main), "right" or "middle" button."""
        _try("button", name, down)

    @staticmethod
    def twice() -> float:
        """Within how many seconds two clicks are a double-click."""
        return 0.4

    def wheel(self, forwards: int, right: int) -> None:
        """Turn the wheel, and tilt it, in 120ths of a notch, as fine as a touchpad does."""
        _try("scroll", right / 12, -forwards / 12)

    def zoom(self, forwards: int) -> None:
        """Turn the wheel with the Ctrl key held down: nearly every program zooms then."""
        self.key("ctrl", True)
        self.wheel(forwards, 0)
        self.key("ctrl", False)

    def key(self, name: str, down: bool) -> None:
        """Press or release a key: see :mod:`palms.keys`. "apps" is the one that keeps the row
        of apps open."""
        _try("key", name, down)

    def overview(self) -> bool:
        """All windows at a glance. Again: back."""
        _try("overview")
        return True

    @staticmethod
    def follows() -> bool:
        """Whether a page goes the way the fingers go, or the other way."""
        from palms.system.linux import pages_follow

        return pages_follow()


class PauseKey(shell.PauseKey):
    def _begin(self) -> Bus:
        _mine.bus = Bus()
        self.works = bool(_ask("listen"))
        return _mine.bus

    def _still_there(self, _bus: Bus) -> None:
        _ask("hello")


# -- the screens ------------------------------------------------------------
def screens() -> List[Screen]:
    """Every active screen, as GNOME knows it."""
    told, about, found = _ask("screens"), _reported(), []
    measure(told["size"])
    for i, one in enumerate(told["all"]):
        rect = here(one["box"])
        socket, name, builtin, size = about.get(tuple(one["box"][:2]), (str(i), "", False, UNKNOWN_SIZE))
        size = edid.turned(size, rect[2] - rect[0], rect[3] - rect[1])
        found.append(Screen(socket, "Laptop screen" if builtin else name or "Screen", rect,
                            here(one["work"]), one["primary"], builtin, size))
    return found


def layout() -> List[Rect]:
    try:
        told = _ask("screens")
    except NoAnswer:
        return []                                         # nobody sees them now
    measure(told["size"])
    return [here(one["box"]) for one in told["all"]]


def _reported() -> Dict[Tuple[int, int], Tuple[str, str, bool, Tuple[float, float]]]:
    """What each screen says about itself, by its upper left corner: its socket, its name,
    whether it is the laptop's own, and its size in millimetres."""
    try:
        _, monitors, places, _ = Bus().ask(
            "org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig",
            "org.gnome.Mutter.DisplayConfig.GetCurrentState")
    except NoAnswer:
        return {}
    known = {}
    for (socket, *_), _, more in monitors:
        more = {key: value for key, (_, value) in more.items()}
        name = " ".join(str(more.get("display-name") or "").split())
        known[socket] = (socket, name, bool(more.get("is-builtin")),
                         believed(more.get("width-mm") or 0, more.get("height-mm") or 0))
    return {(x, y): known[there[0][0]] for x, y, _, _, _, there, _ in places if there}


class Desk(shell.Desk):
    """The windows of other programs. What cannot be done raises :class:`Refused`."""

    _ask = staticmethod(_ask)
