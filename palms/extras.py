"""What hands can do besides the mouse and the windows: change between apps with a swipe,
zoom with two hands, and control music and volume with a thumbs-up."""

from __future__ import annotations

import math
from collections import deque
from typing import Callable, Deque, Optional, Tuple

import numpy as np

from palms.hands import Hand
from palms.keys import Keys
from palms.mouse import Mouse
from palms.shapes import OPENED, PINCHES, SURE, Shape
from palms.strokes import Path, Stroke
from palms.view import Note


class Swipes:
    """An open hand that sweeps aside goes to another app, and upwards to all windows."""

    # An arm that is just brought back is slower than this (m/s), and sets off as soon as the
    # hand is open. For a swipe it is held open for so many seconds before.
    QUICK, OPEN = 1.5, 0.25
    # A hand that quick can look like anything. What counts is that it was open until so many
    # seconds before it was off, and looks open again so soon after.
    UNTIL, AGAIN = 0.05, 0.20
    OUT = 4.0                            # seconds in which an arm that is still out there comes back

    def __init__(self, keys: Keys, say: Callable[[str], None]) -> None:
        self.keys, self._say = keys, say
        self._stroke: Optional[Tuple[Stroke, float]] = None      # it has until then to do so
        # The last swipe: when it was over, which way it went, and from where in the picture.
        self._last: Optional[Tuple[float, np.ndarray, np.ndarray]] = None

    def forget(self) -> None:
        self._stroke = None

    @staticmethod
    def _from(mine: Hand, stroke: Stroke) -> np.ndarray:
        """Where in the picture it set off."""
        return mine.place + (mine.path.at - stroke.place) * mine.scale

    def _comes_back(self, mine: Hand, stroke: Stroke) -> bool:
        """The arm often comes back only when somebody has seen what the swipe did. That can
        be as quick as the swipe itself."""
        if self._last is None:
            return False
        ended, way, place = self._last
        out = (place - self._from(mine, stroke)) / mine.scale
        return stroke.began - ended < self.OUT and stroke.way @ way < 0 and \
            out @ way > 0.5 * way @ way

    def see(self, mine: Hand, stroke: Optional[Stroke], t: float) -> None:
        """``stroke``: what the hand did just now, if it was that quick."""
        if stroke is not None:
            shape, since = mine.steady.shape_at(stroke.began - self.UNTIL)
            # Lost on the way it was quick, but nobody knows how quick. So be sure of the rest.
            quick, long = (Path.UNSEEN * self.QUICK, 2 * self.OPEN) if stroke.unseen else \
                (self.QUICK, self.OPEN)
            if shape is Shape.PALM and stroke.pace >= quick and \
                    (self.keys.switching or stroke.began - since >= long) and \
                    not self._comes_back(mine, stroke):
                self._stroke = stroke, t + self.AGAIN
        if self._stroke is None:
            return
        stroke, until = self._stroke
        if t > until or mine.steady.seen is Shape.FIST:
            self._stroke = None
            return
        if mine.seen.guessed or mine.steady.seen is not Shape.PALM:
            return
        self._stroke, self._last = None, (stroke.ended, stroke.way, self._from(mine, stroke))
        if stroke.sideways:
            self.keys.switch(t)
            self._say("To another app.")
        elif stroke.way[1] > 0:
            self._say("All windows." if self.keys.overview() else
                      Note("This desktop has nothing that shows all windows."))


class Zoom:
    """Both hands pinch: moved apart they make things bigger, moved together smaller."""

    NOTCH = 1.15                         # one step for each time they are this much further apart
    IN_MOTION = 0.30                     # seconds that a moving pinch can look open

    def __init__(self, mouse: Mouse, say: Callable[[str], None]) -> None:
        self.mouse, self._say = mouse, say
        self._began: Optional[float] = None               # how far apart they were: pixels
        self._done = 0                                    # steps so far
        self._over = False                                # one of these two pinches is lowered

    @property
    def on(self) -> bool:
        return self._began is not None and not self._over

    def see(self, mine: Hand, other: Optional[Hand]) -> bool:
        """One picture of both hands. True while they zoom, or could."""
        if other is None or mine.steady.shape not in PINCHES or \
                other.steady.shape not in PINCHES or self.mouse.held:
            self.stop(mine, other)
            return False
        self._over = self._over or mine.path.falls or other.path.falls
        if self._over or mine.seen.guessed or other.seen.guessed:
            return True
        apart = float(np.linalg.norm(mine.place - other.place))
        if self._began is None:
            self._began, self._done = max(apart, 0.05 * mine.scale), 0
            mine.steady.patience = other.steady.patience = self.IN_MOTION
        steps = math.log(max(apart, 1.0) / self._began) / math.log(self.NOTCH)
        more = math.trunc(steps - self._done)             # a whole one: it does not flutter
        if more and self.mouse.zoom(more):
            if not self._done:
                self._say("Zooming.")
            self._done += more
        return True

    def stop(self, *hands: Optional[Hand]) -> None:
        self._over = False
        if self._began is not None:
            self._began = None
            for hand in hands:
                if hand is not None:
                    hand.steady.patience = OPENED


class Thumb:
    """A thumbs-up. Taken away again it plays or pauses, leaned over it changes the volume,
    and flicked aside it goes to the next track or the one before."""

    # Seconds. Shown shorter than this it was a hand on its way to another shape, and longer
    # just a hand at rest. One that ends in a fist has to be shown for longer than the thumb
    # needs that is folded in a little late.
    SHOWN, BRIEF, FOLDED = 0.35, 4.0, 0.60
    # So much of that time it has to look like one. A hand at rest that points at the camera
    # does in every other picture, a thumb that is meant in 5 of 6 at least.
    CLEAR = 0.7
    LEAN, UPRIGHT = 32.0, 18.0           # degrees: leaned over, and back again
    # For the volume a thumb is turned at about 150 degrees a second and stays there. A flick
    # turns at 300 or more, and it is back this soon (s).
    QUICK, FLICK = 230.0, 0.85
    LASTING = 0.30                       # seconds until a thumb that was turned slowly counts,
    STAYS = 0.35, 8.0                    # and one that stays so long (s) within so much (degrees)
    UP = 0.10                            # and so long it is up before it is flicked aside
    # Everybody holds it a little differently, 10 to 40 degrees inwards as a rule. So upright
    # is how it is held once it does not turn any more, if that is not further off than this.
    STRAIGHT, TURNING = 40.0, 8.0        # degrees
    LYING = 55.0                         # and one that leans this far from the start is not up
    USED_TO = 0.7                        # seconds in which that follows small changes
    PASSING = 1.0                        # m/s: one that went aside like this was not just shown
    ASIDE = 0.12                         # metres: nor one that was found again this far aside
    SLOW, FAST = 0.20, 0.06              # seconds for each step of the volume, by how far it leans
    FAR_OVER = 60.0

    def __init__(self, keys: Keys, say: Callable[[str], None]) -> None:
        self.keys, self._say = keys, say
        self._leans: Deque[Tuple[float, float]] = deque(maxlen=20)         # (time, degrees)
        self._views: Deque[Tuple[float, bool]] = deque(maxlen=150)         # does it look like one?
        self.forget()

    def forget(self) -> None:
        self._since: Optional[float] = None               # when it was put up
        self._upright: Optional[float] = None             # how it leans when it is held upright
        self._used = False                                # it did something already
        self._rested = False
        self._over: Optional[float] = None                # leaned over since
        self._side = 0.0
        self._wait = self.LASTING                         # so long it has to stay there
        self._done = False                                # flicked, and not upright again yet
        self._next = 0.0                                  # when the volume takes its next step

    def view(self, t: float) -> str:
        """"leans" while it changes the volume, "up" if it might, else nothing."""
        return "leans" if self._next else \
            "up" if self._since is not None and t - self._since < self.BRIEF else ""

    def watch(self, mine: Hand, t: float) -> None:
        """Every picture of the hand in charge. How it holds its thumb is worth knowing from
        the first one on, before it is certain that this is a thumbs-up."""
        if not mine.seen.guessed and mine.seen.score >= SURE:
            self._views.append((t, mine.steady.seen is Shape.THUMB))
        if _held(mine):
            if self._since is None and self._leans and t - self._leans[-1][0] > self.LASTING:
                self._leans.clear()                       # those are from another time
            self._leans.append((t, _lean(mine)))

    def see(self, mine: Hand, stroke: Optional[Stroke], t: float) -> None:
        """One picture of a thumbs-up."""
        if self._since is None:
            self.forget()
            self._since = mine.steady.since
        self._rested = self._rested or mine.path.rests and mine.steady.seen is Shape.THUMB
        across, up = np.abs(mine.path.velocity())
        when, (aside, over) = mine.path.leapt
        # It may be a flick yet. Or it was one, while nobody could see the hand.
        self._used = self._used or across > max(up, self.PASSING) or \
            when > self._since and abs(aside) > max(abs(over), self.ASIDE)
        if stroke is not None and stroke.sideways and stroke.began - self._since >= self.UP:
            # The whole hand went aside. Which way is meant shows in the thumb, if it leaned
            # over: this may be the way back.
            self._skip(self._side if self._over is not None else stroke.way[0])
            return
        lean = self._leaning(t) if _held(mine) else None
        if lean is None:
            return
        if self._done:
            self._done = abs(lean) > self.UPRIGHT
        elif self._over is None:
            if abs(lean) > self.LEAN and self._clear:
                self._over, self._side = t, lean
                self._wait = self.FLICK if self._flung() else self.LASTING
        elif abs(lean) < self.UPRIGHT or lean * self._side < 0:
            if t - self._over < self.FLICK and self._wait == self.FLICK and not self._next:
                self._skip(self._side)
            self._over, self._next = None, 0.0
        elif t >= self._next and (t - self._over > self._wait or self._stays(t)):
            if not self._next:
                self._say("Louder." if lean > 0 else "Quieter.")
            self.keys.media("louder" if lean > 0 else "quieter")
            self._used = True
            self._next = max(self._next, t - 0.03) + float(np.interp(
                abs(lean), (self.LEAN, self.FAR_OVER), (self.SLOW, self.FAST)))

    @property
    def _clear(self) -> bool:
        """Whether it looked like one most of the time, up to the last time it did."""
        views = [looks for t, looks in self._views if t >= self._since]
        while views and not views[-1]:
            views.pop()
        return bool(views) and sum(views) >= self.CLEAR * len(views)

    def _leaning(self, t: float) -> Optional[float]:
        """How far it leans over, in degrees, to the user's right."""
        leans = [lean for _, lean in self._leans][-5:]
        if self._upright is None:
            middle = np.sort(leans)[1:-1]
            if len(leans) < 5 or np.ptp(middle) > self.TURNING and t - self._since < 0.6:
                return None                               # still on its way up
            middle = float(np.median(leans))
            self._used = self._used or abs(middle) > self.LYING
            self._upright = float(np.clip(middle, -self.STRAIGHT, self.STRAIGHT))
        lean = float(np.median(leans[-3:])) - self._upright          # one picture can be misread
        if self._over is None and abs(lean) < self.LEAN:
            passed = t - self._leans[-2][0]
            self._upright = float(np.clip(self._upright + lean * min(passed / self.USED_TO, 1.0),
                                          -self.STRAIGHT, self.STRAIGHT))
        return lean

    def _flung(self) -> bool:
        """Whether it turned quickly just now. It did too if nobody could see it turn."""
        leans = [x for x in self._leans if self._leans[-1][0] - x[0] < 2 * self.LASTING]
        return any(abs(b[1] - a[1]) > self.QUICK * (b[0] - a[0]) for a, b in zip(leans, leans[3:])) \
            or any(abs(b[1] - a[1]) > self.LEAN and b[0] - a[0] > 0.1
                   for a, b in zip(leans, leans[1:]))

    def _stays(self, t: float) -> bool:
        """Whether it leans the same way all the time by now."""
        long, much = self.STAYS
        leans = [lean for when, lean in self._leans if t - when <= long]
        return t - self._over > long and len(leans) > 5 and float(np.ptp(leans)) < much

    def over(self, t: float, now: Shape = Shape.POINT) -> None:
        """It is gone, and the hand looks like this ``now``. If the thumb was folded in at
        once, that was just a hand on its way to a fist."""
        if self._since is not None and self._rested and not self._used and self._clear:
            shown = t - self._since
            if (self.FOLDED if now is Shape.FIST else self.SHOWN) <= shown < self.BRIEF:
                self.keys.media("play")
                self._say(Note("Play or pause", "play"))
        self.forget()

    def _skip(self, side: float) -> None:
        self.keys.media("next" if side > 0 else "previous")
        self._say(Note("Next track", "next") if side > 0 else Note("Previous track", "previous"))
        self._used = self._done = True
        self._over, self._next = None, 0.0


def _held(hand: Hand) -> bool:
    """Whether this picture shows a thumb that is held up, not one that is moved about."""
    return hand.steady.seen is Shape.THUMB and not hand.seen.guessed and hand.path.pace() <= 0.5


def _lean(hand: Hand) -> float:
    """How far a thumb leans over to the user's right, in degrees."""
    across, down = hand.seen.px[4] - hand.seen.px[2]
    return math.degrees(math.atan2(-across, -down))
