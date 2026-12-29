"""What a pinch does: click, double-click, or hold something and carry it along.

Nothing is pressed when the fingers touch. Which finger it is, and whether this is a
click or a drag, shows a moment later: when they open again, or when the pinch is held
or carried along. Only the first finger can hold something: the other two just click.
It counts where the cursor was before the fingers began to close, because closing them
moves the hand.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Optional, Tuple

import numpy as np

from palms.mouse import Mouse
from palms.pointer import Pointer
from palms.shapes import OPENED, PINCH_CLOSE, PINCHES, Shape, Steady

BUTTONS = {Shape.PINCH: "left", Shape.PINCH_MIDDLE: "right", Shape.PINCH_RING: "middle"}
_CLICK = {"left": "Click.", "right": "Right-click.", "middle": "Middle-click."}


@dataclass
class _Pinch:
    since: float                         # when the fingers touched
    seen: float                          # the time of the last picture
    t: float                             # and of the last one that ``gone`` and ``speed`` count
    place: Tuple[int, int]               # where it counts
    again: bool                          # right after a click, in the same place
    was_open: bool                       # the hand, before
    finger: Shape
    # Whether the thumb touched this finger all the time already, before it became a pinch.
    lay_there: Callable[[Shape], bool]
    gone: np.ndarray = field(default_factory=lambda: np.zeros(2))       # metres, since it settled
    kept: np.ndarray = field(default_factory=lambda: np.zeros(2))       # not believed yet
    speed: np.ndarray = field(default_factory=lambda: np.zeros(2))      # metres a second
    button: Optional[str] = None         # pressed by it
    carried: bool = False                # the cursor goes along
    over: bool = False                   # it does nothing more


class Buttons:
    """Turns the pinches of the hand in charge into what the mouse buttons do."""

    BEFORE, AFTER = 0.20, 0.10           # seconds the hand moves before they touch, and before
    #                                      they are seen to open
    SETTLED = 0.10                       # and until it is at rest again after they touched
    HELD, CARRIED = 0.45, 0.02           # a pinch held this long (s) or carried this far (m)
    #                                      is no click but holds the button down
    SLOW = 1.4                           # seconds: with the other two fingers that is no click
    #                                      any more. The thumb of a hand at rest can lie on them,
    #                                      but for longer than the slowest right-click takes
    BRIEF = 0.08                         # seconds: fingers that only pass the thumb on their way
    #                                      to another shape touch it for less than this
    BEFORE_THAT = 0.45                   # seconds in which a finger comes from somewhere else
    UNREAD = 0.25                        # and that a pinch can be out of sight before it opens
    UNCLENCHED = 0.30                    # and this long after a fist or a thumbs-up they may do
    #                                      so because the hand opens
    AGAIN, NEAR = 0.45, 40               # a pinch this soon after a click (s), and this near to
    #                                      it (pixels on a screen 1080 high), is its second half
    AWAY = 0.04                          # metres: until then the cursor rests after a click
    LET_GO, IN_MOTION = 0.12, 0.40       # seconds open until something carried is dropped, and
    QUICK = 0.3                          # while the hand is quicker than this (m/s): then it
    #                                      often looks open for a moment
    SMEARED = 0.5                        # m/s: only a hand this quick can be too quick to read
    FALLING = 0.5                        # m/s: a hand going down like this is being lowered

    def __init__(self, pointer: Pointer, mouse: Mouse, say: Callable[[str], None]) -> None:
        self.pointer, self.mouse, self._say = pointer, mouse, say
        self._pinch: Optional[_Pinch] = None
        self._last: Optional[Tuple[float, Tuple[int, int], str]] = None      # the last click
        self._drift: Optional[np.ndarray] = None          # how far the hand went after it

    @property
    def busy(self) -> bool:
        return self._pinch is not None

    @property
    def button(self) -> str:
        """The one that this pinch is about to press, or holds down."""
        return BUTTONS[self._pinch.finger] if self._pinch and not self._pinch.over else ""

    @property
    def clicked(self) -> float:
        """When the last click was."""
        return self._last[0] if self._last else 0.0

    def pinched(self, steady: Steady, step: np.ndarray, t: float,
                read: bool) -> Optional[np.ndarray]:
        """One picture of a pinch: the hand went ``step`` metres (right, up) since the last.
        Returns how far the cursor is to go along, or None if it stays."""
        p = self._pinch
        if p is None:
            p = self._pinch = self._begin(steady, t)
        if p.button and not self.mouse.held:
            p.over = True                                 # the real mouse took over
        if p.over:
            return None
        if not p.button:
            p.finger = steady.shape
        if t - p.since > self.SETTLED:
            p.kept = p.kept + step
        pace, p.seen = np.linalg.norm(step) / max(t - p.seen, 1e-3), t
        under_way = np.linalg.norm(p.gone + p.kept) > self.CARRIED and \
            np.linalg.norm(p.speed) > 0.2                 # already before it seemed to open
        if pace > self.QUICK and (p.carried or under_way):
            steady.patience = self.IN_MOTION
        else:
            steady.patience = self.LET_GO if p.carried else OPENED
        # Fingers that look open may be opening, which moves the hand. And nothing is
        # dragged off by a resting hand that cannot be read: see Pointer.move.
        if steady.seen not in PINCHES or not read and np.linalg.norm(p.speed) < self.SMEARED:
            return None
        step, p.kept = p.kept, np.zeros(2)
        p.speed, p.gone, p.t = step / max(t - p.t, 1e-3), p.gone + step, t
        if not p.button and p.speed[1] < -self.FALLING:
            p.over = bool(p.gone[1] < -0.05)              # one picture can be misread
            return None
        if not p.button and p.finger is not Shape.PINCH:
            p.over = t - p.since > self.SLOW
            return None
        far = bool(np.linalg.norm(p.gone) > self.CARRIED)
        if not p.button and (p.again or far or t - p.since > self.HELD):
            p.button = BUTTONS[p.finger]
            p.over = not self.mouse.press(p.button)
            if p.over:
                return None
            self._say("Double-click." if p.again else f"Holding the {p.button} button.")
        if p.button and far and not p.carried:
            # From here on it goes along. What a quick hand did already is caught up with.
            p.carried = True
            self.pointer.start(p.since + self.SETTLED)
            return p.gone * (1 - self.CARRIED / np.linalg.norm(p.gone))
        return step if p.carried else None

    def _begin(self, steady: Steady, t: float) -> _Pinch:
        self.pointer.back_to(steady.since - self.BEFORE)
        self.pointer.pause()
        self._drift = None
        place, again = self.pointer.place, False
        if self._last:
            when, where, button = self._last
            height = self.pointer.screens[self.pointer.screen].height
            again = BUTTONS[steady.shape] == button == "left" and \
                steady.since - when < self.AGAIN and \
                t - when < self.mouse.real.twice() - 0.05 and \
                math.dist(place, where) < self.NEAR * height / 1080
            if again:                                     # Windows wants the very same place
                place = where
                self.pointer.adopt(*where)
        apart = {pinch: steady.apart(pinch, steady.since - self.BEFORE_THAT) for pinch in PINCHES}
        pinch = _Pinch(steady.since, t, t, place, again, steady.before is Shape.PALM, steady.shape,
                       lambda finger: apart[finger] < PINCH_CLOSE)
        closed = max(steady.last.get(shape, -math.inf) for shape in (Shape.FIST, Shape.THUMB))
        pinch.over = steady.since - closed < self.UNCLENCHED
        return pinch

    def rested(self, step: np.ndarray, t: float) -> Optional[np.ndarray]:
        """The pointing hand went ``step``. Returns how far the cursor is to go, or None if
        it stays. It does right after a click: if it moves at all before the second one,
        many programs see no double-click."""
        if self._drift is None:
            return step
        self._drift, clicked = self._drift + step, self._last[0]
        if np.linalg.norm(self._drift) > self.AWAY:
            step, self._drift = self._drift, None         # off to somewhere else: catch up
            self.pointer.start(max(clicked, t - 0.2))
        elif t - clicked > self.AGAIN:
            self._drift = None
        else:
            return None
        return step

    def opened(self, steady: Steady, t: float) -> None:
        """The fingers are apart again."""
        p, self._pinch = self._pinch, None
        steady.patience = OPENED
        if p is None or p.over:
            return
        if p.button:
            if p.carried:
                self.pointer.back_to(steady.since - self.AFTER)
            self.mouse.release()
        elif steady.since - p.since < self.BRIEF or steady.since - steady.until > self.UNREAD or \
                p.was_open and steady.seen in (Shape.FIST, Shape.THUMB):
            return                                        # it only passed by, or who knows
        elif p.finger is not Shape.PINCH and steady.since - p.since < self.HELD and \
                (p.lay_there(p.finger) or steady.apart(p.finger) < PINCH_CLOSE):
            # The thumb of a pointing hand lies on these fingers anyway. When the hand opens or
            # closes, that looks like a pinch on the way.
            return
        elif p.speed[1] < -self.FALLING or np.linalg.norm(p.gone + p.kept) > 3 * self.CARRIED:
            return                                        # the hand is on its way out, or elsewhere
        elif self.mouse.click(BUTTONS[p.finger]):
            self._say(_CLICK[BUTTONS[p.finger]])
        else:
            return
        if p.carried:
            self._last = None
        else:
            self._last, self._drift = (t, p.place, BUTTONS[p.finger]), np.zeros(2)

    def void(self, steady: Steady, t: float) -> None:
        """This pinch is no business of the mouse: the other hand pinches too."""
        if self._pinch is None:
            self._pinch = self._begin(steady, t)
        self._pinch.over = True

    def drop(self) -> None:
        """Let go of everything: the hand is gone."""
        if self._pinch and self._pinch.button:
            self.mouse.release()
        self._pinch = self._last = self._drift = None
