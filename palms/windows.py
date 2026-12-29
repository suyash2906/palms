"""The windows of other programs: which one is on top, and moving, resizing and closing it.

It is all done the way the buttons of a window do it, see :class:`palms.system.Desk`. So a
program still asks about unsaved work, and a window without such a button is left alone.
"""

from __future__ import annotations

import queue
import threading
from typing import Callable, Optional, Sequence, Tuple

from palms import system
from palms.system.kinds import Rect, Refused, Screen, Window, middle
from palms.view import Note


class OpenWindows:
    """Finds windows, and does things to them. Doing them takes a thread of its own: a
    program that is slow to react must not hold up the hand."""

    def __init__(self, say: Callable[[str], None] = lambda _text: None, desk=None) -> None:
        self._say, self.desk = say, desk or system.Desk()
        self._jobs: queue.Queue = queue.Queue()
        threading.Thread(target=self._work, name="windows", daemon=True).start()

    # -- looking ------------------------------------------------------------
    def top(self, screen: Screen) -> Optional[Window]:
        """The active window, if it is on this screen. Otherwise the one on top there."""
        # Some always lie on top of everything, like a small video. They are not what
        # someone means who grabs a window, unless they are the active one.
        return min((w for w in self.desk.stack() if screen.contains(*middle(w.box))),
                   key=lambda w: (not w.active, w.floats), default=None)

    def barred(self, at: Optional[Tuple[int, int]]) -> Optional[Window]:
        """The active window, or the one at that place, if the system does not let PALMS use it."""
        return self.desk.barred(at)

    def where(self, handle: int) -> Optional[Rect]:
        """Where a window is seen. None if it is not: closed or minimised."""
        return self.desk.where(handle)

    # -- doing --------------------------------------------------------------
    def close(self, window: Window) -> None:
        """Press its X."""
        self._jobs.put((window, self.desk.close, "Closed {}."))

    def carry(self, window: Window, screens: Sequence[Screen], to: Screen) -> None:
        """Move it to the same part of another screen."""
        self._jobs.put((window, lambda handle: self.desk.carry(handle, list(screens), to),
                        "Put {} on " + to.name + "."))

    def maximise(self, window: Window) -> None:
        self._jobs.put((window, self.desk.maximise, "Maximised {}."))

    def minimise(self, window: Window) -> None:
        self._jobs.put((window, self.desk.minimise, "Minimised {}."))

    def finish(self, seconds: float = 1.0) -> None:
        """Wait until everything is done, but not for long."""
        done = threading.Event()
        self._jobs.put((None, lambda _handle: done.set(), ""))
        done.wait(seconds)

    def _work(self) -> None:
        while True:
            window, job, done = self._jobs.get()
            if window is None:
                job(0)
                continue
            try:
                if not self.desk.there(window):
                    raise Refused("{} is gone already.")
                if self.desk.hangs(window.handle):
                    raise Refused("{} does not react right now.")
                but = job(window.handle)
                self._say(Note(but.format(window.name)) if but else done.format(window.name))
            except Refused as why:
                self._say(Note(str(why).format(window.name)))
            except Exception as problem:                  # this thread has to go on
                self._say(Note(f"That did not work with {window.name}: {problem}"))
