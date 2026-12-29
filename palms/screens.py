"""Where the screens are, and which one the user is looking at.

The layout comes from the system alone: how the displays are arranged in its settings,
which one is the laptop's own panel (that is where the camera is), and each
one's real size from the data it reports about itself. Nothing to set up, and a
change in the settings is picked up while running.

From that, PALMS knows roughly where each screen is around the camera. The
user's head and eyes give a line; the screen it points at is the one they mean.
A webcam reads that line with an error of a few degrees and everyone holds
their head differently, so the range check asks the user to look at places it
knows, and the line is corrected by those.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import numpy as np

from palms import system
from palms.system.kinds import Rect, Screen
from palms.tracker import FaceSeen


def read_screens() -> List[Screen]:
    """Every active screen, placed around the camera, top-left first."""
    return place(sorted(system.screens(), key=lambda s: (s.rect[1], s.rect[0])))


def place(screens: Sequence[Screen]) -> List[Screen]:
    """Turn the arrangement of the screens into real positions around the camera.

    The camera sits at the top edge of the built-in panel (or of the primary
    screen when there is none). The system says which side each other screen is on
    and how far it is shifted along that edge; real sizes do the rest, assuming
    neighbours touch. A gap between them is learned in the range check (:class:`Look`).
    """
    if not screens:
        return []
    home = next((s for s in screens if s.builtin), None) or \
        next((s for s in screens if s.primary), screens[0])
    w0, h0 = home.size_mm
    out = []
    for s in screens:
        if s is home:
            x, y = 0.0, 0.0
        else:
            w, h = s.size_mm
            x = ((s.rect[0] + s.rect[2]) - (home.rect[0] + home.rect[2])) / 2 / home.width * w0
            y = -((s.rect[1] + s.rect[3]) - (home.rect[1] + home.rect[3])) / 2 / home.height * h0
            if s.rect[3] <= home.rect[1]:
                y = (h0 + h) / 2
            elif s.rect[1] >= home.rect[3]:
                y = -(h0 + h) / 2
            if s.rect[0] >= home.rect[2]:
                x = (w0 + w) / 2
            elif s.rect[2] <= home.rect[0]:
                x = -(w0 + w) / 2
        out.append(replace(s, centre_mm=(x, y - h0 / 2)))
    return out


def way(one: Screen, other: Screen) -> str:
    """Where the other screen is, seen from this one: "left", "right", "up" or "down"."""
    right, up = np.subtract(other.centre_mm, one.centre_mm)
    if abs(right) > abs(up):
        return "right" if right > 0 else "left"
    return "up" if up > 0 else "down"


def beeps(screens: Sequence[Screen]) -> Tuple[List[float], str, str]:
    """Each screen has a beep of its own, so that nobody has to see which one is meant. How high
    those are, from 0 to 1, and which screen has the high one and which the low one, in words."""
    beside, above = np.ptp([s.centre_mm for s in screens], axis=0)
    along = [s.centre_mm[0 if beside > above else 1] for s in screens]
    heights = np.argsort(np.argsort(along)) / max(len(screens) - 1, 1)
    high, low = ("right", "left") if beside > above else ("upper", "lower")
    return heights.tolist(), high, low


def layout() -> List[Rect]:
    """Only where the screens are, to notice a change. Quick enough to ask every second."""
    return sorted(system.layout(), key=lambda r: (r[1], r[0]))


# -- which one is being looked at ------------------------------------------
# How head and eye readings add up to a direction, before anything is learned:
# (weight of the head, of the iris reading, of the expression reading, a fixed
# offset in degrees), and how far from that a person may turn out to be. People
# turn their head from one screen to another, and that reads well at any
# distance. The eyes on their own read poorly from a webcam: a raised head alone
# moves the iris reading by 20 degrees. So they start with little say. A head
# held level reads as looking up a little.
_START = {"sideways": np.array([1.0, 0.15, 0.15, 0.0]),
          "up-down": np.array([1.0, 0.10, 0.10, -5.0])}
_SPREAD = np.array([0.35, 0.12, 0.12, 8.0])
_GAP_MM = 250.0                       # how far off a screen's assumed place may be
_HEAD_PART = 0.25                     # of a screen's size: how far the head follows the eyes
# around on it. For small shifts people move their eyes and leave the head alone.
_NOISE, _LEAST, _MOST = 3.0, 1.2, 4.0 # degrees a reading is off: at first, and limits


class _Axis:
    """Learns one direction (sideways or up-down) from looks at known places.

    Bayesian linear regression: starts at sensible values, moves as evidence
    comes in, and never needs a calibration step. Besides how the head and eyes
    add up, it learns how far each other screen is from where it was assumed.
    ``sides`` says which way a screen can be off along this direction: +1 or -1
    for one that is on that side of the one with the camera, 0 for either way.
    """

    def __init__(self, way: str, sides: Sequence[int]) -> None:
        self.sides = list(sides)
        self.mean0 = np.concatenate([_START[way], np.zeros(len(self.sides))])
        # A screen beside the one with the camera can have a gap of any size to it, but
        # sideways along the shared edge the settings are usually about right.
        self.prior = np.diag(1 / np.concatenate(
            [_SPREAD, [1.0 if side else 0.5 for side in self.sides]]) ** 2)
        self.seen = np.zeros_like(self.prior)
        self.pull = np.zeros(len(self.mean0))
        self.mean = self.mean0.copy()
        self.off = _NOISE                # how far off its answers turn out to be

    def learn(self, x: np.ndarray, angle: float, noise: float) -> None:
        miss = min(abs(angle - float(x @ self.mean)), 10.0)
        self.off = math.sqrt(0.97 * self.off ** 2 + 0.03 * miss ** 2)
        # Old evidence fades slowly, so a new chair or lid angle is picked up.
        self.seen = 0.995 * self.seen + np.outer(x, x) / noise ** 2
        self.pull = 0.995 * self.pull + x * (angle / noise ** 2)
        left, right = self.prior + self.seen, self.prior @ self.mean0 + self.pull
        self.mean = np.linalg.solve(left, right)
        # Screens can touch or stand apart, never overlap. Without this a shaky
        # reading is explained by sliding the upper one down over the lower one.
        inside = [4 + i for i, side in enumerate(self.sides) if side * self.mean[4 + i] < 0]
        if inside:
            keep = [i for i in range(len(self.mean)) if i not in inside]
            self.mean = np.zeros_like(self.mean)
            self.mean[keep] = np.linalg.solve(left[np.ix_(keep, keep)], right[keep])


class _Belief:
    """How likely each screen is, together with how far off the readings are now.

    From 2 m away two screens are 8 degrees apart, and leaning back can shift the
    readings by half of that. One look cannot tell the two apart, but a few can:
    they are all off by the same amount. So this weighs every combination of
    screen and error, and remembers the error from one look to the next.

    Only a quick turn of the head begins a new look. It is one piece of evidence,
    however long it lasts, and is judged by its first second: after that the head
    sinks by several degrees as the eyes take over. In the second range check that
    was as much as a look at the other screen. But not every quick turn is a look at
    a screen. It can also be a small move on the same one, from wherever the head
    had sunk to.
    """

    STEP = 0.5
    OFFSETS = np.arange(-10, 10 + STEP / 2, STEP)        # degrees, for both directions
    # One look differs from the next by this many degrees, and by this part of the
    # angle between the screens: a head stops short of a screen, or goes beyond.
    READING, SHARE = 1.4, 0.2
    # A new look begins when the head has moved this far (degrees) from where it was
    # lately (over so many seconds). The old one counts if the head rested there this
    # long, and was not passing by. After so long, a look has been judged.
    MOVED, LATELY, RESTED, JUDGED = 2.0, 0.8, 0.4, 1.0
    SMALL, STAYING = 1.5, 1.5      # degrees of a small move, and how common those are
    SETTLE = 60.0                                         # seconds until an error is forgotten

    def __init__(self, screens: int, usual: Tuple[float, float]) -> None:
        one = [np.exp(-self.OFFSETS ** 2 / (2 * min(max(u, _LEAST), _MOST) ** 2)) for u in usual]
        self._usual = np.outer(one[0] / one[0].sum(), one[1] / one[1].sum())
        self._errors = self._usual                        # after the looks so far
        self._known = np.ones(screens)
        self.all = np.stack([self._usual] * screens) / screens
        self._calm = np.zeros(2)                          # the reading without its jitter
        self._rest = np.zeros(2)                          # where the head was lately
        self._mean = np.zeros(2)                          # of the look that is going on
        # The look before: what it was taken for, and where it ended.
        self._last = self.all
        self._left: Optional[np.ndarray] = None
        self._n, self._began, self._t = 0, 0.0, float("-inf")

    def see(self, look: np.ndarray, edges: Sequence[Tuple[np.ndarray, np.ndarray]],
            t: float) -> None:
        """Weigh in a reading. ``edges``: each screen's low and high corner, degrees."""
        dt, self._t = max(t - self._t, 1e-3), t
        away = dt > 1.5                                   # nobody was there to be seen
        calm = look if away else self._calm
        self._calm = calm + (1 - math.exp(-dt / 0.1)) * (look - calm)
        if away or math.hypot(*(self._calm - self._rest)) > self.MOVED:
            if self._n and t - self._began > self.RESTED:
                # People shift in their seats, so what is known of the error wears off.
                keep = math.exp(-(t - self._began) / self.SETTLE)
                self._errors = keep * self.all.sum(0) + (1 - keep) * self._usual
                self._last, self._left = self.all, None if away else self._rest
            self._mean, self._n, self._began = self._calm, 0, t
            self._rest = self._calm
            self._known = np.ones(len(edges))
        self._rest = self._rest + (1 - math.exp(-dt / self.LATELY)) * (self._calm - self._rest)
        if t - self._began > self.JUDGED:
            return
        self._n = min(self._n + 1, 30)
        self._mean = self._mean + (look - self._mean) / (self._n + 1)

        middles = [(low + high) / 2 for low, high in edges]
        apart = min((np.abs(a - b) for i, a in enumerate(middles) for b in middles[:i]),
                    key=np.linalg.norm, default=np.zeros(2))
        differs = np.sqrt(self.READING ** 2 + (self.SHARE * apart) ** 2 + 1.0 / self._n)
        self.all = self._errors * np.stack([np.outer(*(
            self._chance(self._mean[k] - self.OFFSETS, low[k], high[k], differs[k])
            for k in (0, 1))) for low, high in edges])
        if self._left is not None:
            far = float(np.sum((self._mean - self._left) ** 2))
            self.all += self.STAYING * math.exp(-far / (2 * self.SMALL ** 2)) * self._last
        self.all *= self._known[:, None, None]
        self._level()

    @staticmethod
    def _chance(at: np.ndarray, low: float, high: float, differs: float) -> np.ndarray:
        """How well a reading fits someone looking between two edges: 1 in the middle.
        A small screen gets no credit for being small."""
        k = 1.7 / differs                                 # a logistic stands in for the bell curve
        half = (high - low) / 2
        off = np.abs(at - (low + high) / 2).clip(0, 60)
        inside = 1 / (1 + np.exp(-k * (half - off))) - 1 / (1 + np.exp(k * (half + off)))
        return inside / math.tanh(k * half / 2) + 1e-4

    def told(self, screen: int) -> None:
        """This look is certain: the user went there by hand."""
        self._known = np.full(len(self.all), 0.02)
        self._known[screen] = 1.0
        self.all = self.all * self._known[:, None, None]
        self._level()

    def _level(self) -> None:
        self.all = self.all / max(float(self.all.sum()), 1e-300)

    @property
    def screens(self) -> np.ndarray:
        return self.all.sum((1, 2))


def typical(faces: Sequence[FaceSeen]) -> FaceSeen:
    """The middle of several readings of the same look."""
    return replace(faces[-1], **{k: np.median([getattr(f, k) for f in faces], axis=0)
                                 for k in ("pos", "head", "iris", "gaze", "eyes_open")})


class Look:
    """Which screen the user is looking at, and how sure that is."""

    SURE, HOLD_SECONDS, FACING_DEGREES = 0.55, 0.15, 22.0

    def __init__(self, screens: Sequence[Screen], file: Optional[Path] = None) -> None:
        self._file = file
        self.current = 0
        self.facing = False           # looking towards the screens at all
        self.sure = 0.0
        self.set_screens(screens)

    def set_screens(self, screens: Sequence[Screen]) -> None:
        self.screens = list(screens)
        self._others = [i for i, s in enumerate(self.screens) if not s.has_camera]
        beside = [self._sides(self.screens[i]) for i in self._others]
        self._x = _Axis("sideways", [x for x, _ in beside])
        self._y = _Axis("up-down", [y for _, y in beside])
        self.current = min(self.current, max(0, len(self.screens) - 1))
        self._load()
        self.begin()

    def begin(self) -> None:
        """Start watching afresh, keeping what was learned."""
        self._want, self._since, self._seen_at = self.current, 0.0, float("-inf")
        self._belief = _Belief(len(self.screens), (self._x.off, self._y.off))

    # -- geometry ---------------------------------------------------------
    def _sides(self, screen: Screen) -> Tuple[int, int]:
        """Which side of the one with the camera a screen is on: (right +1, up +1)."""
        home = next(s for i, s in enumerate(self.screens) if i not in self._others)
        (l, t, r, b), (hl, ht, hr, hb) = screen.rect, home.rect
        return (l >= hr) - (r <= hl), (b <= ht) - (t >= hb)

    @staticmethod
    def _readings(face: FaceSeen) -> Tuple[np.ndarray, np.ndarray]:
        # Closed eyes say nothing about where they point.
        eye = 1.0 if face.eyes_open > 0.35 else 0.0
        return (np.array([face.head[0], eye * face.iris[0], eye * face.gaze[0], 1.0]),
                np.array([face.head[1], eye * face.iris[1], eye * face.gaze[1], 1.0]))

    def direction(self, face: FaceSeen) -> np.ndarray:
        """Where the user looks: degrees right and up from straight ahead."""
        rx, ry = self._readings(face)
        return np.array([rx @ self._x.mean[:4], ry @ self._y.mean[:4]])

    def _angle_to(self, face: FaceSeen, x: float, y: float) -> Tuple[float, float]:
        return (math.degrees(math.atan((x - face.pos[0]) / face.pos[2])),
                math.degrees(math.atan((y - face.pos[1]) / face.pos[2])))

    def _place(self, index: int) -> Tuple[float, float]:
        """How far a screen turned out to be from its assumed place, in mm."""
        if index not in self._others:
            return 0.0, 0.0
        k = 4 + self._others.index(index)
        return self._x.mean[k] * _GAP_MM, self._y.mean[k] * _GAP_MM

    def _edges(self, face: FaceSeen, index: int) -> Tuple[np.ndarray, np.ndarray]:
        """The part of a screen heads point at: its lower left and upper right, degrees."""
        s, (gx, gy) = self.screens[index], self._place(index)
        x, y, (w, h) = s.centre_mm[0] + gx, s.centre_mm[1] + gy, np.multiply(s.size_mm, _HEAD_PART)
        return (np.array(self._angle_to(face, x - w / 2, y - h / 2)),
                np.array(self._angle_to(face, x + w / 2, y + h / 2)))

    # -- use --------------------------------------------------------------
    def guess(self, face: FaceSeen, look: Optional[np.ndarray] = None) -> Tuple[int, float]:
        """(screen, how sure 0..1) from one reading on its own."""
        belief = _Belief(len(self.screens), (self._x.off, self._y.off))
        belief.see(self.direction(face) if look is None else look,
                   [self._edges(face, i) for i in range(len(self.screens))], 0.0)
        return int(belief.screens.argmax()), float(belief.screens.max())

    def update(self, face: Optional[FaceSeen], t: float) -> int:
        """Take in a new reading. The screen changes only after a sure, steady look."""
        if face is None or face.head is None or not self.screens:
            self.facing, self.sure = False, 0.0
            return self.current
        if face.t == self._seen_at:
            return self.current                           # the same reading again
        self._seen_at = face.t
        look = self.direction(face)
        edges = [self._edges(face, i) for i in range(len(self.screens))]
        # Away from the screens altogether, a reading says nothing about which one.
        self.facing = min(math.hypot(*np.maximum(np.maximum(low - look, look - high), 0))
                          for low, high in edges) < self.FACING_DEGREES
        if self.facing:
            self._belief.see(look, edges, face.t)
        odds = self._belief.screens
        best, self.sure = int(odds.argmax()), float(odds.max())
        if best == self.current or self.sure < self.SURE or not self.facing:
            self._want = self.current
        elif best != self._want:
            self._want, self._since = best, t
        elif t - self._since >= self.HOLD_SECONDS:
            self.current = best
        return self.current

    def told(self, screen: int) -> None:
        """The user went to ``screen`` themselves. So that is where they are looking,
        and the readings are off by whatever says otherwise."""
        self._belief.told(screen)
        self.current = self._want = screen

    def learn(self, face: Optional[FaceSeen], x: float, y: float) -> None:
        """The user is looking at desktop pixel (x, y) right now.

        For the range check, which asks for as many looks at one screen as at the other.
        Clicks are no such lessons, though people look at what they click: 400 clicks on one
        screen would make PALMS miss nearly every look at the other.
        """
        if face is None or face.head is None:
            return
        index = next((i for i, s in enumerate(self.screens) if s.contains(x, y)), None)
        if index is None:
            return
        ax, ay = self._angle_to(face, *self.screens[index].point_mm(x, y))
        look = self.direction(face)
        if math.hypot(ax - look[0], ay - look[1]) > 30:
            return                                        # looking elsewhere, or misread
        away = np.zeros(len(self._others))
        if index in self._others:
            # Moving a screen by one gap changes the angle to it by this much.
            away[self._others.index(index)] = -math.degrees(_GAP_MM / face.pos[2])
        noise = _NOISE * (0.7 + 0.3 * face.pos[2] / 1000)
        rx, ry = self._readings(face)
        self._x.learn(np.concatenate([rx, away]), ax, noise)
        self._y.learn(np.concatenate([ry, away]), ay, noise)
        self._belief.told(index)

    # -- remembering ------------------------------------------------------
    def _key(self) -> str:
        """What was learned only holds for one arrangement of screens."""
        return "|".join(f"{s.name}:{s.rect}" for s in self.screens)

    def save(self) -> None:
        if self._file is None:
            return
        self._file.parent.mkdir(exist_ok=True)
        # In one go: PALMS may be on its way out, and half a file would be worth nothing.
        new = self._file.with_suffix(".new")
        new.write_text(json.dumps({"screens": self._key(), "axes": [
            {"seen": a.seen.tolist(), "pull": a.pull.tolist(), "mean": a.mean.tolist(),
             "off": a.off}
            for a in (self._x, self._y)]}), encoding="utf-8")
        new.replace(self._file)

    def _load(self) -> None:
        if self._file is None or not self._file.exists():
            return
        try:
            data = json.loads(self._file.read_text(encoding="utf-8"))
            if data["screens"] != self._key():
                return
            for axis, old in zip((self._x, self._y), data["axes"]):
                axis.off = float(old["off"])
                axis.seen, axis.pull, axis.mean = (np.array(old[k]) for k in
                                                   ("seen", "pull", "mean"))
        except (OSError, ValueError, KeyError):
            return                                        # start fresh
