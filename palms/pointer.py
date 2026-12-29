"""The cursor: hand movement in, cursor positions out, on all screens together. And the
same for a page that is scrolled.

The hand moves the cursor the way a mouse does. What counts is how far it goes,
not where it is: a slow hand moves the cursor finely, a fast one takes it across
the whole screen. That works the same at any distance from the screens, and the
hand never has to be held in one particular place.

What the camera shows is always a moment old. Between pictures the cursor runs
on, the way the hand was moving in the last one.
"""

from __future__ import annotations

import math
import threading
from collections import deque
from typing import Deque, Optional, Sequence, Tuple

import numpy as np

from palms.system.kinds import Screen


class Motion:
    """Smooths the movement of a hand, in pixels.

    The settings come from a simulated person aiming at buttons, with the shake
    and the delay of a real one.
    """

    # Pixels per metre of hand movement: for a slow hand and for a fast one, and which
    # speeds (metres a second) those are.
    FINE, FAR = 1300.0, 8500.0
    SLOW, FAST = 0.03, 0.38
    # Smoothing: how quickly a still hand is followed (Hz), and how much quicker
    # for each metre a second. A resting hand shakes by about 1 mm.
    CALM, KEEN = 1.8, 25.0
    PACE = 8.0               # Hz: how quickly a change of speed is believed
    AHEAD = 0.03             # seconds to run ahead of the last picture, besides its age
    BRAKE = 8                # how strongly that is cut back once the hand slows down
    EASE = 0.02              # seconds to glide over the small jumps between pictures
    BEGIN = 0.20             # seconds over which a hand that starts to point takes hold
    JERK = 25.0              # metres a second, each second: no pointing hand is this sudden
    SMEARED = 0.5            # metres a second: only a hand this quick can be too quick to read

    def __init__(self, speed: float = 1.0) -> None:
        self.speed = speed
        self.screen = 0
        self._lock = threading.RLock()
        self._past: Deque[Tuple[float, int, np.ndarray]] = deque(maxlen=90)
        self._put(np.zeros(2))
        self.pause()

    # -- following the hand -------------------------------------------------
    @property
    def pace(self) -> float:
        """How quick the hand is, in metres a second."""
        return float(np.linalg.norm(self._hand)) if self.moving else 0.0

    def pause(self) -> None:
        """The hand does something else, or is gone. Everything stays where it is."""
        with self._lock:
            self.moving = False
            self._v = np.zeros(2)            # pixels a second

    def start(self, t: float) -> None:
        """The hand takes hold."""
        with self._lock:
            self.moving, self._t, self._began = True, t, t
            self._behind, self._hand, self._kept = np.zeros(2), np.zeros(2), None
            self._remember(t)

    def move(self, step: Sequence[float], t: float, read: bool = True) -> bool:
        """The hand went ``step`` (metres right, up) up to the picture taken at ``t``.
        ``read``: whether its fingers were seen there, or only something like it.
        True if that took the cursor over an edge, on to another screen."""
        with self._lock:
            if not self.moving:
                self.start(t)
                return False
            step = np.array([step[0], -step[1]], np.float64)          # screens count downwards
            dt = min(max(t - self._t, 1e-3), 0.2)
            # Now and then one picture is misread and the hand seems to be elsewhere.
            # So a sudden jump is kept back, until the next picture confirms it. And a
            # hand that was at rest, but cannot be read, is most likely covered or gone.
            pace = float(np.linalg.norm(self._hand))
            sudden = np.linalg.norm(step - self._hand * dt) > self.JERK * dt * max(dt, 0.025)
            if self._kept is not None:
                step = step + self._kept
            if not read and pace < self.SMEARED or sudden and self._kept is None:
                self._kept = step
                return False
            self._kept = None
            self._t = t
            before = pace
            self._hand = self._hand + _share(self.PACE, dt) * (step / dt - self._hand)
            pace = float(np.linalg.norm(self._hand))
            # One Euro filter: ``_behind`` is how far the smooth hand is behind the real one.
            self._behind = self._behind + step
            smooth = _share(self.CALM + self.KEEN * pace, dt) * self._behind
            self._behind = self._behind - smooth
            gain = self._gain(pace) * min((t - self._began) / self.BEGIN, 1.0)
            crossed = self._go(gain * smooth, step, dt)
            # A hand that slows down is about to stop: do not shoot past that place.
            slowing = min(pace / before, 1.0) if before > 1e-6 else 1.0
            self._v = gain * slowing ** self.BRAKE * self._hand
            self._remember(t)
            return crossed

    def _gain(self, pace: float) -> float:
        f = min(max((pace - self.SLOW) / (self.FAST - self.SLOW), 0.0), 1.0)
        return (self.FINE + (self.FAR - self.FINE) * f) * self.speed

    def _go(self, by: np.ndarray, hand: np.ndarray, dt: float) -> bool:
        self._x = self._x + by
        return False

    def _keep_in(self, place: np.ndarray) -> np.ndarray:
        return place

    # -- between pictures ---------------------------------------------------
    def at(self, t: float) -> Tuple[int, int]:
        """The pixel it belongs on at ``t``."""
        with self._lock:
            goal = self._x
            if self.moving:
                run_on = min(max(t - self._t, 0.0), 0.05) + self.AHEAD
                goal = self._keep_in(self._x + self._v * run_on)
            dt, self._shown_t = max(t - self._shown_t, 0.0), t        # 0 at first: see _put
            self._shown = self._shown + (1 - math.exp(-dt / self.EASE)) * (goal - self._shown)
            return int(round(self._shown[0])), int(round(self._shown[1]))

    @property
    def place(self) -> Tuple[int, int]:
        """The pixel it ends up on when the hand stops now."""
        with self._lock:
            return int(round(self._x[0])), int(round(self._x[1]))

    def settle(self) -> Tuple[int, int]:
        """Stop gliding: be there at once. Returns the pixel."""
        with self._lock:
            self._shown = self._x
            return self.place

    def _put(self, place: np.ndarray) -> None:
        self._x = self._shown = np.array(place, np.float64)
        self._shown_t = float("inf")         # shown right there first, then it glides on

    # -- going back ---------------------------------------------------------
    def _remember(self, t: float) -> None:
        self._past.append((t, self.screen, self._x.copy()))

    def back_to(self, t: float) -> None:
        """Undo what the hand did after ``t``."""
        with self._lock:
            while len(self._past) > 1 and self._past[-1][0] > t:
                self._past.pop()
            if self._past and self._past[-1][1] == self.screen:
                self._x, self._v = self._past[-1][2].copy(), np.zeros(2)


class Pointer(Motion):
    """Where the cursor should be. Only numbers: :class:`palms.mouse.Mouse` moves the real one."""

    def __init__(self, screens: Sequence[Screen], speed: float = 1.0) -> None:
        super().__init__(speed)
        self.wall = 0.05                     # metres of pushing to get over an edge, if any do
        self.set_screens(screens)

    def set_screens(self, screens: Sequence[Screen]) -> None:
        with self._lock:
            self.screens = list(screens)
            self.screen = next((i for i, s in enumerate(self.screens) if s.primary), 0)
            # Every screen has its own place for the cursor. Look away and back,
            # and it is where it was.
            self._spots = [_middle(s) for s in self.screens]
            self._past.clear()
            self._put(self._spots[self.screen])
            self.pause()

    def pause(self) -> None:
        with self._lock:
            super().pause()
            # The edge it is pushed against: across or down, which way, and where that is.
            self._against: Optional[Tuple[int, float, float]] = None
            self._push = 0.0                 # how far, in metres of hand

    def _gain(self, pace: float) -> float:
        return super()._gain(pace) * self.screens[self.screen].height / 1080

    def _keep_in(self, place: np.ndarray) -> np.ndarray:
        return _inside(self.screens[self.screen], place)

    def _go(self, by: np.ndarray, hand: np.ndarray, dt: float) -> bool:
        """Move the cursor, stopping at the edges. One that has another screen behind
        it gives way after enough pushing."""
        here, want = self.screens[self.screen], self._x + by
        self._x = _inside(here, want)
        over = want - self._x
        if over.any():
            axis = int(np.abs(over).argmax())
            against = axis, math.copysign(1.0, over[axis]), float(self._x[axis])
            if against != self._against:                              # every edge anew
                self._against, self._push = against, 0.0
        elif self._against and \
                abs(self._x[self._against[0]] - self._against[2]) > here.height / 100:
            self._against = None                                      # it has left that edge
        if self._against is None:
            return False
        # Sliding along an edge is not pushing against it, and a push wears off.
        axis, way, edge = self._against
        self._push = max(self._push * math.exp(-dt / 1.5)
                         + way * hand[axis] - 0.5 * abs(hand[1 - axis]), 0.0)
        if self._push < self.wall:
            self._push = 0.0 if math.isinf(self.wall) else self._push
            return False
        beyond = self._x.copy()
        beyond[axis] = edge + 3 * way
        other = next((i for i, s in enumerate(self.screens) if s.contains(*beyond)), None)
        if other is None:
            return False
        self._spots[self.screen] = self._x.copy()
        self.screen, self._against, self._push = other, None, 0.0
        self._x = self._shown = beyond
        return True

    # -- places -------------------------------------------------------------
    def go(self, screen: int) -> None:
        """To another screen, to where the cursor was there last."""
        with self._lock:
            if screen != self.screen:
                self._spots[self.screen] = self._x.copy()
                self.screen, self._against, self._push = screen, None, 0.0
                self._put(self._spots[screen])

    def adopt(self, x: float, y: float) -> None:
        """The cursor is at (x, y): something other than the hand put it there."""
        with self._lock:
            index = next((i for i, s in enumerate(self.screens) if s.contains(x, y)), None)
            if index is None:
                return
            if index != self.screen:
                self._spots[self.screen], self.screen = self._x.copy(), index
            self._put(np.array([x, y]))
            self._v, self._against, self._push = np.zeros(2), None, 0.0
            self._past.clear()


class Wheel(Motion):
    """How far two fingers have moved an endless page: pixels right and down."""

    FINE, FAR = 2500.0, 9000.0
    AHEAD = 0.0              # a page that runs ahead and comes back is worse than a late one
    SETTLED = 0.10           # seconds until a hand is at rest again after its shape changed
    FREE = 0.015             # metres it can wander before anything scrolls
    FALLING, FAR_DOWN = 0.7, 0.20       # a hand this quick on its way down (m/s) may be on its
    #                                     way out: after so many metres it is

    def start(self, t: float) -> None:
        with self._lock:
            super().start(t)
            self._seen, self._way = t, np.zeros(2)       # the last picture; what is still to do
            self._along: Optional[np.ndarray] = None     # [0, 1] along the page, [1, 0] across

    @property
    def going(self) -> bool:
        """Whether the page moves with the hand by now."""
        return self.moving and self._along is not None

    def move(self, step: Sequence[float], t: float, read: bool = True) -> bool:
        """``read``: whether two fingers were seen. If not, or if the hand falls, this is
        kept back until it is clear what it was."""
        with self._lock:
            if not self.moving:
                self.start(t)
                return False
            step = np.array(step, np.float64)
            speed, self._seen = step / max(t - self._seen, 1e-3), t
            if self._along is None and t - self._began < self.SETTLED:
                return False
            self._way = self._way + step
            if not read or speed[1] < -self.FALLING:
                return False
            if self._way[1] < -self.FAR_DOWN:
                self._way = step
            if self._along is None:
                far = np.abs(self._way)
                if far.max() < self.FREE:
                    return False
                # Along the page or across it, whichever it is more. Mostly that is along.
                along = np.array([1, 0] if far[0] > 1.5 * far[1] else [0, 1])
                way = self._way * (1 - self.FREE / far.max())
                self.start(t - 1 / 30)
                self._began -= self.BEGIN
                self._along, self._way, self._seen = along, way, t
                self._hand = speed * along * (1, -1)
            step, self._way = self._way * self._along, np.zeros(2)
            return super().move(step, t)


def _middle(screen: Screen) -> np.ndarray:
    left, top, right, bottom = screen.rect
    return np.array([(left + right) / 2, (top + bottom) / 2])


def _inside(screen: Screen, place: np.ndarray) -> np.ndarray:
    left, top, right, bottom = screen.rect
    return np.clip(place, (left, top), (right - 1, bottom - 1))


def _share(cutoff: float, dt: float) -> float:
    """How much of a change to take over at once, to smooth away what is faster than ``cutoff`` Hz."""
    r = 2 * math.pi * cutoff * dt
    return r / (r + 1)
