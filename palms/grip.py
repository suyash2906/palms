"""A fist holds a window: the one on top of the screen that its owner looks at.

An open hand that closes takes hold of it. Opened again, the hand puts the window down on
the screen its owner looks at then. Thrown aside, the window is closed as soon as the hand
comes back, or a moment later if it stays there, unless a fist catches it before. Two fists
that move apart make it fill its screen, and two that come together put it away. A hand that
is lowered, or cannot be seen any more, does nothing to it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

import numpy as np

from palms.hands import Hand
from palms.screens import Look
from palms.shapes import Shape
from palms.strokes import Path, Stroke
from palms.system.kinds import Window
from palms.view import InHand, Note
from palms.windows import OpenWindows


@dataclass
class _Held:
    window: Window
    screen: int                          # the one it is on
    since: float                         # when the hand closed
    to: int                              # the screen it goes to
    looked: int                          # the one that its owner looked at in the last picture
    place: np.ndarray                    # where the hand was when ``to`` was chosen
    turned: float = float("-inf")        # when its owner last looked at another screen,
    moved: float = float("-inf")         # and when the hand last moved over to one
    open: Optional[float] = None         # the hand is open since then, but still on its way
    # While the other hand is up as well: (metres between them, how much that counts), when that
    # was, and pixels per metre.
    gaps: List[Tuple[float, float, float]] = field(default_factory=list)
    metre: float = 1.0
    both: bool = False                   # two fists have it, or had
    pull: float = 0.0                    # how far they got: at 1 it gets large, at -1 away
    done: bool = False                   # and what they wanted is done


@dataclass
class _Thrown:
    window: Window
    screen: int                          # the one it is on
    since: float
    until: float                         # then it is closed
    path: Path                           # of the hand that threw it,
    place: np.ndarray                    # where that one was then,
    way: np.ndarray                      # and how far it had flung it
    closing: bool = False                # a hand looks like a fist right now

    @property
    def side(self) -> int:
        """1: it was thrown to the right, -1: to the left."""
        return 1 if self.way[0] > 0 else -1


class Grip:
    """Turns the fist of the hand in charge into what happens to a window."""

    SOON = 0.60                          # seconds in which an open hand has to become a fist
    STILL = 0.07                         # metres that it goes meanwhile at most. A hand that sweeps
    #                                      aside can look like a fist: that one went 0.09 at least
    CAUGHT = 1.50                        # seconds in which a window thrown away can be caught
    # After a throw the hand comes back, and closes there to rest or to take the next window. That
    # is no catch, though people do so after every other throw. For a catch they close it at once,
    # out there. So the window is closed when the hand has come back by so much of its way, but not
    # before so many seconds.
    BACK, FIRST = 0.35, 0.50
    CLOSING = 0.20                       # seconds more for a hand that is becoming a fist just then
    # A throw goes this far (m), this quickly (m/s). Held and opened gently, a hand never went
    # further than 0.11 at that speed in any test, and in short throws at least 0.14.
    FAR, QUICK = 0.13, 1.0
    BEFORE, AFTER = 0.35, 0.10           # and most of it lies within these seconds of letting go
    # From nearby people throw less far. Less will do if the hand opens on its way: just then (s)
    # a gentle one rests, and never goes anywhere at this speed. And it was on its way before, not
    # only since it is open.
    JUST, SHORT, BRISK, COMING = 0.15, 0.08, 0.75, 0.05
    # Flung, a hand is often a smear all the way, and read again only half a second later. Then
    # it opened at any time since it was last read (s), perhaps at rest: so it takes more, unless
    # that was no longer than the fling itself.
    UNSEEN_FAR, UNSEEN_QUICK, UNREAD, BRIEF = 0.20, 1.2, 1.0, 0.20
    CARRIED = 0.20                       # a fist moved this far (m) towards another screen means it
    # Eyes and hand often go together. So a look at another screen counts this long (s) after the
    # hand opened, if it had held the window for so long: one that closed by chance did not.
    LATE, MEANT = 0.50, 0.60
    # Two fists: this much further apart, or nearer (m), and twice as much if they could not be
    # read there. The second one is recognised a little late, and they may be on their way by
    # then: so what counts is where they were in the last seconds, these many.
    LARGER, SMALLER, LATELY = 0.15, 0.12, 1.5
    # One of them can look open for a moment (s), just as they set off.
    DOUBT = 0.35

    def __init__(self, look: Look, windows: OpenWindows, say: Callable[[str], None]) -> None:
        self.look, self.windows, self._say = look, windows, say
        self._held: Optional[_Held] = None
        self._asked: Optional[float] = None               # the last fist that was dealt with
        self._thrown: Optional[_Thrown] = None
        self._put: Optional[_Held] = None                 # just put down on the screen it was on

    @property
    def window(self) -> Optional[Window]:
        """The one in the hand."""
        return self._held.window if self._held else None

    def view(self, at: Optional[np.ndarray]) -> Optional[InHand]:
        """What there is to see of it, with the hand ``at`` this place."""
        held, gone = self._held, self._thrown
        if held and not held.done and at is not None:
            right, up = at - held.place
            return InHand(held.window.handle, held.window.name, held.to,
                          (float(right), float(up)), held.pull)
        if gone:
            return InHand(gone.window.handle, gone.window.name, gone.screen, thrown=gone.side)
        return None

    def see(self, mine: Hand, other: Optional[Hand], t: float, free: bool = True) -> bool:
        """One picture of the hand in charge, and of the other one if that is up too.
        True as long as it has a window. Then it does nothing else.
        ``free``: whether PALMS may do anything now. If not, everything stays as it is."""
        steady = mine.steady
        if not free:
            self.forget()
            return False
        if self._put:
            self._follow(self._put, t)
        held = self._held
        if held is None:
            if steady.shape is Shape.FIST and steady.since != self._asked:
                self._asked = steady.since
                self._take(mine, t)
        elif steady.shape is Shape.THUMB and steady.since - held.since < self.SOON:
            self._held = None                             # that was going to be a thumbs-up
        elif steady.shape in (Shape.FIST, Shape.THUMB) or held.both and \
                steady.shape is not Shape.PALM and t - steady.since < self.DOUBT:
            held.open = None
            self._hold(held, mine, other, t)
        else:
            self._open(held, mine, other, t)
        if self._thrown:
            self._thrown.closing = steady.seen is Shape.FIST
            if self._is_back(self._thrown, mine, t):
                self._thrown.until = min(self._thrown.until, t)
        self.tick(t)
        return self._held is not None

    # -- taking hold --------------------------------------------------------
    def _take(self, mine: Hand, t: float) -> None:
        screen = self.look.current
        if mine.low is not None or mine.path.falls:
            return                                        # it is being lowered
        if self._thrown:
            window, screen = self._thrown.window, self._thrown.screen
            self._thrown = None
            self._say(f"Caught {window.name}.")
        elif mine.steady.since - mine.steady.last.get(Shape.PALM, float("-inf")) > self.SOON or \
                mine.path.gone(mine.steady.since - 0.1) > self.STILL:
            return                                        # it was not open before, or on its way
        else:
            window = self.windows.top(self.look.screens[screen])
            if window is None:
                self._say(Note(f"There is no window on {self.look.screens[screen].name}."))
                return
            self._say(f"Holding {window.name}.")
        self._held = _Held(window, screen, mine.steady.since, screen, self.look.current,
                           mine.path.at)

    # -- holding ------------------------------------------------------------
    def _hold(self, held: _Held, mine: Hand, other: Optional[Hand], t: float) -> None:
        if other is not None and self._pull(held, mine, other, t):
            return
        # The last word counts: a look at another screen, or a move towards one.
        way = mine.path.at - held.place
        to = self._towards(held.to, way) if np.linalg.norm(way) > self.CARRIED else None
        if to is not None:
            held.moved = t
        if held.looked != self.look.current:
            to = held.looked = self.look.current
            held.turned = t
        if to is not None:
            if to != held.to:
                self._say(f"{held.window.name} goes to {self.look.screens[to].name}.")
            held.to, held.place = to, mine.path.at

    def _pull(self, held: _Held, mine: Hand, other: Hand, t: float) -> bool:
        """Both hands are up. True if two fists have it."""
        # Only sideways: a hand that is lowered or raised gets further away as well.
        if any(hand.path.falls or hand.path.rises for hand in (mine, other)):
            held.gaps.clear()                             # (that is measured from here on)
        across = float(other.place[0] - mine.place[0])   # (the picture is not mirrored)
        if not held.gaps:
            held.metre = (mine.scale + other.scale) / 2
            # They may be there already before it is certain that the other one is a hand at
            # all. Where they were until now counts half: that hand was not read well.
            its, side = other.path.level(), 1 if across > 0 else -1
            held.gaps = [(abs(across) / held.metre + side * (
                x - mine.path.at[0] - its[when] + other.path.at[0]), 0.5, when)
                for when, x in mine.path.level().items() if when in its]
        apart = abs(across) / held.metre
        held.gaps.append((apart, 1.0, t))
        fists = other.steady.shape is Shape.FIST or self._closed(other, t)
        held.both = held.both or fists
        if not held.both:
            held.gaps = [gap for gap in held.gaps if t - gap[2] < self.LATELY]
        if not fists or held.done:
            return fists
        larger = max((apart - was) * counts for was, counts, _ in held.gaps) / self.LARGER
        smaller = max((was - apart) * counts for was, counts, _ in held.gaps) / self.SMALLER
        held.pull = min(larger, 1.0) if larger > smaller else -min(smaller, 1.0)
        enough = 2 if mine.seen.guessed or other.seen.guessed else 1
        if larger > enough:
            held.done = True
            self.windows.maximise(held.window)
        elif smaller > enough:
            held.done = True
            self.windows.minimise(held.window)
        return True

    def _closed(self, other: Hand, t: float) -> bool:
        """Whether it was a fist when it could last be read well, a moment ago."""
        never = float("-inf")
        fist, palm = (other.steady.clearly.get(shape, never) for shape in (Shape.FIST, Shape.PALM))
        return fist > palm and t - fist < self.LATELY

    # -- letting go ---------------------------------------------------------
    def _open(self, held: _Held, mine: Hand, other: Optional[Hand], t: float) -> None:
        """The hand is open. If it still moves, wait and see where to."""
        steady = mine.steady
        if held.open is None:
            held.open = steady.since
        pace = mine.path.pace()
        if pace > 0.5 and t - held.open < self.AFTER:
            return
        swing = self._swing(mine, held.open)
        if swing is not None and -swing.way[1] > abs(swing.way[0]) and \
                (pace > 0.3 or mine.low is not None):
            return                                        # it falls: perhaps it is on its way out
        self._held = None
        if held.done:
            return
        if held.both:
            self._say(f"Let go of {held.window.name}.")
        elif swing is not None and self._aside(held, swing) and not self._parted(swing, other):
            self._throw(held, swing.way, mine, t)
        else:
            to = self._towards(held.to, swing.way) if swing is not None else None
            held.to = held.to if to is None else to       # tossed over there
            if held.to == held.screen:
                self._say(f"Put {held.window.name} down again.")
                self._put = held if held.open - held.since > self.MEANT else None
                return
            self.look.told(held.to)
            self.windows.carry(held.window, self.look.screens, self.look.screens[held.to])

    def _follow(self, put: _Held, t: float) -> None:
        """A window was put down where it was. Does its owner look at another screen now?"""
        to = self.look.current
        if self._held or t - put.open > self.LATE:
            self._put = None
        elif to != put.looked:
            self._put = None
            self._say(f"{put.window.name} goes to {self.look.screens[to].name} after all.")
            self.windows.carry(put.window, self.look.screens, self.look.screens[to])

    def _swing(self, mine: Hand, opened: float) -> Optional[Stroke]:
        """How the hand was flung when it opened, if it was."""
        path, until = mine.path, opened + self.AFTER
        # If it could not be read for a while, it opened at some time then.
        closed = max(mine.steady.until, opened - self.UNREAD)
        if opened - closed > self.BRIEF:
            return path.fling(closed - self.BEFORE, until, self.UNSEEN_FAR, self.UNSEEN_QUICK)
        swing = path.fling(closed - self.BEFORE, until, self.FAR, self.QUICK)
        if swing is None and path.gone(opened - self.JUST, opened) > self.COMING:
            swing = path.fling(closed - self.JUST, until, self.SHORT, self.BRISK)
            if swing is not None and -swing.way[1] > 0.4 * abs(swing.way[0]):
                return None                               # that hand may only be tired
        return swing

    def _throw(self, held: _Held, way: np.ndarray, mine: Hand, t: float) -> None:
        self._finish()
        self._thrown = _Thrown(held.window, held.screen, t, t + self.CAUGHT,
                               mine.path, mine.path.at, way)
        self._say(f"Threw {held.window.name} away. A fist at once keeps it.")

    def _parted(self, swing: Stroke, other: Optional[Hand]) -> bool:
        """Whether the other hand went the opposite way: then they pulled at something."""
        its = other.path.fling(swing.began - self.AFTER, swing.ended + self.AFTER, 0.08, 0.3) \
            if other is not None else None
        return its is not None and float(its.way @ swing.way) < 0

    def forget(self) -> None:
        """Nothing happens to the window in the hand, nor to one that was thrown away."""
        self._put = None
        if self._held or self._thrown:
            window = (self._held or self._thrown).window
            self._held = self._thrown = None
            self._say(f"Let go of {window.name}.")

    def lost(self, mine: Hand, t: float, out: int = 0) -> None:
        """PALMS stops listening to the hand. ``out``: 1 if it was last seen at the right edge
        of what the camera sees, for its owner, and -1 at the left one. If it was flung out
        there, it did throw. Anywhere else nobody knows what became of it."""
        held, self._held, self._put = self._held, None, None
        if held is None:
            return
        if out and not held.both:
            last = mine.path.last
            swing = mine.path.fling(last - 0.3, last, self.UNSEEN_FAR, self.UNSEEN_QUICK)
            if swing is not None and swing.way[0] * out > 0 and self._aside(held, swing):
                self._throw(held, swing.way, mine, t)
                return
        if not held.done:
            self._say(f"Let go of {held.window.name}.")

    # -- which way ----------------------------------------------------------
    def _aside(self, held: _Held, swing: Stroke) -> bool:
        """Whether that threw the window away: aside, where there is no other screen. If it is
        bound for another one already, or this brought it over there, it did not."""
        to = held.screen if held.turned > swing.ended else held.to      # a glance may follow it
        across, up = abs(float(swing.way[0])), float(swing.way[1])
        return to == held.screen and held.moved < swing.began and \
            across > (0.6 * up if up > 0 else -up) and self._towards(to, swing.way) is None

    def _towards(self, screen: int, way: np.ndarray) -> Optional[int]:
        """The screen that lies that way from this one."""
        here = _middle(self.look.screens[screen].rect)
        for i, other in enumerate(self.look.screens):
            there = (_middle(other.rect) - here) * (1, -1)
            if i != screen and \
                    float(there @ way) > 0.75 * np.linalg.norm(there) * np.linalg.norm(way) > 0:
                return i
        return None

    # -- closing ------------------------------------------------------------
    def _is_back(self, gone: _Thrown, mine: Hand, t: float) -> bool:
        """Whether the hand that threw it has come back from there."""
        return mine.path is gone.path and t - gone.since >= self.FIRST and \
            float((gone.place - mine.path.at) @ gone.way) > self.BACK * float(gone.way @ gone.way)

    def tick(self, t: float) -> None:
        """Ask this often."""
        gone = self._thrown
        if gone and t > gone.until + (self.CLOSING if gone.closing else 0.0):
            self._finish()

    def _finish(self) -> None:
        if self._thrown:
            window, self._thrown = self._thrown.window, None
            self.windows.close(window)


def _middle(rect) -> np.ndarray:
    return np.array([(rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2])
