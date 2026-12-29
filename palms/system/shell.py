"""What GNOME and KDE have in common on Wayland. No ordinary program may touch the windows there.
So a small part of PALMS runs within the desktop itself, where it may, and does what PALMS asks for:
an extension of GNOME (:mod:`palms.system.gnome`), a script of KDE (:mod:`palms.system.kde`).

The desktop counts places in its own way, and Xwayland, by way of which PALMS draws its display,
in another where a screen is scaled. PALMS uses those of Xwayland, as on any other desktop.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from palms.system import x11
from palms.system.kinds import Place, Rect, Refused, Screen, Window, fitted, middle
from palms.system.session import Bus, NoAnswer

PAUSE = "Ctrl+Alt+P"


# -- places -----------------------------------------------------------------
_scale = 1.0                                              # of Xwayland's, for each of the desktop's


def measure(size: Sequence[float]) -> None:
    """``size``: of all screens together, as the desktop counts."""
    global _scale
    _scale = x11._x().root.get_geometry().width / max(size[0], 1)


def here(box: Sequence[float]) -> Rect:
    """A place of the desktop as PALMS counts."""
    return tuple(round(n * _scale) for n in box)


def there(*place: float) -> List[int]:
    """And the other way round."""
    return [round(n / _scale) for n in place]


def exact(x: int, y: int, more: float = 0.0) -> Sequence[float]:
    """This pixel, as the desktop counts. ``more``: that much of a pixel further on."""
    return (x + more) / _scale, (y + more) / _scale


# -- the pause key ----------------------------------------------------------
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
        self._ready.wait(3.0)
        return self

    def stop(self) -> None:
        self._ended.set()
        self._thread.join(timeout=1.0)

    def _begin(self) -> Bus:
        """Has the desktop tell this connection when the keys are pressed. Sets ``works``."""
        raise NotImplementedError

    def _still_there(self, bus: Bus) -> None:
        """Raises NoAnswer if it does not do that any more: the screen was locked, say."""
        raise NotImplementedError

    def _listen(self) -> None:
        while not self._ended.is_set():
            bus = None
            try:
                bus = self._begin()
                self._ready.set()
                asked = time.monotonic()
                while not self._ended.is_set():
                    if bus.hears("Pressed", 0.3):
                        self._pressed()
                    elif time.monotonic() - asked > 2.0:
                        self._still_there(bus)
                        asked = time.monotonic()
            except NoAnswer:
                self._ready.set()
                self._ended.wait(1.0)
            finally:
                if bus:
                    bus.close()


# -- the windows of other programs ------------------------------------------
class Desk:
    """The windows of other programs. What cannot be done raises :class:`Refused`."""

    @staticmethod
    def _ask(what: str, *values: Any) -> Any:
        """Ask the part within the desktop. Raises :class:`NoAnswer`."""
        raise NotImplementedError

    # -- looking ------------------------------------------------------------
    def stack(self) -> List[Window]:
        """Those on the screens now that people know as windows, front to back."""
        try:
            return [Window(w["id"], w["process"], " ".join(w["title"].split()), here(w["box"]),
                           w["above"], w["active"]) for w in self._ask("windows") if w["title"].strip()]
        except NoAnswer:
            return []

    def _about(self, handle: int) -> Dict[str, Any]:
        try:
            told = self._ask("window", handle)
        except NoAnswer:
            told = None
        if not told:
            raise Refused("{} is gone already.")
        return told

    def where(self, handle: int) -> Optional[Rect]:
        """Where a window is seen. None if it is not: closed or minimised."""
        try:
            told = self._about(handle)
        except Refused:
            return None
        return here(told["box"]) if told["seen"] else None

    def there(self, window: Window) -> bool:
        """Whether this one is still open."""
        try:
            return self._about(window.handle)["process"] == window.process
        except Refused:
            return False

    def hangs(self, _handle: int) -> bool:
        return False                                      # the desktop asks about those itself

    def barred(self, _at: Optional[Place]) -> Optional[Window]:
        return None                                       # the desktop may touch all of them

    # -- doing --------------------------------------------------------------
    def _do(self, what: str, handle: int, *values: Any) -> None:
        try:
            self._ask(what, handle, *values)
        except NoAnswer:
            raise Refused("{} is gone already.") from None

    def close(self, handle: int) -> Optional[str]:
        """Press its X. Returns what there is to say if it is still open then."""
        about = self._about(handle)
        if about["waits"]:
            raise Refused("{} is waiting for an answer in another window first.")
        if about["title"].startswith("PALMS") and about["process"] in _parents():
            raise Refused("That is the window PALMS runs in, so it stays open. "
                          "Close it with its X to end PALMS.")
        if not about["closes"]:
            raise Refused("{} cannot be closed.")
        self._do("close", handle)
        for _ in range(20):
            time.sleep(0.05)
            if self.where(handle) is None:
                return None
        return "{} is still open. Perhaps it asks about unsaved work."

    def maximise(self, handle: int) -> None:
        if not self._about(handle)["grows"]:
            raise Refused("{} has only one size.")
        self._do("large", handle, True)
        self.to_front(handle)

    def minimise(self, handle: int) -> None:
        if not self._about(handle)["hides"]:
            raise Refused("{} cannot be minimised.")
        self._do("minimise", handle)

    def carry(self, handle: int, screens: Sequence[Screen], to: Screen) -> None:
        """Move it to the same part of another screen."""
        about = self._about(handle)
        for how in ("whole", "large"):
            if about[how]:
                self._do(how, handle, False)
        seen = self._settled(handle)
        now = next((s for s in screens if s.contains(*middle(seen))), to)
        self._do("move", handle, *there(*fitted(seen, now.work, to.work)))
        self._settled(handle)
        for how in ("large", "whole"):
            if about[how]:
                self._do(how, handle, True)
        self.to_front(handle)

    def _settled(self, handle: int) -> Rect:
        """Where it is seen, as soon as it stays there: its program takes a moment."""
        end, last, since = time.monotonic() + 0.6, None, 0.0
        while True:
            seen, now = here(self._about(handle)["box"]), time.monotonic()
            if seen != last:
                last, since = seen, now
            elif now - since > 0.08 or now > end:
                return seen
            time.sleep(0.01)

    def to_front(self, handle: int) -> None:
        """Make it the active window."""
        self._do("front", handle)


def _parents() -> List[int]:
    """The programs that PALMS was started from: a terminal, say."""
    found, process = [], os.getppid()
    while process > 1:
        found.append(process)
        try:
            process = int(Path(f"/proc/{process}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return found
