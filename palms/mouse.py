"""The real mouse cursor, with its buttons and its wheel. Nothing else in PALMS touches them.

Everything is sent the way a mouse sends it, so windows react as usual and the
screens do not go dark while only a hand is in use. The hand on the real mouse
always wins: as soon as that moves, PALMS lets go and steps back for a moment.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable, Deque, Optional, Tuple

from palms import system
from palms.pointer import Pointer, Wheel
from palms.system.kinds import Place


class Mouse:
    """Keeps the real cursor where the :class:`Pointer` says, while a hand is in charge.
    And whatever is under it scrolled as far as :attr:`page` says."""

    RATE = 120               # moves a second, for a smooth glide between 30 pictures
    STEP_BACK = 1.5          # seconds without PALMS after the real mouse was used
    NOTCH = 1.2              # how far to turn the wheel for a pixel: 120 is a notch, or 100 pixels
    LEAST = 10               # less than this is not worth turning it for

    def __init__(self, pointer: Pointer, real: Optional[system.Cursor] = None,
                 clock: Callable[[], float] = time.perf_counter, scroll: float = 1.0) -> None:
        self.pointer, self.real, self._clock = pointer, real or system.Cursor(), clock
        self.page = Wheel(scroll)
        self._turned: Place = (0, 0)              # how far it went: right, down, in 120ths
        self._way = 1                             # 1: it follows the hand; -1: the other way
        self.held: Optional[str] = None           # the button that a hand is holding down
        self._down: Optional[str] = None          # and the one that the system takes to be down
        self._lock = threading.Lock()
        self._on, self._stop = threading.Event(), threading.Event()
        self._ours: Deque[Tuple[float, Place]] = deque(maxlen=20)      # where PALMS put it lately
        self._aside: Optional[Place] = None       # the real mouse is in use, and was here last
        self._until = 0.0
        self._thread = threading.Thread(target=self._run, name="mouse", daemon=True)

    # -- on and off ---------------------------------------------------------
    def start(self) -> "Mouse":
        self._thread.start()
        return self

    def take(self) -> None:
        """A hand takes over, starting from where the cursor is."""
        with self._lock:
            self._aside = None
            self._way = 1 if self.real.follows() else -1
            self._go_on_from(self.real.where(), self._clock())
            self._on.set()

    def rest(self) -> None:
        """The hand is gone. Leave the cursor where it belongs, and leave it alone."""
        with self._lock:
            if self._on.is_set():
                if self._ready():
                    self._turn(self.page.settle(), 1)
                self._let_go()
                self._on.clear()

    def stop(self) -> None:
        self.rest()
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=1.0)

    @property
    def aside(self) -> bool:
        """Whether PALMS is keeping its hands off for the real mouse."""
        return self._aside is not None

    @property
    def free(self) -> bool:
        """Whether PALMS may do things now: the real mouse is at rest, and there is no lock
        screen or permission prompt."""
        return self._on.is_set() and not self.aside and self.real.where() is not None

    # -- buttons ------------------------------------------------------------
    def click(self, button: str) -> bool:
        """Press and release a button, exactly where the cursor belongs. False if that is
        not possible now, because the real mouse is in use."""
        with self._lock:
            if not self._ready():
                return False
            self.real.button(button, True)
            self.real.button(button, False)
            return True

    def press(self, button: str) -> bool:
        """The same, but keep it down until :meth:`release`."""
        with self._lock:
            if not self._ready():
                return False
            self.real.button(button, True)
            self.held = self._down = button
            return True

    def release(self) -> None:
        with self._lock:
            if self.held:
                self._ready()
                self._let_go()

    def zoom(self, notches: int) -> bool:
        """Make what is under the cursor bigger, or smaller if ``notches`` is negative."""
        with self._lock:
            if not self._ready():
                return False
            self.real.zoom(120 * notches)
            return True

    def _let_go(self) -> None:
        """Nobody takes notice while the lock screen or a permission prompt is shown. Then
        this is tried again."""
        self.held = None
        if self._down and self.real.where() is not None:
            self.real.button(self._down, False)
            self._down = None

    def _ready(self) -> bool:
        """Put the cursor exactly where it belongs, unless it is not PALMS's to move."""
        now, here = self._clock(), self.real.where()
        if not self._on.is_set() or self._aside is not None or here is None:
            return False
        if self._ours and not self._put_there(here, now):
            return False                                  # the next tick will step aside
        spot = self.pointer.settle()
        if here != spot:
            self.real.place(*spot)
            self._ours.append((now, spot))
        return True

    # -- moving -------------------------------------------------------------
    def _run(self) -> None:
        while not self._stop.is_set():
            on = self._on.wait(0.25)
            with self._lock:
                if self._on.is_set():
                    self.tick(self._clock())
                elif self._down:
                    self._let_go()
            if on:
                time.sleep(1 / self.RATE)

    def tick(self, t: float) -> None:
        here = self.real.where()
        if here is None:
            return
        if self._down and not self.held:
            self._let_go()
        if self._aside is None and self._ours and not self._put_there(here, t):
            self._aside, self._until = here, t + self.STEP_BACK
            self._let_go()
        if self._aside is not None:
            if here != self._aside:
                self._aside, self._until = here, t + self.STEP_BACK
            if t < self._until:
                return
            self._aside = None
            self._go_on_from(here, t)
        self._turn(self.page.at(t), self.LEAST)           # first: it is for what is under it now
        spot = self.pointer.at(t)
        if not self._ours or spot != self._ours[-1][1]:
            self.real.place(*spot)
            self._ours.append((t, spot))

    def _turn(self, page: Place, least: int) -> None:
        """Turn the wheel until the page is there."""
        goal = round(self.NOTCH * page[0]), round(self.NOTCH * page[1])
        right, down = goal[0] - self._turned[0], goal[1] - self._turned[1]
        if max(abs(right), abs(down)) >= least:
            # Forwards takes a page down, and tilting it right takes a page left.
            self.real.wheel(self._way * down, -self._way * right)
            self._turned = goal

    def _go_on_from(self, here: Optional[Place], t: float) -> None:
        self._ours.clear()
        right, down = self.page.settle()                  # nothing of before is made up for
        self._turned = round(self.NOTCH * right), round(self.NOTCH * down)
        if here is not None:
            self.pointer.adopt(*here)
            self._ours.append((t, here))

    def _put_there(self, here: Place, t: float) -> bool:
        """Whether PALMS itself put the cursor ``here``. The system can be a few moves behind."""
        last = self._ours[-1]
        return any(abs(here[0] - x) <= 2 and abs(here[1] - y) <= 2
                   for s, (x, y) in self._ours if t - s < 0.15 or (s, (x, y)) == last)
