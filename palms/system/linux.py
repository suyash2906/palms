"""PALMS on Linux. What is the same on every desktop is here. The mouse, the keys, the windows
and the screens are reached by way of :mod:`palms.system.x11`. On Wayland ordinary programs may not
touch them, so there it takes :mod:`palms.system.gnome` or :mod:`palms.system.kde`.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from palms.system.session import DESKTOP, WAYLAND
from palms.system.unix import alone, apart, beep, shelter, when_closed
from palms.system.v4l2 import Controls, open_camera

if WAYLAND and DESKTOP == "gnome":
    from palms.system import gnome as desktop
elif WAYLAND and DESKTOP == "kde":
    from palms.system import kde as desktop
else:
    from palms.system import x11 as desktop
from_desktop = "PAUSE", "Cursor", "Desk", "PauseKey", "screens", "layout", "sees_through", "come_forward"
PAUSE, Cursor, Desk, PauseKey, screens, layout, sees_through, come_forward = (
    getattr(desktop, name) for name in from_desktop)

__all__ = ["NAME", "FONT", "BARRED", "NO_CAMERA", "prepare", "introduce", "missing",
           "put_in_menu", "take_out_of_menu", "alone",
           "when_closed", "full_speed", "shelter", "apart", "volume", "light_panel", "beep",
           "float_above", "cover", "picture", "open_camera", "Controls", *from_desktop]

NAME, FONT = "Linux", "Sans Serif"
BARRED = "This desktop does not let PALMS use {}."
NO_CAMERA = ("Is it connected, is another app using it, or are you not allowed to? On some systems "
             "that takes the group \"video\".")


def _output(*command: str, seconds: float = 2.0) -> str:
    """What a small program of the system says, or ""."""
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=seconds,
                              stdin=subprocess.DEVNULL).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


# -- PALMS as a program -----------------------------------------------------
def prepare() -> None:
    """The display is drawn by way of X11, also on Wayland, where that is Xwayland: only so can
    it lie anywhere, above everything. And in real pixels, without Qt scaling them again."""
    if os.environ.get("QT_QPA_PLATFORM") not in ("offscreen", "minimal"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"


def introduce(qt) -> None:
    """The desktop knows it by its entry in the menu then."""
    qt.setDesktopFileName("palms")


def missing() -> str:
    """What its owner has to do first, or ""."""
    if WAYLAND and DESKTOP not in ("gnome", "kde"):
        return ("This desktop runs on Wayland, which lets no program move the cursor. PALMS can do "
                "that on Wayland only with GNOME and KDE.\nLog out, and before you log in again "
                "choose the session that says X11 or Xorg, if there is one.")
    if not os.environ.get("DISPLAY"):
        return "There is no desktop here: start PALMS from a terminal window on your desktop."
    return _libraries() or desktop.missing()


# What the display is drawn with. Most desktops have it already, but not every one.
_NEEDED = ("libEGL.so.1", "libGL.so.1", "libxkbcommon-x11.so.0", "libxcb-cursor.so.0",
           "libxcb-icccm.so.4", "libxcb-image.so.0", "libxcb-keysyms.so.1", "libxcb-render-util.so.0",
           "libxcb-shape.so.0", "libxcb-xkb.so.1")
_PACKAGES = {
    "apt-get": ("install", "libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 "
                "libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-shape0 libxcb-xkb1"),
    "dnf": ("install", "libglvnd-egl libglvnd-glx libxkbcommon-x11 xcb-util-cursor xcb-util-wm "
            "xcb-util-image xcb-util-keysyms xcb-util-renderutil"),
    "pacman": ("-S --needed", "libglvnd libxkbcommon-x11 xcb-util-cursor xcb-util-wm xcb-util-image "
               "xcb-util-keysyms xcb-util-renderutil"),
    "zypper": ("install", "libEGL1 libGL1 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 "
               "libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-shape0 libxcb-xkb1")}


def _absent() -> List[str]:
    found = []
    for name in _NEEDED:
        try:
            ctypes.CDLL(name)
        except OSError:
            found.append(name)
    return found


def _libraries() -> str:
    """Offers to install what the display needs, if that is not there. What is still missing."""
    if not _absent():
        return ""
    manager = next((name for name in _PACKAGES if shutil.which(name)), None)
    if manager is None:
        return "PALMS needs these libraries for its display: " + ", ".join(_absent())
    how, which = _PACKAGES[manager]
    command = f"sudo {manager} {how} {which}"
    print(f"Your system lacks some small packages that PALMS draws its display with:\n\n    {command}\n",
          flush=True)
    if sys.stdin.isatty():
        try:
            if input("Run that now? It asks for your password. [Y/n] ").strip().lower() in ("", "y", "yes"):
                subprocess.run(command.split())
        except EOFError:
            pass
    return "" if not _absent() else "Run that line, and start PALMS again."


def _entry() -> Path:
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return data / "applications" / "palms.desktop"


def put_in_menu(folder: Path) -> str:
    """So that PALMS can be started like any other program: it opens a terminal window. Returns
    what to say about that."""
    start = str(folder / "palms.sh").translate({ord(c): f"\\\\{c}" for c in '"`$'} | {ord("%"): "%%"})
    entry = _entry()
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text("\n".join((
        "[Desktop Entry]", "Type=Application", "Name=PALMS",
        "Comment=Use this computer with your hands", f'Exec="{start}"',
        f"Icon={folder / 'palms.png'}", "Terminal=true", "Categories=Utility;Accessibility;", "")),
        encoding="utf-8")
    entry.chmod(0o755)
    return "PALMS is in the menu of your desktop now."


def take_out_of_menu() -> None:
    """Also out of the desktops themselves: it may have been used on another one than this."""
    from palms.system import gnome, kde

    _entry().unlink(missing_ok=True)
    gnome.remove()
    kde.remove()


def full_speed() -> None:
    """Linux does not slow down programs only because they are not in front."""


def light_panel() -> bool:
    """Whether the panel with the icons is light. Most are dark, whatever the windows are."""
    if DESKTOP != "kde":
        return False
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Light


@lru_cache(maxsize=1)
def pages_follow() -> bool:
    """Whether a page goes the way the fingers go, or the other way: as it is set for the
    touchpad. Asked once."""
    of = {"gnome": "org.gnome.desktop", "budgie": "org.gnome.desktop",
          "cinnamon": "org.cinnamon.desktop"}.get(DESKTOP)
    if not of or not shutil.which("gsettings"):
        return True
    return _output("gsettings", "get", f"{of}.peripherals.touchpad", "natural-scroll") != "false"


# -- the volume -------------------------------------------------------------
class _Volume:
    """wpctl (PipeWire) or pactl (PulseAudio) says how loud it is. That takes some 10 ms, and the
    display must not wait for it. So a thread asks, for as long as somebody wants to know."""

    KEPT = 0.5                           # seconds: an answer older than that is none

    def __init__(self) -> None:
        self._answer, self._until = (float("-inf"), None), 0.0
        self._thread: Optional[threading.Thread] = None

    def __call__(self) -> Optional[float]:
        now = time.monotonic()
        self._until = now + 1.0
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._ask, name="volume", daemon=True)
            self._thread.start()
        then, loud = self._answer
        return loud if now - then < self.KEPT else None

    def _ask(self) -> None:
        while time.monotonic() < self._until:
            self._answer = time.monotonic(), loudness()
            time.sleep(0.03)


def loudness() -> Optional[float]:
    """Between 0 and 1, and 0 if the sound is off. None if nothing here says so."""
    if shutil.which("wpctl"):
        words: List[str] = _output("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@").split()
        if len(words) >= 2 and words[0] == "Volume:":     # Volume: 0.45 [MUTED]
            return 0.0 if len(words) > 2 else min(float(words[1]), 1.0)
    if shutil.which("pactl"):
        off = _output("pactl", "get-sink-mute", "@DEFAULT_SINK@").endswith("yes")
        parts = [w for w in _output("pactl", "get-sink-volume", "@DEFAULT_SINK@").split()
                 if w.endswith("%")]
        if parts:
            return 0.0 if off else min(int(parts[0][:-1]) / 100, 1.0)
    return None


volume = _Volume()


# -- the display ------------------------------------------------------------
def float_above(widget) -> None:
    """The window manager has no say in these: they lie above everything."""
    from PySide6.QtCore import Qt

    widget.setWindowFlag(Qt.WindowType.X11BypassWindowManagerHint)


def cover(widget) -> None:
    """The bars of most desktops lie over everything that is not in full screen."""
    widget.showFullScreen()


def picture(_window: int, _to: int) -> None:
    return None                                           # PALMS draws some window instead
