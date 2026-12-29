"""What shape a hand is making, from its 21 landmarks.

Everything is measured against the hand's own size, so the answer is the same
at 1 m and at 4 m. POINT is the default: only a clear shape does anything other
than move the cursor.
"""

from __future__ import annotations

import enum
from collections import deque
from typing import Any, Deque, Dict, Optional, Tuple

import numpy as np

from palms.tracker import HandSeen


class Shape(enum.Enum):
    POINT = "point"                  # moves the cursor; also anything unclear
    PALM = "open palm"               # wakes PALMS; swipes
    FIST = "fist"                    # holds a window
    PINCH = "pinch"                  # thumb + index: left button
    PINCH_MIDDLE = "middle pinch"    # thumb + middle: right button
    PINCH_RING = "ring pinch"        # thumb + ring: middle button
    TWO = "two fingers"              # scrolls
    THUMB = "thumbs up"              # media


PINCHES = (Shape.PINCH, Shape.PINCH_MIDDLE, Shape.PINCH_RING)

_WRIST = 0
_BASE, _TIP = [5, 9, 13, 17], [8, 12, 16, 20]


def upward(hand: HandSeen) -> float:
    """Which way it points: 1 is up, 0 level or at the camera, and -1 is down."""
    along = hand.world[9] - hand.world[_WRIST]
    return -float(along[1]) / max(float(np.linalg.norm(along)), 1e-6)


def measure(hand: HandSeen) -> Dict[str, Any]:
    """The few numbers every shape is judged by. Arrays run index to little finger."""
    w, px = hand.world, hand.px
    palm = max(float(np.linalg.norm(w[9] - w[_WRIST])), 1e-6)
    flat = hand.px_per_m * palm                          # a palm length in the picture
    return {
        # How far a fingertip is from the wrist, against its knuckle: 1.6 to 2
        # for a straight finger, about 1 for one curled into the palm.
        "reach": np.linalg.norm(w[_TIP] - w[_WRIST], axis=-1) / np.maximum(
            np.linalg.norm(w[_BASE] - w[_WRIST], axis=-1), 1e-6),
        # Fingertip to thumb tip in palm lengths, as the picture shows it. How
        # near each is to the camera is mostly guesswork: touching fingers can
        # seem 7 cm apart in depth, so that part is left out.
        "gap": np.linalg.norm(px[_TIP] - px[4], axis=-1) / flat,
        # Thumb tip to the nearest part of any finger, in palm lengths. In a fist
        # it rests on the folded fingers; in a thumbs-up it is clear of them all...
        "thumb": np.linalg.norm(w[5:] - w[4], axis=-1).min() / palm,
        # ...and higher than all of them.
        "rise": (px[5:, 1].min() - px[4, 1]) / flat,
        # How much nearer to the camera the first fingertip is than the others.
        # A finger pointed at the screen looks folded, but this gives it away.
        "lead": (w[_TIP[1:], 2].mean() - w[8, 2]) / palm,
        "up": upward(hand),
    }


_OUT = 1.45                              # a finger reaching further than this is stretched out
_FOLDED = 1.32                           # and one that reaches less far than this is folded
# Touching fingers read as a small gap, not zero. Closing needs a smaller gap
# than staying closed, so a drag does not flicker on and off.
PINCH_CLOSE, PINCH_OPEN = 0.36, 0.48
# A pinching finger is bent: it reaches less far than when it is stretched out,
# also when a turned hand happens to put thumb and fingertip in one line of sight.
_BENT = (1.58, 1.76, 1.70)
# A hand at rest hangs down, and can look like anything: its thumb touches this finger and
# that. So these shapes begin only in one that points further up than this: 1 is straight up.
_UPRIGHT = {Shape.PINCH: 0.2, Shape.PINCH_MIDDLE: 0.2, Shape.PINCH_RING: 0.2, Shape.PALM: 0.1,
            Shape.TWO: 0.1, Shape.FIST: 0.0}


def _middle_after_all(m: Dict[str, Any], held: bool) -> bool:
    """Is it the middle finger that touches the thumb, though it reads as the first?

    The model often mixes the two up, the more so from 2 m away. Some things give
    it away. It puts a first finger right at the thumb, but a middle finger apart
    from it in depth, with the next fingertip nearer to the thumb than a stretched
    middle finger can be. And with ring and little finger stretched out, a middle
    finger only bends if it is the one pinching.
    """
    return bool((m["reach"][2:] > 1.6).all() and
                (m["thumb"] + 0.6 * (1 - m["gap"][1]) > (0.31 if held else 0.39) or
                 m["reach"][1] < (1.7 if held else 1.6)))


def _middle(m: Dict[str, Any], held: bool) -> bool:
    """Is the middle finger at the thumb, with the first one away and the others stretched out?

    The ring finger often comes along and touches the thumb too, even more so than the middle
    one. With only the ring finger there, the middle finger stays clear of the thumb: by more
    than half a palm.
    """
    reach, gap = m["reach"], m["gap"]
    near = 0.48 if held or gap[2] < PINCH_CLOSE else PINCH_CLOSE
    return bool(gap[1] < near and gap[0] > 0.45 and gap[0] - gap[1] > 0.25 and
                (reach[1:] > (1.3 if held else 1.4)).all())


def _pinching(m: Dict[str, Any], now: Shape) -> Optional[Shape]:
    reach, gap = m["reach"], m["gap"]
    if now is Shape.FIST and (reach[2:] < _FOLDED).all():
        return None                                       # thumb and finger often touch in one
    finger = int(gap[:3].argmin())
    middle = now is Shape.PINCH_MIDDLE
    if _middle(m, middle) or finger == 0 and gap[0] < (PINCH_OPEN if middle else PINCH_CLOSE) \
            and _middle_after_all(m, middle):
        return Shape.PINCH_MIDDLE
    held = now is PINCHES[finger]
    if gap[finger] > (PINCH_OPEN if held else PINCH_CLOSE) or reach[finger] > _BENT[finger]:
        return None
    if finger == 0:
        # The other fingers can be up, or folded as for pointing. But in a loose fist, or
        # with the finger pointed at the camera, the thumb is near all fingertips alike.
        touches = gap[1] - gap[0] > (0.08 if held else 0.25) and reach[0] > 1.0
        return Shape.PINCH if touches else None
    # The thumb also lies on fingers that are merely folded, and passes them when a hand
    # closes. In a pinch with one of these the fingers beyond it are stretched out. With
    # the ring finger, the little one always bends along a bit.
    out = _OUT if held or finger == 2 else 1.6
    return PINCHES[finger] if (reach[finger + 1:] > out).all() else None


def classify(m: Dict[str, Any], now: Shape = Shape.POINT) -> Shape:
    """The shape in one frame. ``now`` is the shape so far, which is harder to leave."""
    shape = _looks(m, now)
    goes_on = shape is now or shape in PINCHES and now in PINCHES
    return shape if goes_on or m["up"] > _UPRIGHT.get(shape, -1.0) else Shape.POINT


def _looks(m: Dict[str, Any], now: Shape) -> Shape:
    reach = m["reach"]
    pinch = _pinching(m, now)
    if pinch:
        return pinch
    if (reach > 1.55).all():
        return Shape.PALM
    if m["thumb"] > (0.38 if now is Shape.THUMB else 0.48) and (reach < 1.55).all() and \
            m["rise"] > (-0.6 if now is Shape.THUMB else 0.1):
        return Shape.THUMB
    # The first two fingers of a fist can look half stretched for a while, more so once it holds
    # something. The other two do not, until it opens.
    held = now is Shape.FIST
    if (reach[:2] < (1.50 if held else _FOLDED)).all() and (reach[2:] < _FOLDED).all() and \
            m["lead"] < (0.60 if held else 0.40):
        return Shape.FIST
    if reach[0] > _OUT and reach[1] > _OUT and (reach[2:] < _OUT).all():
        return Shape.TWO
    return Shape.POINT


# Seconds a new shape must last before it counts. The ones that do more wait longer.
_SETTLE = {Shape.POINT: 0.05, Shape.PALM: 0.08, Shape.FIST: 0.12, Shape.TWO: 0.12,
           Shape.THUMB: 0.15, Shape.PINCH: 0.03, Shape.PINCH_MIDDLE: 0.03,
           Shape.PINCH_RING: 0.03}
_AT_ONCE = 0.06                          # or not even that long: see Steady._tight
OPENED = 0.03                            # and a pinch must look open before it is over
_GAP = 0.08                              # longer than this between two pictures: out of sight
UNCLENCHED = 0.055                       # so must a fist, whatever the open hand looks like
SURE = 0.6                               # with less certainty than this the fingers are a guess
_CLEAR = 0.8                             # and with more than this there is no doubt


class Steady:
    """Frame-by-frame shapes in, one settled shape out."""

    def __init__(self) -> None:
        self.shape = self.before = Shape.POINT           # the settled shape, and the one before
        self.since = 0.0                 # when the settled shape began
        self.until = 0.0                 # and when the hand last looked like the one before. If it
        #                                  could not be read in between, it changed at some time then
        self.last: Dict[Shape, float] = {}                # when each of them was settled last
        self.seen = Shape.POINT          # what the last picture looked like on its own
        # When it last looked like each of them twice running, with no doubt at all.
        self.clearly: Dict[Shape, float] = {}
        # Raise this to hold on to a pinch, or to two fingers, through misreadings.
        self.patience = OPENED
        self._at = self._read_at = float("-inf")          # the last picture, and one it was read in
        self._kept = 0.0                 # when it last looked like the settled shape
        self._clear: Optional[Shape] = None               # what the last one looked like, if clear
        self._next = Shape.POINT
        self._next_since = 0.0
        self._open_since: Optional[float] = None
        self._votes: Dict[Shape, float] = {}
        self._was: Deque[Tuple[float, Shape]] = deque([(0.0, self.shape)], maxlen=12)
        # How far the first three fingertips are from the thumb: (time, palm lengths).
        self._gaps: Deque[Tuple[float, np.ndarray]] = deque(maxlen=16)

    def shape_at(self, t: float) -> Tuple[Shape, float]:
        """The settled shape it had at ``t``, and since when."""
        since, shape = next((x for x in reversed(self._was) if x[0] <= t), self._was[0])
        return shape, since

    def apart(self, pinch: Shape, since: float = float("inf")) -> float:
        """How far the finger of that pinch is from the thumb, in palm lengths: now, or how far
        it was at most since then."""
        finger, gaps = PINCHES.index(pinch), [gap for t, gap in self._gaps if t >= since]
        return float(max((gap[finger] for gap in gaps or [self._gaps[-1][1]])))

    def update(self, hand: HandSeen, t: float) -> Tuple[Shape, bool]:
        """(settled shape, whether it changed just now)."""
        unseen, self._at = t - self._at > _GAP, t
        if self.shape is Shape.FIST and (hand.guessed or unseen):
            # A fist that is flung may look open just as it sets off. That is not yet
            # when it opened: see what it looks like after the smear.
            self._next, self._open_since = self.shape, None
        if hand.guessed or hand.score < SURE:
            return self.shape, False                      # its fingers were not read
        if t - self._read_at > _GAP:
            self._next = self.shape                       # what it began to look like is long ago
        self._read_at = t
        m = measure(hand)
        self._gaps.append((t, m["gap"][:3]))
        self.seen = seen = classify(m, self.shape)
        clear = seen if hand.score > _CLEAR else None
        if clear is not None and clear is self._clear:
            self.clearly[seen] = t
        self._clear = clear
        before = self.shape
        if seen in PINCHES:
            self._pinch(seen, t)
        elif seen is self.shape:
            self._next, self._open_since = seen, None
        else:
            if self._open_since is None:
                self._open_since = t
            self._wait_for(seen, t)
            gone = t - self._open_since >= self.patience - 1e-6
            settles = _AT_ONCE if self._tight(m, hand) else _SETTLE[seen]
            if self.shape in PINCHES:
                if gone:
                    self.shape, self.since = Shape.POINT, self._open_since
            elif t - self._next_since >= settles - 1e-6 and \
                    (gone or self.shape is not Shape.TWO or seen is not Shape.POINT):
                self.shape, self.since = seen, self._next_since
        if self.shape is before is Shape.FIST:
            if seen is Shape.THUMB:
                self._open_since = None                   # its fingers are closed all the same
            elif self._open_since is not None and t - self._open_since >= UNCLENCHED:
                self.shape = seen if seen is Shape.PALM else Shape.POINT
                self.since = self._open_since
        self.last[self.shape] = t
        if self.shape is not before:
            self.before, self.until, self._open_since = before, self._kept, None
            self._was.append((self.since, self.shape))
        if self._open_since is None:
            self._kept = t
        return self.shape, self.shape is not before

    def _tight(self, m: Dict[str, Any], hand: HandSeen) -> bool:
        """Whether an open hand is a fist now, beyond any doubt."""
        return self.seen is Shape.FIST and self.shape is Shape.PALM and hand.score > _CLEAR and \
            bool((m["reach"] < 1.2).all())

    def _wait_for(self, seen: Shape, t: float) -> None:
        if seen is not self._next:
            self._next, self._next_since = seen, t

    def _pinch(self, seen: Shape, t: float) -> None:
        """Which finger it is can be misread in single pictures. So they vote, the
        latest ones a little more than those before."""
        if self.shape not in PINCHES and self._next not in PINCHES:
            self._votes = {}
            self._next_since = t
        self._next = seen
        if self.shape is not Shape.FIST:
            self._open_since = None
        elif self._open_since is None:
            self._open_since = t                          # a pinch is not a fist either
        self._votes = {k: 0.93 * v for k, v in self._votes.items()}
        self._votes[seen] = self._votes.get(seen, 0.0) + 1.0
        if self.shape in PINCHES:
            self.shape = max(self._votes, key=self._votes.get)
        elif t - self._next_since >= _SETTLE[seen] - 1e-6:
            self.shape, self.since = max(self._votes, key=self._votes.get), self._next_since
