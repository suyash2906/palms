"""What the hands do: when PALMS listens to one, and what it moves.

PALMS sleeps until someone who faces the screens holds up an open hand. From then
on that hand is in charge, until it is lowered or out of sight. Pointing moves the
cursor, on the screen its owner looks at. An open hand leaves the cursor where it
is, so the arm can be brought back to a comfortable place, like lifting a mouse.
A pinch presses a mouse button: see :mod:`palms.buttons`. Two fingers scroll what is
under the cursor. A fist takes hold of a window: see :mod:`palms.grip`. For swipes, zooming
with both hands and a thumbs-up see :mod:`palms.extras`.
"""

from __future__ import annotations

import threading
from typing import Callable, Dict, Optional, Sequence, Set, Tuple

import numpy as np

from palms import system
from palms.buttons import Buttons
from palms.extras import Swipes, Thumb, Zoom
from palms.grip import Grip
from palms.hands import Hand
from palms.keys import Keys
from palms.mouse import Mouse
from palms.pointer import Pointer
from palms.screens import Look
from palms.shapes import OPENED, PINCHES, Shape, upward
from palms.system.kinds import Screen
from palms.tracker import MIDDLE_BASE, WRIST, HandSeen, Observation
from palms.view import Note, View
from palms.windows import OpenWindows


# How the cursor is marked, by the shape of the hand. See palms.view.
_RINGS = {Shape.POINT: "point", Shape.PALM: "rest", Shape.TWO: "scroll"}
_SHUTTER = "The camera's shutter is closed."


class Control:
    """Turns observations into what a PC does. ``see`` gets every one of them."""

    HELD, STILL = 0.25, 0.06             # hold an open hand up this long, within this many metres
    # Nearer to the middle of the face than this (metres), a hand scratches a head or holds a
    # chin. Nobody who wants something of PALMS holds it up as near as that.
    AT_HEAD = 0.16
    # A hand this far below the face (metres) is down. And one this far below that points down
    # is at rest, on a lap or a table, if it does nothing else.
    DEEP, HANGING = 0.50, 0.20
    # So much of a hand is below the picture, and it does not point up: it is on its way out. It
    # is taken for one of twice the size there, and so for not that deep.
    CUT = 0.25
    LOWERED, RESTING, LOST, AWAY = 0.30, 0.60, 0.50, 1.20      # seconds until PALMS sleeps again
    SILENT = 0.50                        # and seconds without news from the camera
    # A hand that got lost while it was up goes on where it is, if it is seen again so soon (s)
    # after that, and so near (metres).
    AGAIN, NEAR = 1.0, 0.55
    # Someone who used it in the last minute holds up a hand for a second, but not an open one:
    # they may have forgotten that. They are told so twice at most until it wakes up again, with
    # so many seconds between. Whoever talks with their hands wants nothing of it.
    LATELY, WAITING, HINT, HINTS = 60.0, 1.0, 15.0, 2
    # Metres of pushing that take the cursor over an edge to the next screen: when it
    # is clear that the user looks at this one, when it is not, and when something is
    # being dragged and they look at the other one.
    FIRM, LOOSE, LIGHT = 0.12, 0.05, 0.02
    # Two fingers in motion can look like something else for this long (s), and they are
    # in motion from this speed on (m/s).
    BLURRED, QUICK = 0.30, 0.30
    BOTH = 0.15                          # seconds that the second hand may be out of sight
    SWEEPING = 0.8                       # m/s: on such a quick way to somewhere nobody pinches, nor
    #                                      pushes the cursor over to another screen
    EDGE = 0.20                          # metres: this near to the edge of the picture a hand
    #                                      can be out of it a moment later
    DARK, REMIND = 40, 600.0             # a lit room has 105 to 129 of 255, a dim one 20; and
    #                                      seconds until PALMS mentions that again
    SETTLED = 1.5                        # and how long (s) it has to be dark: when the camera starts,
    #                                      it takes a second to adjust itself

    def __init__(self, look: Look, pointer: Pointer, mouse: Mouse, windows: OpenWindows,
                 say: Callable[[str], None] = lambda _text: None) -> None:
        self.look, self.pointer, self.mouse, self._say = look, pointer, mouse, say
        self.keys = Keys(mouse.real)
        self.buttons = Buttons(pointer, mouse, say)
        self.grip = Grip(look, windows, say)
        self.swipes, self.thumb = Swipes(self.keys, say), Thumb(self.keys, say)
        self.zoom = Zoom(mouse, say)
        self.hand: Optional[int] = None                  # the one in charge; None while asleep
        self._lock = threading.RLock()
        self._hands: Dict[int, Hand] = {}
        self._looked = 0                                 # the screen the cursor was sent to last
        self._away = 0.0                                 # when the user last faced the screens
        self._face: Optional[Tuple[np.ndarray, float]] = None      # its middle, pixels per metre
        self._metres = 2.0                               # how far away the user is
        self._size = 0, 0                                # of the picture, in pixels
        self._t = 0.0
        self._blocked = False
        self._lit = 0.0                                  # when it was light enough last
        self._dark_at = float("-inf")                    # when it was last said that it is dark
        self._barred: Set[int] = set()                   # windows that PALMS said it has no way into
        self._gone: Optional[Tuple[float, Hand]] = None  # when a hand got lost that was up
        self._used: Optional[float] = None               # when PALMS was awake last
        self._hinted, self._hints = float("-inf"), 0      # when, and how often since it woke up

    @property
    def awake(self) -> bool:
        return self.hand is not None

    @property
    def trouble(self) -> str:
        """What keeps it from seeing anything, if something does."""
        return _SHUTTER if self._blocked else ""

    def view(self) -> View:
        """What there is to see of all this right now."""
        with self._lock:
            mine = self._hands[self.hand] if self.awake else None
            held = self.grip.view(mine.path.at if mine else None)
            if mine is None:
                return View(screen=self.look.current, metres=self._metres, held=held)
            ring = "" if held or not self.mouse.free else "zoom" if self.zoom.on else \
                "hold" if self.mouse.held else "pinch" if self.buttons.button else \
                _RINGS.get(mine.steady.shape, "")
            return View(True, self.look.current, self._metres, ring, self.buttons.button,
                        self.buttons.clicked, held, self.thumb.view(self._t))

    def set_screens(self, screens: Sequence[Screen]) -> None:
        with self._lock:
            self.sleep("the screens were rearranged")
            self.look.set_screens(screens)
            self.pointer.set_screens(screens)

    # -- one picture --------------------------------------------------------
    def see(self, o: Observation) -> None:
        with self._lock:
            if o.light >= self.DARK or o.t - self._t > self.SILENT:       # (it begins to look)
                self._lit = o.t
            self._t, self._size = o.t, o.size
            if o.blocked != self._blocked:
                self._blocked = o.blocked
                self._say(Note(_SHUTTER) if o.blocked else
                          Note("The camera can see again.", "hand"))
            if o.face:
                self._face = np.array(o.face.centre), o.face.px_per_m
                self._metres += 0.2 * (o.face.pos[2] / 1000 - self._metres)
            self.look.update(o.face, o.t)
            if self.look.facing:
                self._away = o.t
            steps = {}
            for hand in o.hands:
                mine = self._hands.get(hand.id)
                if mine is None:
                    mine = self._hands[hand.id] = Hand.first(hand, o.t)
                steps[hand.id] = mine.move_to(hand, o.t)
                if self._face is not None:
                    mine.heights.append((o.t, (self._face[0][1] - mine.place[1]) / mine.scale))
            self._hands = {i: h for i, h in self._hands.items()
                           if o.t - h.t < 3.0 or i == self.hand}
            if self.awake:
                read = any(h.id == self.hand and not h.guessed for h in o.hands)
                self._use(steps.get(self.hand), o.t, read)
            if not self.awake:
                for hand in o.hands:
                    mine = self._hands[hand.id]
                    if self._held_up(hand, mine, o.t) or self._is_back(hand, mine, o.t):
                        self._wake(hand.id)
                        break
                    if self._hints < self.HINTS and o.t - self._hinted > self.HINT and \
                            self._waits(hand, mine, o.t):
                        self._hinted, self._hints = o.t, self._hints + 1
                        self._say(Note("Open your hand first. Then PALMS listens to it.", "hand"))
            if self.awake or self._used is None:
                self._used = o.t
            if self.awake and o.t - self._lit > self.SETTLED and o.t - self._dark_at > self.REMIND:
                self._dark_at = o.t
                self._say(Note("It is rather dark here, so quick gestures can get lost."))
            self.keys.tick(o.t)

    def check(self, now: float) -> None:
        """Ask this now and then: without pictures there is no :meth:`see` to notice it."""
        with self._lock:
            if self.awake and now - self._t > self.SILENT:
                self.sleep("the camera sends nothing", tell=True)
            self.grip.tick(now)
            self.keys.tick(now)
            barred = self.grip.windows.barred(self.mouse.real.where()) if self.awake else None
            if barred and barred.handle not in self._barred:
                self._barred.add(barred.handle)
                self._say(Note(system.BARRED.format(barred.name)))

    # -- waking and sleeping ------------------------------------------------
    def _held_up(self, hand: HandSeen, mine: Hand, t: float) -> bool:
        """An open hand, fingers up, held still in front of someone facing the screens."""
        across, down = hand.px[MIDDLE_BASE] - hand.px[WRIST]
        if mine.steady.shape is not Shape.PALM or hand.guessed or -down < abs(across) or \
                not self.look.facing or not mine.heights or mine.heights[-1][1] < -self.DEEP or \
                self._at_head(hand):
            mine.held = None
            return False
        if mine.held is None or \
                np.linalg.norm(mine.place - mine.held[1]) / mine.scale > self.STILL:
            mine.held = t, mine.place
        return t - mine.held[0] >= self.HELD

    def _is_back(self, hand: HandSeen, mine: Hand, t: float) -> bool:
        """The hand that was in charge until a moment ago, and got lost while it was up."""
        if self._gone is None or t - self._gone[0] > self.AGAIN or not self.look.facing:
            return False
        lost = self._gone[1]
        return not hand.guessed and hand.score > 0.8 and mine.read > 2 and upward(hand) > 0.1 and \
            bool(mine.heights) and mine.heights[-1][1] > -self.DEEP and \
            np.linalg.norm(mine.place - lost.sure) < self.NEAR * lost.scale

    def _waits(self, hand: HandSeen, mine: Hand, t: float) -> bool:
        """Whether someone holds up a hand that is not open, and expects that to do something."""
        return self._used is not None and t - self._used < self.LATELY and self.look.facing and \
            mine.steady.shape is not Shape.PALM and not hand.guessed and hand.score > 0.8 and \
            not self._at_head(hand) and \
            upward(hand) > 0.25 and bool(mine.heights) and mine.heights[-1][1] > -0.3 and \
            mine.read > 20 and mine.path.long(self.WAITING) and \
            mine.path.gone(t - self.WAITING) < self.STILL

    def _at_head(self, hand: HandSeen) -> bool:
        """Whether it is about to touch the head, or does so."""
        middle, metre = self._face
        return float(np.linalg.norm(hand.px.mean(0) - middle)) < self.AT_HEAD * metre

    def _wake(self, hand: int) -> None:
        self._gone, self._hints = None, 0
        self.hand, self._looked, self._away = hand, self.look.current, self._t
        self._hands[hand].low = None
        self.mouse.take()
        self.pointer.go(self._looked)
        self._say(f"Awake on {self.look.screens[self._looked].name}.")

    def sleep(self, why: str, gone: bool = False, tell: bool = False) -> None:
        """Let go of everything. ``gone``: the hand was lowered, or is out of sight.
        ``tell``: that is not what its owner wanted, so they should know why."""
        with self._lock:
            self.keys.let_go()
            if not self.awake:
                return
            mine = self._hands[self.hand]
            began = self._way_down(mine)
            if began is not None:
                self.pointer.back_to(began)
                self.mouse.page.back_to(began)
            elif gone and mine.low is None:
                tell, self._gone = True, (self._t, mine)           # it was still up
            self.grip.lost(mine, self._t, self._edge(mine) if gone else 0)
            if gone and self.mouse.free:
                self.thumb.over(mine.t)
            self.thumb.forget()
            self.swipes.forget()
            self.zoom.stop(*self._hands.values())
            self.buttons.drop()
            self.pointer.pause()
            self.mouse.page.pause()
            self.mouse.rest()
            self.hand = None
            for hand in self._hands.values():
                hand.held = None
            self._say(Note(f"Asleep: {why}.", "hand") if tell else f"Asleep: {why}.")

    def stop(self, why: str) -> None:
        """Let go of everything, and of a window that was just thrown away as well."""
        with self._lock:
            self.grip.forget()
            self.sleep(why)
            self._blocked = False                         # nobody looks any more

    def _edge(self, mine: Hand) -> int:
        """1 if it was last seen at the right edge of the picture, for its owner, -1 at the
        left one, or 0."""
        left, right = mine.place[0], self._size[0] - mine.place[0]       # (it is not mirrored)
        return 0 if min(left, right) > self.EDGE * mine.scale else 1 if left < right else -1

    @staticmethod
    def _way_down(mine: Hand) -> Optional[float]:
        """When a hand that was lowered set off. The cursor followed it down from there."""
        heights = [(t, up) for t, up in mine.heights if mine.t - t < 1.2]
        if not heights:
            return None
        top = max(up for _, up in heights)
        if top - heights[-1][1] < 0.12:
            return None
        return max(t for t, up in heights if up > top - 0.03)

    # -- in use -------------------------------------------------------------
    def _use(self, step: Optional[np.ndarray], t: float, read: bool) -> None:
        """``step``: how far the hand in charge went, or None if it is not in this picture.
        ``read``: whether its fingers were."""
        mine = self._hands[self.hand]
        if step is None:
            if t - mine.t > self.LOST:
                self.sleep("the hand is out of sight", gone=True)
            return
        high = mine.heights[-1][1] if mine.heights else 0.0
        deep = high < -self.DEEP or self._leaves(mine)
        if deep or high < -self.HANGING and self._hangs(mine):
            mine.low = mine.low if mine.low is not None else t
            if t - mine.low > (self.LOWERED if deep else self.RESTING):
                self.sleep("the hand was lowered", gone=True)
                return
        else:
            mine.low = None
        if t - self._away > self.AWAY:
            self.sleep("you looked away", tell=True)
            return

        steady, page = mine.steady, self.mouse.page
        stroke, other, free = mine.path.struck(), self._other(t), self.mouse.free
        holding = self.grip.see(mine, other, t, free)
        if self.zoom.see(mine, other) or steady.shape in PINCHES and not self.buttons.busy and \
                mine.path.pace() > self.SWEEPING:
            self.buttons.void(steady, t)
        self.thumb.watch(mine, t)
        if not free:
            self.thumb.forget()
        elif steady.shape is Shape.THUMB and not holding:
            self.thumb.see(mine, stroke, t)
        else:
            self.thumb.over(t, steady.shape)
        if holding or self.mouse.held or not free:
            self.swipes.forget()
        else:
            self.swipes.see(mine, stroke, t)

        pinching = steady.shape in PINCHES
        if self.buttons.busy and not pinching:
            self.buttons.opened(steady, t)
        # The cursor goes where the user looks, but nothing is dragged along by a glance.
        if self.look.current != self._looked and not pinching and page.pace < self.QUICK:
            self._looked = self.look.current
            page.pause()
            self.pointer.go(self._looked)
            self._say(f"Over to {self.look.screens[self._looked].name}.")
        if pinching:
            along = self.buttons.pinched(steady, step, t, read)
            if along is not None:
                self._move(along, t, read)
        elif steady.shape is Shape.POINT and not holding:
            step = self.buttons.rested(step, t)
            if step is not None:
                self._move(step, t, read)
        elif self.pointer.moving:
            # Changing shape moves the hand by a few centimetres: that was not meant.
            self.pointer.back_to(steady.since - 0.05)
            self.pointer.pause()
        if steady.shape is Shape.TWO:
            going = page.going
            page.move(step, t, read and steady.seen is Shape.TWO and mine.low is None)
            steady.patience = self.BLURRED if page.pace > self.QUICK else OPENED
            if page.going and not going:
                self._say("Scrolling.")
        elif page.moving:
            if page.pace < self.QUICK:                    # else it was let go on the move
                page.back_to(steady.since - 0.05)
            page.pause()

    def _leaves(self, mine: Hand) -> bool:
        """Whether it goes out of the picture at the lower edge."""
        return float((mine.seen.px[:, 1] > self._size[1]).mean()) >= self.CUT and \
            upward(mine.seen) < 0.3

    def _hangs(self, mine: Hand) -> bool:
        """Whether it points down, and does nothing for which it might."""
        return upward(mine.seen) < -0.25 and mine.steady.shape is not Shape.THUMB and \
            not self.buttons.busy and self.grip.window is None

    def _other(self, t: float) -> Optional[Hand]:
        """The hand that is not in charge, if it is up as well. It has to have been held up
        open, or else be a fist without any doubt: other things can look like one."""
        up = [hand for i, hand in self._hands.items() if i != self.hand and
              t - hand.t < self.BOTH and hand.heights and hand.heights[-1][1] > -self.DEEP and
              (Shape.PALM in hand.steady.last or
               Shape.FIST in hand.steady.clearly and upward(hand.seen) > 0)]
        return max(up, key=lambda hand: hand.read, default=None)

    def _move(self, step: np.ndarray, t: float, read: bool) -> None:
        sure = self.look.facing and self.look.sure > 0.8
        sweeps = self._hands[self.hand].path.pace() > self.SWEEPING
        self.pointer.wall = float("inf") if sweeps else \
            self.LIGHT if self.look.current != self.pointer.screen else \
            self.FIRM if sure else self.LOOSE
        if self.pointer.move(step, t, read):
            # Pushed over an edge: PALMS had the wrong screen, or was not asked yet.
            self._looked = self.pointer.screen
            self.look.told(self._looked)
            self._say(f"Pushed over to {self.look.screens[self._looked].name}.")
