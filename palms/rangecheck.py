"""Can PALMS follow you across the room? About 45 seconds at each distance.

    python -m palms range-check           1 and 2 m
    python -m palms range-check --at 3    only this

You do what the big screen says. It measures how often your hand is found, still
and moving, whether its shape is read correctly, and whether PALMS can tell which
screen you are looking at. The looks are kept as a first lesson for
:class:`palms.screens.Look`.

Only numbers are saved (data/range-check-*.json): positions, never pictures.
"""

from __future__ import annotations

import json
import math
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from palms import config, system
from palms.config import DATA
from palms.screens import Look, beeps, read_screens, typical
from palms.shapes import Shape, Steady, classify, measure
from palms.system.kinds import Screen
from palms.tracker import KNUCKLES, FaceSeen, Feed, HandSeen, Observation

DISTANCES = (1, 2)                               # metres: many a room ends there
MODES = ((1920, 1080), (1280, 720))              # camera sizes to compare for delay
PASS = {"found": 0.95, "shape": 0.90, "screen": 0.90}

_CLOSE_ENOUGH = 0.25                             # metres short of the asked distance
# Seconds from a prompt until what is seen counts. People need about a second to
# read it and move, the slow ones a second and a half, and PALMS itself waits for
# a steady look before it changes screens.
_SETTLE = {"look": 1.7, "shape": 1.5, "move": 1.2, "throw": 0.0}


@dataclass(frozen=True)
class Step:
    kind: str                                    # "look", "shape", "move" or "throw"
    say: str
    hint: str = ""
    want: str = ""                               # the shape's or screen's name
    screen: int = -1
    seconds: float = 2.9


_SHAPES = [
    (Shape.PALM, "Open hand", "fingers spread, palm to the camera"),
    (Shape.POINT, "Point up", "one finger up"),
    (Shape.TWO, "Two fingers", "like a peace sign"),
    (Shape.PINCH, "Pinch: first finger", "thumb touches your first finger"),
    (Shape.PINCH_MIDDLE, "Pinch: middle finger", "thumb touches your middle finger"),
    (Shape.THUMB, "Thumbs up", ""),
    (Shape.FIST, "Fist", "hold it"),
]
# The fingers that make each shape, thumb 0 to little finger 4: drawn brighter.
_FINGERS = {"open palm": (0, 1, 2, 3, 4), "point": (1,), "two fingers": (1, 2),
            "pinch": (0, 1), "middle pinch": (0, 2), "thumbs up": (0,), "fist": ()}
# And which of :mod:`palms.pictures` shows it.
_DRAWN = {"open palm": "open", "point": "point", "two fingers": "two", "pinch": "pinch",
          "middle pinch": "middle", "thumbs up": "thumb", "fist": "fist"}


def steps(screens: Sequence[Screen]) -> List[Step]:
    """What is asked at each distance."""
    looks = [Step("look", "Look at the dot", "", s.device, i, 2.6)
             for _ in range(3) for i, s in enumerate(screens)] if len(screens) > 1 else []
    shapes = [Step("shape", say, hint, shape.value) for shape, say, hint in _SHAPES]
    follow = Step("move", "Follow the ball", "point, and move your whole hand along", "point",
                  -1, 5.0)
    return [*looks, *shapes[:2], follow, *shapes[2:],
            Step("throw", "Throw it away!", "fling your fist to the side and open it", "fist",
                 -1, 2.8)]


def ball(seconds: float) -> float:
    """Where the ball to follow is, -1 (left) to 1: slow at first, then faster."""
    return math.sin(2 * math.pi * (0.30 * seconds + 0.08 * seconds ** 2))


# -- what was seen, as plain numbers ----------------------------------------
def raised_hand(seen: Observation) -> Optional[HandSeen]:
    """The hand being shown: the highest one, if it is up at all."""
    if not seen.hands:
        return None
    hand = min(seen.hands, key=lambda h: h.px[:, 1].mean())
    if seen.face and hand.px[:, 1].mean() > seen.face.centre[1] + 0.45 * seen.face.px_per_m:
        return None
    return hand


def record(seen: Observation, stage: int, step: int, what: Step, measured: bool) -> Dict[str, Any]:
    hand, face = raised_hand(seen), seen.face
    return {
        "stage": stage, "step": step, "kind": what.kind, "want": what.want,
        "measured": measured, "t": round(seen.t, 4), "fps": seen.fps,
        "busy_ms": round(seen.busy_ms, 1), "light": round(seen.light, 1), "size": seen.size,
        "hand": hand and {"id": hand.id, "right": hand.right, "score": round(hand.score, 3),
                          "px_per_m": round(hand.px_per_m, 1), "guessed": hand.guessed,
                          "px": hand.px.round(1).tolist(), "world": hand.world.round(4).tolist()},
        "face": face and {"t": round(face.t, 4), "centre": face.centre, "px_per_m": face.px_per_m,
                          "pos": face.pos.round(1).tolist(), "head": face.head, "iris": face.iris,
                          "gaze": face.gaze, "eyes_open": round(face.eyes_open, 3)},
    }


def hand_of(row: Dict[str, Any]) -> Optional[HandSeen]:
    h = row["hand"]
    return h and HandSeen(h["id"], h["right"], np.array(h["px"]), np.array(h["world"]),
                          h["score"], h["px_per_m"], h.get("guessed", False))


def face_of(row: Dict[str, Any]) -> Optional[FaceSeen]:
    f = row["face"]
    return f and FaceSeen(tuple(f["centre"]), f["px_per_m"], np.array(f["pos"]),
                          tuple(f["head"]) if f["head"] else None, tuple(f["iris"]),
                          tuple(f["gaze"]), f["eyes_open"], f["t"])


def earlier(folder: Path) -> List[Dict[str, Any]]:
    """The rows of every range check made so far. They serve as lessons for the next.

    A file may name steps that somebody was too "late" for: those teach nothing.
    """
    rows: List[Dict[str, Any]] = []
    for file in sorted(folder.glob("range-check-*.json")):
        try:
            saved = json.loads(file.read_text(encoding="utf-8"))
            old, late = saved["rows"], [tuple(step) for step in saved.get("late", ())]
        except (OSError, ValueError, KeyError):
            continue
        times: Dict[Tuple[int, int], List[float]] = {}
        for r in old:
            times.setdefault((r["stage"], r["step"]), []).append(r["t"])
        for r in old:
            first, last = (times[r["stage"], r["step"]][i] for i in (0, -1))
            # Others than those of today may have had shorter steps.
            r["measured"] = r["t"] - first > min(_SETTLE[r["kind"]], 0.75 * (last - first))
        rows += [r for r in old if (r["stage"], r["step"]) not in late]
    return rows


# -- judging it -------------------------------------------------------------
def judge(rows: List[Dict[str, Any]], screens: Sequence[Screen], asked: Sequence[float] = (),
          lessons: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """One line of results per distance.

    Shapes and screens are judged by what the app would act on: the settled
    shape, and the screen :class:`Look` has settled on. ``lessons`` are rows of
    earlier checks.
    """
    out = []
    for stage in sorted({r["stage"] for r in rows}):
        everything = [r for r in rows if r["stage"] == stage]
        here = [r for r in everything if r["measured"]]
        shown = [r for r in here if r["kind"] == "shape"]
        read = [r for r in shown if r["hand"] and not r["hand"].get("guessed")]
        far = [r["face"]["pos"][2] / 1000 for r in here if r["face"]]
        settled = _settled([r for r in everything if r["kind"] in ("shape", "move")])
        moving = [r for r in here if r["kind"] == "move"]
        out.append({
            "stage": stage, "asked": asked[stage] if stage < len(asked) else None,
            "metres": float(np.median(far)) if far else 0.0,
            "face": _share(r["face"] and r["face"]["head"] for r in here),
            "found": len(read) / len(shown) if shown else 0.0,
            "shape": _share(settled[r["t"]].value == r["want"] for r in read),
            "shapes": {s.value: _share(settled[r["t"]] is s for r in read if r["want"] == s.value)
                       for s, *_ in _SHAPES},
            "single": _share(classify(measure(hand_of(r))).value == r["want"] for r in read),
            "steady_mm": _steadiness([r for r in read if r["want"] == Shape.POINT.value]),
            "moving": _share(r["hand"] for r in moving),
            "moving_read": _share(r["hand"] and not r["hand"].get("guessed") for r in moving),
            "moving_speed": _fastest(moving, 0.1)["speed"],
            **_looks(rows, stage, screens, lessons),
            "throw": _fastest([r for r in everything if r["kind"] == "throw"], 0.45),
            "fps": float(np.median([r["fps"] for r in here])) if here else 0.0,
            "busy_ms": float(np.median([r["busy_ms"] for r in here])) if here else 0.0,
            "light": float(np.median([r["light"] for r in here])) if here else 0.0,
        })
    return out


def _settled(rows: List[Dict[str, Any]]) -> Dict[float, Shape]:
    """The settled shape at each moment."""
    steady, out = Steady(), {}
    for r in rows:
        if r["hand"]:
            steady.update(hand_of(r), r["t"])
        out[r["t"]] = steady.shape
    return out


def _share(values) -> float:
    values = [bool(v) for v in values]
    return float(np.mean(values)) if values else 0.0


def _steadiness(rows: List[Dict[str, Any]]) -> float:
    """How much a still hand seems to shake, in mm, ignoring slow drift."""
    if len(rows) < 8:
        return float("nan")
    # One size for all: the size reading wobbles by a percent, which at the far
    # side of the picture would look like a shake of 20 mm.
    at = np.array([np.array(r["hand"]["px"])[list(KNUCKLES)].mean(0) for r in rows]) * 1000 \
        / np.median([r["hand"]["px_per_m"] for r in rows])
    x = np.arange(len(at))
    left = at - np.stack([np.polyval(np.polyfit(x, at[:, k], 2), x) for k in (0, 1)], 1)
    return float(np.sqrt((left ** 2).sum(1).mean()))


def _fastest(rows: List[Dict[str, Any]], bridge: float) -> Dict[str, float]:
    """Top speed seen (m/s), and the share of time the hand was lost.

    A gap of up to ``bridge`` seconds counts as one straight move.
    """
    hands = [(r["t"], np.array(r["hand"]["px"])[list(KNUCKLES)].mean(0), r["hand"]["px_per_m"])
             for r in rows if r["hand"]]
    speeds = [np.linalg.norm(b[1] - a[1]) / b[2] / (b[0] - a[0])
              for a, b in zip(hands, hands[1:]) if 0 < b[0] - a[0] < bridge]
    return {"speed": float(max(speeds, default=0.0)),
            "lost": 1 - _share(r["hand"] for r in rows) if rows else 1.0}


def _looks(rows, stage: int, screens: Sequence[Screen], lessons=()) -> Dict[str, Any]:
    """How often PALMS is on the right screen: having learned nothing yet, having
    learned at other distances only, and as it will be after this check. For the
    last, each round is judged with every look but its own as a lesson."""
    looks = [r for r in rows if r["kind"] == "look"]
    here = [r for r in looks if r["stage"] == stage]
    index = {s.device: i for i, s in enumerate(screens)}
    elsewhere = [r for r in looks if r["stage"] != stage] + list(lessons)

    def judged(taught: Sequence[Dict[str, Any]], rounds=None) -> Dict[int, List[bool]]:
        look, right = Look(screens), {}
        teach(look, taught, screens)
        for r in here:
            now = look.update(face_of(r) if r["face"] else None, r["t"])
            if r["measured"] and (rounds is None or r["step"] // len(screens) == rounds):
                right.setdefault(r["step"], []).append(now == index[r["want"]])
        return right

    after: Dict[int, List[bool]] = {}
    for n in sorted({r["step"] // len(screens) for r in here}):
        after.update(judged(elsewhere + [r for r in here if r["step"] // len(screens) != n], n))
    every = [_share(v for step in right.values() for v in step)
             for right in (judged([]), judged(elsewhere), after)]
    return {"screen_untaught": every[0], "screen_elsewhere": every[1], "screen": every[2],
            "looks": (sum(bool(np.mean(step) > 0.5) for step in after.values()), len(after))}


def teach(look: Look, rows, screens: Sequence[Screen]) -> None:
    """Use recorded looks as lessons: each dot was in the middle of its screen.

    One look is one lesson, however many pictures were taken of it.
    """
    by_name, looks = {s.device: s for s in screens}, {}
    for r in rows:
        if r["kind"] == "look" and r["measured"] and r["want"] in by_name \
                and r["face"] and r["face"]["head"]:
            looks.setdefault((r["stage"], r["step"], r["want"], round(r["t"] / 5)), []).append(r)
    for (_, _, name, _), rs in looks.items():
        s = by_name[name]
        look.learn(typical([face_of(r) for r in rs]), (s.rect[0] + s.rect[2]) / 2,
                   (s.rect[1] + s.rect[3]) / 2)
    look.begin()


def table(results: List[Dict[str, Any]]) -> List[List[str]]:
    rows = [["Asked", "You were at", "Hand found", "Right shape", "Right screen",
             "While moving", "Throw", "Delay"]]
    for r in results:
        rows.append([f"{r['asked']} m" if r.get("asked") else "", f"{r['metres']:.1f} m",
                     f"{r['found']:.0%}", f"{r['shape']:.0%}", f"{r['screen']:.0%}",
                     f"{r['moving']:.0%}", f"{r['throw']['speed']:.1f} m/s",
                     f"{r['busy_ms']:.0f} ms"])
    return rows


def passed(result: Dict[str, Any]) -> bool:
    """Good enough at this distance, and measured where it was meant to be?"""
    there = not result.get("asked") or result["metres"] > result["asked"] - _CLOSE_ENOUGH - 0.1
    return there and all(result[k] >= least for k, least in PASS.items())


# -- the screens the user sees ----------------------------------------------
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10),
         (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (0, 17),
         (17, 18), (18, 19), (19, 20)]


def _beep(pitch: int) -> None:
    system.beep(pitch, 110)


class Check:
    """Runs the steps. The boards draw what this says."""

    def __init__(self, screens: Sequence[Screen], distances: Sequence[int] = DISTANCES,
                 folder: Path = DATA, clock=time.perf_counter, beep=_beep) -> None:
        self.folder, self.clock, self.beep = folder, clock, beep
        self.screens, self.distances = list(screens), list(distances)
        self.steps = steps(screens)
        self.lessons = earlier(folder)
        self.rows: List[Dict[str, Any]] = []
        self.walk: List[Dict[str, Any]] = []      # what was seen between distances
        self.results: Optional[List[Dict[str, Any]]] = None
        self.delay: Dict[str, Optional[float]] = {}
        self.white: Optional[bool] = None         # the delay test is on; screen white or not
        self.seen: Optional[Observation] = None
        self.problem = ""
        self.stage, self.step = 0, -1             # step -1: walking to the spot
        self.began = clock()
        self.held = 0.0                           # how far the raised hand has got, 0 to 1
        self._up_since: Optional[float] = None
        self._farthest, self._last = 0.0, False
        self._news = threading.Lock()
        self._queue: List[Observation] = []

    # Called from the feed's thread.
    def take(self, seen: Observation) -> None:
        with self._news:
            self._queue.append(seen)

    def fail(self, message: str) -> None:
        self.problem = message

    @property
    def now(self) -> Optional[Step]:
        return self.steps[self.step] if 0 <= self.step < len(self.steps) else None

    @property
    def metres(self) -> Optional[float]:
        return self.seen.face.pos[2] / 1000 if self.seen and self.seen.face else None

    def tick(self) -> None:
        with self._news:
            queue, self._queue = self._queue, []
        t = self.clock()
        for seen in queue:
            self.seen = seen
            if seen.blocked:
                self.problem = "The camera is covered. Switch its privacy shutter off."
            elif self.problem:
                self.problem = ""
            if self.now:
                self.rows.append(record(seen, self.stage, self.step, self.now,
                                        seen.t - self.began > _SETTLE[self.now.kind]))
            elif self.results is None and seen.frame % 3 == 0:
                far = self.metres
                self.walk.append({"stage": self.stage, "t": round(seen.t, 2), "metres": far,
                                  "hands": len(seen.hands), "up": raised_hand(seen) is not None,
                                  "light": round(seen.light, 1), "fps": seen.fps})
        if self.results is not None or self.problem:
            self.began = t
        elif self.now is None:
            self._walk(t)
        elif t - self.began >= self.now.seconds:
            self.step, self.began = self.step + 1, t
            if self.step >= len(self.steps):
                self._next_stage(t)
            else:
                self.beep(self._pitch(self.now))

    def _pitch(self, step: Step) -> int:
        """See :func:`palms.screens.beeps`: no need to see where the dot is."""
        if step.kind != "look":
            return 850
        return round(480 * 2.6 ** beeps(self.screens)[0][step.screen])

    def advice(self) -> Tuple[str, bool]:
        """What to tell someone walking to the spot, and whether they are there."""
        goal, far = self.distances[min(self.stage, len(self.distances) - 1)], self.metres
        if far is None:
            return "I can't see you yet", False
        if far < goal - _CLOSE_ENOUGH:
            return f"You are at {far:.1f} m: step back {goal - far:.1f} m", False
        if far > goal + 0.6:
            return f"You are at {far:.1f} m: come {far - goal:.1f} m closer", False
        return "Good! Raise your open right hand", True

    def _walk(self, t: float) -> None:
        """Wait for the user to be in place with a hand up. Nowhere else will do."""
        goal, far = self.distances[self.stage], self.metres
        there = self.advice()[1]
        # Not every room is that deep. As far back as it goes will do, as long as
        # that is well beyond what was measured already; it is then the last one.
        cramped = far is not None and not there and \
            max(self._farthest + 0.4, 0.75 * goal, 1.0) < far < goal
        need = 0.8 if there else 5.0 if cramped else None
        up = self.seen is not None and raised_hand(self.seen) is not None
        if need is None or not up:
            self._up_since, self.held = None, 0.0
        else:
            self._up_since = self._up_since or t
            self.held = min(1.0, (t - self._up_since) / need)
        if self.held >= 1.0:
            self._last, self.held, self._up_since = cramped, 0.0, None
            self.step, self.began = 0, t
            self.beep(self._pitch(self.now))
        elif t - self.began > 150 and self.rows:
            self._finish()

    def _next_stage(self, t: float) -> None:
        far = [r["face"]["pos"][2] / 1000 for r in self.rows
               if r["stage"] == self.stage and r["face"]]
        self._farthest = max(self._farthest, float(np.median(far)) if far else 0.0)
        self.stage, self.step, self.began = self.stage + 1, -1, t
        self.beep(1050)
        if self.stage >= len(self.distances) or self._last:
            self._finish()

    def _finish(self) -> None:
        self.made = time.strftime("%Y%m%d-%H%M")
        self.save()                                       # first of all: it took someone's time
        self.results = judge(self.rows, self.screens, self.distances, self.lessons)
        self.save()
        file = self.folder / "look.json"
        file.unlink(missing_ok=True)                      # made afresh from all checks
        look = Look(self.screens, file)
        teach(look, [*self.lessons, *self.rows], self.screens)
        look.save()

    def stop_early(self) -> bool:
        """Keep the distances that are complete. False if there are none."""
        self.rows = [r for r in self.rows if r["stage"] < self.stage]
        if self.rows:
            self._finish()
        return bool(self.rows)

    def save(self) -> None:
        self.folder.mkdir(exist_ok=True)
        (self.folder / f"range-check-{self.made}.json").write_text(json.dumps({
            "made": self.made, "results": self.results, "delay_ms": self.delay,
            "walk": self.walk, "rows": self.rows}), encoding="utf-8")


def measure_delay(blink, pause, feed=Feed, clock=time.perf_counter,
                  modes: Sequence[Tuple[int, int]] = MODES) -> Dict[str, Optional[float]]:
    """Milliseconds from something happening in the room to PALMS knowing it.

    The screen by the camera blinks in an irregular rhythm, the room gets a little
    brighter each time, and the tracker's own brightness reading shows how late
    that rhythm comes through. This is the whole chain: screen, camera, system,
    tracking. ``blink(True or False)`` sets the screen, ``pause(seconds)`` keeps
    the window alive meanwhile. None where the rhythm cannot be made out.
    """
    out: Dict[str, Optional[float]] = {}
    for width, height in modes:
        seen: List[Observation] = []
        source = feed(seen.append, lambda _message: None, width=width, height=height,
                      eager=True).start()
        for _ in range(100):                              # the tracker needs a moment
            if len(seen) > 12:
                break
            pause(0.1)
        # Slower than three flashes a second: faster ones are bad for some people.
        rhythm, flips = np.random.default_rng(5).uniform(0.24, 0.44, 36), []
        for i, seconds in enumerate(rhythm):
            flips.append(clock())
            blink(i % 2 == 0)
            pause(float(seconds))
        blink(False)
        pause(0.4)
        source.stop()
        late = _lateness(flips, [o for o in list(seen) if o.t > flips[0] - 0.5])
        out[f"{width}x{height}"] = late and round(late, 1)
    return out


def _lateness(flips: Sequence[float], seen: Sequence[Observation]) -> Optional[float]:
    """How late, in ms, the rhythm of ``flips`` (on, off, on...) shows in the brightness."""
    if len(seen) < 100:
        return None
    t, light = np.array([o.t for o in seen]), np.array([o.light for o in seen])
    near = np.exp(-((t[:, None] - t[None]) / 0.35) ** 2)          # slow changes are not it
    near /= near.sum(1, keepdims=True)

    def shape(x: np.ndarray) -> np.ndarray:
        x = x - near @ x
        return x / max(float(np.linalg.norm(x)), 1e-9)

    signal, late = shape(light), np.arange(0.0, 0.5, 0.002)
    fit = np.array([shape((np.searchsorted(flips, t - d) % 2).astype(float)) @ signal for d in late])
    best = int(fit.argmax())
    away = np.abs(late - late[best]) > 0.12
    # Chance alone gives about 1 / sqrt(pictures). Ask for much more, and for one clear peak.
    if fit[best] < 5 / math.sqrt(len(seen)) or fit[best] < 1.5 * fit[away].max():
        return None
    return float(late[best] * 1000 + np.median([o.busy_ms for o in seen]))


def _board(check: Check, screen: Screen, index: int, main: bool):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
    from PySide6.QtWidgets import QWidget

    from palms import pictures

    ink, soft, glow, warn = (QColor(c) for c in ("#e8f6fb", "#7f9aa6", "#35d6ff", "#ffb347"))

    class Board(QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle("PALMS range check")
            self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
            left, top, right, bottom = screen.rect
            self.setGeometry(left, top, right - left, bottom - top)
            self.unit = (bottom - top) / 1080

        def keyPressEvent(self, event) -> None:
            if event.key() == Qt.Key_Escape:
                for window in check.boards:
                    window.close()

        # -- drawing ------------------------------------------------------
        def text(self, p, x, y, w, h, words, size, colour=ink, bold=False,
                 flags=Qt.AlignHCenter | Qt.AlignVCenter) -> None:
            u, font = self.unit, QFont(system.FONT)
            box, how = QRectF(x * u, y * u, w * u, h * u), int(flags | Qt.TextWordWrap)
            font.setWeight(QFont.DemiBold if bold else QFont.Normal)
            font.setPixelSize(max(int(size * u), 1))
            # The fonts of some systems are wider than those of others: smaller, until it fits.
            while font.pixelSize() > 20 * u and \
                    QFontMetricsF(font).boundingRect(box, how, words).height() > box.height():
                font.setPixelSize(int(0.94 * font.pixelSize()))
            p.setFont(font)
            p.setPen(colour)
            p.drawText(box, how, words)

        def bar(self, p, wide, y, done) -> None:
            u = self.unit
            p.setPen(Qt.NoPen)
            for part, colour in ((1.0, QColor("#12303b")), (min(1.0, done), glow)):
                p.setBrush(colour)
                p.drawRoundedRect(QRectF((wide / 2 - 400) * u, y * u, 800 * part * u, 18 * u),
                                  9 * u, 9 * u)

        def paintEvent(self, _event) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.fillRect(self.rect(), QColor("#05090d"))
            wide = self.width() / self.unit
            step = check.now
            if check.white is not None:
                if screen.has_camera:
                    p.fillRect(self.rect(), QColor("white" if check.white else "black"))
                elif main:
                    self.text(p, 0, 300, wide, 200, "Thank you! You can sit down.", 92, ink, True)
                    self.text(p, 0, 500, wide, 160, "Measuring the delay now. "
                              "The other screen blinks for half a minute.", 54, soft)
            elif check.results is not None:
                if main:
                    self.show_results(p, wide)
            elif check.problem:
                if main:
                    self.text(p, 160, 300, wide - 320, 420, check.problem, 72, warn, True)
            elif step is not None and step.kind == "look":
                if step.screen == index:
                    self.dot(p)
                elif main:
                    self.text(p, 0, 420, wide, 240, "Look at the dot on the other screen", 72, soft)
            elif main:
                self.distances(p, wide)
                if step is None:
                    self.walk(p, wide)
                else:
                    self.prompt(p, wide, step)
            p.end()

        def dot(self, p) -> None:
            u, c = self.unit, QPointF(self.width() / 2, self.height() / 2)
            p.setPen(QPen(glow, 8 * u))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, 120 * u, 120 * u)
            p.setBrush(glow)
            p.drawEllipse(c, 52 * u, 52 * u)
            self.text(p, 0, 720, self.width() / u, 120, "Look here", 76, ink, True)

        def distances(self, p, wide) -> None:
            for i, metres in enumerate(check.distances):
                on = i == check.stage
                x = wide / 2 - 90 * len(check.distances) + i * 180
                self.text(p, x, 30, 180, 70, f"{metres} m", 46, glow if on else soft, on)

        def walk(self, p, wide) -> None:
            """Getting into place: how far to go, then a raised hand."""
            words, there = check.advice()
            self.text(p, 60, 130, wide - 120, 130,
                      f"Stand about {check.distances[check.stage]} m from the camera", 84, ink, True)
            self.text(p, 60, 270, wide - 120, 150, words, 100, glow if there else warn, True)
            self.bar(p, wide, 440, check.held)
            self.text(p, 60, 480, wide - 120, 150,
                      "Can't go back any further? Stay there and keep your hand up for 5 seconds." +
                      ("\nHigh beep: look at the {} screen. Low beep: look at the {} one."
                       .format(*beeps(check.screens)[1:]) if len(check.boards) > 1 else ""), 44, soft)
            self.pair(p, wide, 670, "open palm")

        def prompt(self, p, wide, step) -> None:
            self.text(p, 60, 110, wide - 120, 190, step.say, 140, ink, True)
            self.text(p, 60, 300, wide - 120, 90, step.hint, 60, soft)
            seconds = check.clock() - check.began
            self.bar(p, wide, 420, seconds / step.seconds)
            if step.kind == "move":
                u = self.unit
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawEllipse(QPointF((wide / 2 + 700 * ball(seconds)) * u, 540 * u), 46 * u, 46 * u)
            self.pair(p, wide, 640, step.want)

        def pair(self, p, wide, y, shape) -> None:
            """The hand to copy, next to the hand as PALMS sees it."""
            size = 330
            left, right = wide / 2 - size - 60, wide / 2 + 60
            points = pictures.points(_DRAWN[shape]) / 99
            self.frame(p, left, y, size, "Do this", soft)
            points = points * 0.74 * size + (left + 0.13 * size, y + 0.13 * size)
            self.bones(p, points, soft, 14)
            for finger in _FINGERS[shape]:
                first = 1 + 4 * finger
                self.bones(p, points, glow, 17, [(i, i + 1) for i in range(first, first + 3)])
            found = raised_hand(check.seen) if check.seen else None
            self.frame(p, right, y, size, "No hand seen" if found is None else
                       f"I see: {classify(measure(found)).value}", soft if found is None else glow)
            if found is not None:
                low, high = found.px.min(0), found.px.max(0)
                scale = 0.74 * size / max(float((high - low).max()), 1.0)
                # Mirrored, so that it moves like a mirror.
                self.bones(p, (found.px - (low + high) / 2) * (-scale, scale)
                           + (right + size / 2, y + size / 2), glow, 7)

        def frame(self, p, x, y, size, words, colour) -> None:
            u = self.unit
            p.setPen(QPen(colour, 3 * u))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(x * u, y * u, size * u, size * u), 24 * u, 24 * u)
            self.text(p, x - 50, y + size + 4, size + 100, 60, words, 42, colour)

        def bones(self, p, at, colour, thick, which=BONES) -> None:
            u = self.unit
            p.setPen(QPen(colour, thick * u, Qt.SolidLine, Qt.RoundCap))
            for a, b in which:
                p.drawLine(QPointF(*(at[a] * u)), QPointF(*(at[b] * u)))

        def show_results(self, p, wide) -> None:
            self.text(p, 0, 90, wide, 120, "Done. Thank you!", 92, ink, True)
            rows = table(check.results)
            across, least = (wide - 100) / len(rows[0]), {2: "found", 3: "shape", 4: "screen"}
            for r, row in enumerate(rows):
                for c, cell in enumerate(row):
                    colour = soft if r == 0 else ink
                    if r and c in least:
                        k = least[c]
                        colour = glow if check.results[r - 1][k] >= PASS[k] else warn
                    self.text(p, 50 + c * across, 280 + r * 110, across, 100, cell,
                              36 if r == 0 else 52, colour, r > 0)
            known = [f"{mode.split('x')[1]}p: {ms:.0f} ms" for mode, ms in check.delay.items() if ms]
            if known:
                self.text(p, 0, 820, wide, 80, "Whole delay, room to PALMS   " + "   ".join(known),
                          44, glow)
            self.text(p, 0, 930, wide, 90, "This closes by itself.", 42, soft)

    return Board()


def _open(distances: Sequence[int]):
    """(the Qt app, the check with its boards showing)"""
    from palms import offline

    system.prepare()
    offline.enforce()
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv[:1])
    system.introduce(app)
    screens = read_screens()
    check = Check(screens, distances)
    # Prompts go on the biggest screen: they are read from across the room.
    biggest = max(range(len(screens)), key=lambda i: screens[i].size_mm[0])
    check.boards = [_board(check, s, i, i == biggest) for i, s in enumerate(screens)]
    for board in check.boards:
        system.cover(board)
    system.come_forward(check.boards[biggest])
    return app, check


def _blink_test(app, check: Check) -> Dict[str, Optional[float]]:
    def pause(seconds: float) -> None:
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            app.processEvents()
            time.sleep(0.002)

    def blink(white: bool) -> None:
        check.white = white
        for board in check.boards:
            board.repaint()                               # now, not at the next chance

    try:
        return measure_delay(blink, pause)
    finally:
        check.white = None


def delay() -> int:
    """Only the blink test: nobody has to stand anywhere."""
    app, check = _open(DISTANCES)
    print("Whole delay in ms:", _blink_test(app, check))
    return 0


def main(distances: Sequence[int] = DISTANCES) -> int:
    from PySide6.QtCore import QTimer

    app, check = _open(distances)
    feed = Feed(check.take, check.fail, eager=True, **config.read().feed).start()

    def tick() -> None:
        check.tick()
        for board in check.boards:
            board.update()
        if check.results is not None:
            app.quit()

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(33)
    app.exec()
    timer.stop()
    feed.stop()
    if check.results is None:                             # Esc was pressed
        if not check.stop_early():
            print("Stopped before the first distance was complete; nothing saved.")
            return 1
        report(check)
        return 0

    check.delay = _blink_test(app, check)
    check.save()
    for board in check.boards:
        board.update()
    QTimer.singleShot(25_000, app.quit)
    app.exec()
    report(check)
    return 0


def report(check: Check) -> None:
    for row in table(check.results):
        print("  ".join(f"{cell:>12}" for cell in row))
    for r in check.results:
        print(f"{r['metres']:.1f} m: {'passed' if passed(r) else 'NOT passed'}.  "
              + "  ".join(f"{name} {share:.0%}" for name, share in r["shapes"].items()))
    print("Whole delay:", check.delay)
