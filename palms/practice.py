"""Learn the gestures, and see how well PALMS understands yours. About a quarter of an hour.

    python -m palms practice
    python -m palms practice --only throw swipe
    python -m palms practice --only speed

PALMS runs as always, but a click, a throw or a key gets no further than the targets and
windows that are made for this. Nothing of yours can be clicked or closed: only the cursor
is the real one.

What it sees and does is written down (data/practice-*.json.gz), to find out what goes wrong
and why: positions, never pictures.
"""

from __future__ import annotations

import gzip
import json
import math
import os
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QWidget

from palms import config, pictures, screens, system
from palms.app import Palms, run
from palms.hud import DARK, GLOW, INK, SOFT, WARN, unit
from palms.shapes import Shape, classify, measure
from palms.system.kinds import Rect, Screen, Window
from palms.tracker import FaceSeen, HandSeen, Observation

GOOD = QColor("#3ddc84")
# What each gesture is called, what to do for it, and which of palms.pictures shows it. One
# line for each part: where its owner has got to is lit up.
KINDS: Dict[str, Tuple[str, str, str]] = {
    "point": ("Point", "One finger up. Put the ring into the circle.", "point"),
    "click": ("Click", "Thumb and first finger touch, briefly.", "click"),
    "double": ("Double-click", "The same twice, quickly.", "double"),
    "right": ("Right-click", "Open hand. Then thumb and MIDDLE finger, briefly.", "right"),
    "middle": ("Middle-click", "Open hand. Then thumb and RING finger, briefly.", "middle"),
    "drag": ("Drag", "Pinch the ball and bring it into the circle.", "drag"),
    "scroll": ("Scroll", "Two fingers up. Bright line into the frame.", "scroll"),
    "throw": ("Throw it away", "Open hand, then a fist.\nThrow it aside, and open.", "throw"),
    "catch": ("Throw it, then catch it", "Open hand, then a fist.\nThrow it aside, and open.\n"
              "At once, a fist again!", "catch"),
    "carry": ("Carry it over", "Open hand, then a fist.\nKeep it. Look at the {other}.\n"
              "Open your hand.", "carry"),
    "larger": ("Make it large", "Both hands open, near each other.\nTwo fists.\n"
               "Pull them apart.", "larger"),
    "away": ("Put it away", "Both hands open, far apart.\nTwo fists.\n"
             "Push them together.", "away"),
    "bigger": ("Zoom in", "Both hands open, near each other.\nPinch with both.\n"
               "Pull them apart.", "bigger"),
    "smaller": ("Zoom out", "Both hands open, far apart.\nPinch with both.\n"
                "Push them together.", "smaller"),
    "swipe": ("Another app", "Sweep your open hand aside, quickly.", "swipe"),
    "all windows": ("All windows", "Sweep your open hand up, quickly.", "all windows"),
    "play": ("Play or pause", "Thumbs-up.\nNow open your hand.", "play"),
    "louder": ("Louder", "Thumbs-up, lean it to the right, hold it.", "volume"),
    "quieter": ("Quieter", "Thumbs-up, lean it to the left, hold it.", "quieter"),
    "next": ("Next track", "Thumbs-up, flick it to the right and back.", "track"),
    "previous": ("Track before", "Thumbs-up, flick it to the left and back.", "previous"),
    "rest": ("Rest", "Lower your hand. To go on, hold it up, open.", "lower"),
    "speed": ("Your speed", "One finger up. Put the ring into the circle.", "point"),
    "free": ("Now forget PALMS", "Sit down, talk, drink, look around. Please do no gesture on "
             "purpose.", "lower"),
}
FASTER = 1.6                             # the other speed of the cursor that "speed" tries
_ROUND = ((0.25, 0.55), (0.70, 0.80), (0.25, 0.80), (0.70, 0.55))        # its circles, all as far
_WINDOWS = ("throw", "catch", "carry", "larger", "away")


@dataclass(frozen=True)
class Step:
    kind: str
    screen: int = 0                      # where it takes place
    at: Tuple[float, float] = (0.5, 0.66)        # and where there, from 0 to 1
    wide: int = 90                       # pixels: the circle to hit
    seconds: float = 14.0                # until the next one comes anyway
    speed: float = 1.0                   # of the cursor


def program(where: Sequence[Screen], rng: np.random.Generator, only: Sequence[str] = (),
            free: float = 120.0) -> List[Step]:
    """All steps, in the order in which people learn them best."""
    a = max(range(len(where)), key=lambda i: where[i].size_mm[0])
    b = next((i for i in range(len(where)) if i != a), a)
    # Which screen, and how large the circles are: 36 pixels are a small button.
    plan = [("point", (a, b, a, b), (90,)), ("click", (a, a, b, b, a, b, a, b), (90, 60, 90, 60, 36, 36)),
            ("rest", (a,), (0,)), ("double", (a, b, b, a), (60,)), ("right", (a, a, b, b), (90,)),
            ("middle", (a, b, a, b), (90,)), ("rest", (a,), (0,)), ("drag", (a, b, a, b), (90,)),
            ("scroll", (a, a, b, b), (0,)), ("rest", (a,), (0,)), ("throw", (a, b, a, b), (0,)),
            ("carry", (b, a, b, a) if a != b else (), (0,)), ("catch", (a, b, a), (0,)),
            ("rest", (a,), (0,)), ("larger", (a, b, a), (0,)), ("away", (a, b, a), (0,)),
            ("bigger", (a, a), (0,)), ("smaller", (a, a), (0,)), ("rest", (a,), (0,)),
            ("swipe", (a,) * 4, (0,)), ("all windows", (a,) * 2, (0,)), ("play", (a,) * 3, (0,)),
            ("louder", (a, a), (0,)), ("quieter", (a, a), (0,)), ("next", (a,) * 2, (0,)),
            ("previous", (a,) * 2, (0,)), ("free", (a,), (0,))]
    if "speed" in only:
        plan.insert(-1, ("speed", (a,) * 20, (60,)))
    out = []
    for kind, on, sizes in plan:
        if only and kind not in (*only, "rest") or kind == "free" and not free:
            continue
        if kind == "rest" and (not out or out[-1].kind == "rest"):
            continue
        for i, screen in enumerate(on):
            at = (float(rng.uniform(0.15, 0.85)), float(rng.uniform(0.50, 0.88)))
            # The first one of each kind has to be read about, and some have several parts.
            long = (14.0 if i else 20.0) + (6.0 if "\n" in KINDS[kind][1] else 0.0)
            step = Step(kind, screen, at, sizes[i % len(sizes)], free if kind == "free" else long)
            if kind == "speed":
                # Five with each speed, then the other way round. The first is to get used to it.
                step = replace(step, at=_ROUND[i % 4], speed=(1.0, FASTER, FASTER, 1.0)[i // 5])
            out.append(step)
    while out and out[-1].kind == "rest":
        out.pop()
    return out


# -- instead of the real things ---------------------------------------------
class _Mouse:
    """The real cursor, but its buttons, its wheel and the keys only tell the practice."""

    def __init__(self, did) -> None:
        self._real, self._did = system.Cursor(), did
        self.place, self.where = self._real.place, self._real.where
        self.twice, self.follows = self._real.twice, self._real.follows

    def button(self, name: str, down: bool) -> None:
        self._did("button", name, down, self.where())

    def wheel(self, forwards: int, right: int) -> None:
        self._did("wheel", forwards, right)

    def zoom(self, forwards: int) -> None:
        self._did("zoom", forwards // 120)

    def key(self, name: str, down: bool) -> None:
        self._did("key", name, down)

    def overview(self) -> bool:
        self._did("key", "overview", True)
        return True


class _Sheets:
    """The windows to practise with, instead of those of other programs."""

    def __init__(self, did) -> None:
        self._did = did
        self.there: Dict[int, Tuple[str, Rect]] = {}      # on which screen, and where there

    def top(self, screen: Screen) -> Optional[Window]:
        for handle, (device, _) in reversed(list(self.there.items())):
            if device == screen.device:
                return Window(handle, os.getpid(), "Practice")
        return None

    def where(self, handle: int) -> Optional[Rect]:
        return self.there[handle][1] if handle in self.there else None

    def close(self, window: Window) -> None:
        self._did("window", "closed", window.handle, None)

    def carry(self, window: Window, screens: Sequence[Screen], to: Screen) -> None:
        self._did("window", "carried", window.handle, to.device)

    def maximise(self, window: Window) -> None:
        self._did("window", "larger", window.handle, None)

    def minimise(self, window: Window) -> None:
        self._did("window", "away", window.handle, None)

    def barred(self, _at) -> None:
        return None

    def finish(self) -> None:
        pass


# -- the practice -----------------------------------------------------------
class Practice(Palms):
    HELLO = "The practice begins. It shows you what to do on the big screen. Esc there ends it."
    WELL = 0.7                           # seconds to be happy about one that worked
    WAIT = 0.35                          # the ring has to stay in a circle for so long
    BAND = 90                            # pixels: the frame for the bright line
    ALONE = 240.0                        # seconds until it ends if nobody is there
    only: Sequence[str] = ()
    metres: Optional[float] = None       # where to stand, if that matters
    free = 120.0

    def __init__(self, feed, ended: threading.Event) -> None:
        self._news: queue.SimpleQueue = queue.SimpleQueue()
        self._seen: deque = deque()
        self._ended = ended
        self.screens = screens.read_screens()
        self.steps = program(self.screens, np.random.default_rng(), self.only, self.free)
        self.n, self.phase, self._began = -1, "walk", time.perf_counter()
        self.results: List[Dict[str, Any]] = []
        self.latest: Optional[Observation] = None         # what the camera saw last
        self._used = self._beaten = self._began           # awake last; the last beat
        self._rested = False
        self.target = (0.0, 0.0, 0.0)                     # x, y and radius of the circle
        self.ball: Optional[Tuple[float, float]] = None
        self.page = self.scale = 0.0
        self._down: Optional[Tuple[float, str, float, float]] = None
        self._hit = ""                                    # the button that went down in the circle
        self._clicks: List[float] = []
        self._inside: Optional[float] = None
        self._steps = 0                                   # of the volume
        self._used_up = 0.0                               # when the window was closed or put away
        self._thrown = False
        self.tip = ""                                     # why it did not work, if that is known
        self.file = config.DATA / f"practice-{time.strftime('%Y%m%d-%H%M%S')}.json.gz"
        config.DATA.mkdir(exist_ok=True)
        self._out = gzip.open(self.file, "wt", encoding="utf-8", compresslevel=4)
        self._write("screens", [[s.device, s.name, s.rect, s.builtin, s.size_mm] for s in self.screens])
        self._write("steps", [vars(s) for s in self.steps])
        self.sheets = _Sheets(self._did)
        self.boards = [_Board(self, i) for i in range(len(self.screens))]
        self._sheet = _Sheet(self.boards[0])
        super().__init__(feed, ended, _Mouse(self._did), self.sheets)
        self._usual = self._mouse.pointer.speed
        for board in self.boards:
            system.cover(board)
        system.come_forward(self.boards[0])
        self._beat = QTimer()
        self._beat.timeout.connect(self.beat)
        self._beat.start(25)

    # -- from other threads -------------------------------------------------
    def _did(self, *what) -> None:
        self._news.put((time.perf_counter(), what))

    def say(self, text: str) -> None:
        super().say(text)
        self._did("said", str(text))

    def _see(self, o: Observation) -> None:
        super()._see(o)
        view, where = self.control.view(), self._mouse.real.where()
        self._seen.append((o, view.ring, view.button, view.screen, where))

    # -- forty times a second -----------------------------------------------
    @property
    def step(self) -> Optional[Step]:
        return self.steps[self.n] if 0 <= self.n < len(self.steps) else None

    @property
    def seconds(self) -> float:
        """Since this phase began."""
        return time.perf_counter() - self._began

    @property
    def far(self) -> Optional[float]:
        return self.latest.face.pos[2] / 1000 if self.latest and self.latest.face else None

    def beat(self) -> None:
        while self._seen:
            o, *more = self._seen.popleft()
            self.latest = o
            self._write("saw", [packed(o), *more])
        while not self._news.empty():
            t, what = self._news.get()
            self._write("did", [round(t, 4), self.n, self.phase, *what])
            if self.phase == "do" or what[0] == "window":
                self._react(what, t)
        now, step, awake = time.perf_counter(), self.step, self.control.awake
        passed, self._beaten = now - self._beaten, now
        if awake or step and step.kind == "free":
            self._used = now
        if self.phase == "walk":
            if awake and self.there():
                self._next(now)
        elif self.phase == "do":
            if step.kind == "rest":
                self._rested = self._rested or not awake
                if self.seconds > 3 and awake and (self._rested or self.seconds > 12):
                    self._over(True, now)
            elif step.kind == "free":
                if not self.sheets.there and now - self._used_up > 2:
                    self._lay(step.screen)
                if self.seconds > step.seconds:
                    self._over(True, now)
            elif not awake:
                self._began += passed                     # time stands still until it is
            else:
                if step.kind in ("point", "speed", "scroll"):
                    self._wait_in_place(now)
                if step.kind in _WINDOWS and not self.sheets.there and now - self._used_up > 1:
                    self._lay(step.screen)                # it is gone, and there is time to go on
                if self.phase == "do" and self.seconds > step.seconds:
                    self._over(False, now)
        elif self.phase == "well" and self.seconds > self.WELL and not self._flies():
            self._next(now)
        if self.phase == "done" and self.seconds > 25 or now - self._used > self.ALONE:
            self._ended.set()
        for board in self.boards:
            board.look()

    def _flies(self) -> bool:
        """Whether a window was thrown away and is not closed yet."""
        held = self.control.view().held
        return held is not None and bool(held.thrown)

    def there(self) -> bool:
        """Whether its owner stands where this practice is for."""
        return self.metres is None or self.far is not None and \
            0.7 * self.metres < self.far < 1.45 * self.metres

    def _next(self, now: float) -> None:
        before = self.step
        self.n += 1
        # Twice in a row it did not work: do not insist.
        while self.step and [r["ok"] for r in self.results if r["kind"] == self.step.kind][-2:] == \
                [False, False]:
            self.n += 1
        self._prepare()
        if self.step is None:
            self.phase, self._began = "done", now
            self._write("results", self.table())
            self._out.close()
            return
        if before is None or before.screen != self.step.screen:
            system.beep(round(523 * 2 ** screens.beeps(self.screens)[0][self.step.screen]), 120)
        self.phase, self._began = "do", now
        self._write("begin", [round(now, 4), self.n])

    def _over(self, ok: bool, now: float) -> None:
        self.results.append({"kind": self.step.kind, "ok": ok, "n": self.n,
                             "seconds": round(self.seconds, 2), "speed": self.step.speed})
        self._write("over", [round(now, 4), self.n, ok])
        if self.step.kind not in ("rest", "free"):
            system.beep(*((1319, 90) if ok else (330, 160)))
        self.phase, self._began = "well", now

    # -- what there is to do ------------------------------------------------
    def _prepare(self) -> None:
        """Lay out what this step needs."""
        step, self.ball = self.step, None
        self._down, self._clicks, self._inside, self._steps, self._thrown = None, [], None, 0, False
        self._rested, self._hit, self.tip = False, "", ""
        self._mouse.pointer.speed = self._usual * (step.speed if step else 1.0)
        if step is None:
            self._sheet.away()
            return
        left, top, right, bottom = self.screens[step.screen].rect
        self.target = (left + step.at[0] * (right - left), top + step.at[1] * (bottom - top),
                       step.wide / 2)
        if step.kind == "drag":
            x = left + (0.3 if step.at[0] > 0.5 else 0.7) * (right - left)
            self.ball = x, top + 0.7 * (bottom - top)
        elif step.kind == "scroll":
            self.page = (-650.0, 650.0)[self.n % 2]
        elif step.kind in ("bigger", "smaller"):
            self.scale = 1.0
        if step.kind in (*_WINDOWS, "free"):
            self._lay(step.screen)
        else:
            self._sheet.away()

    def _lay(self, screen: int) -> None:
        """Put the window to practise with on this screen."""
        self._sheet.lie_on(self.screens[screen])
        self._hud.rise()

    def _on(self, x: float, y: float, more: float = 0.0) -> bool:
        return math.dist((x, y), self.target[:2]) <= self.target[2] + more

    def _wait_in_place(self, now: float) -> None:
        where = self._mouse.real.where()
        there = abs(self.page) < self.BAND / 2 if self.step.kind == "scroll" else \
            where is not None and self._on(*where)
        self._inside = (self._inside or now) if there else None
        if self._inside and now - self._inside > self.WAIT:
            self._over(True, now)
        if self.ball and self._down and where:
            self.ball = where

    def _react(self, what: Tuple, t: float) -> None:
        """Something was done with the mouse, the keys or a window."""
        kind = self.step.kind if self.step else ""
        now, ok = time.perf_counter(), False
        if what[0] == "window":
            _, how, handle, to = what
            if how == "carried":
                screen = next(i for i, s in enumerate(self.screens) if s.device == to)
                self._lay(screen)
                ok = kind == "carry" and screen != self.step.screen
            elif how == "larger":
                self._sheet.fill()
                self._hud.rise()
                ok = kind == "larger"
            else:
                self._sheet.away()
                self._used_up = now
                ok = (kind, how) == ("away", "away")
                if kind == "catch":
                    self.tip = "Too late. Make the fist at once, out there."
            ok = ok and self.phase == "do"
        elif what[0] == "button" and what[3]:
            _, name, down, (x, y) = what                  # it counts when it is let go again
            if kind == "drag" and name == "left":
                if down and self.ball and math.dist((x, y), self.ball) < 60:
                    self._down = t, name, x - self.ball[0], y - self.ball[1]
                elif not down and self._down:
                    self.ball, self._down = (x - self._down[2], y - self._down[3]), None
                    ok = self._on(*self.ball)
            elif down:
                self._hit = name if self._on(x, y, 4) else ""
            elif self._hit == name:
                self._clicks = [c for c in self._clicks if t - c < 0.7] + [t]
                ok = kind == "click" and name == "left" or \
                    kind == "double" and name == "left" and len(self._clicks) > 1 or \
                    (kind, name) in (("right", "right"), ("middle", "middle"))
        elif what[0] == "wheel" and kind == "scroll":
            self.page += what[1] / 1.2
        elif what[0] == "zoom" and kind in ("bigger", "smaller"):
            self.scale = min(max(self.scale * 1.15 ** what[1], 0.2), 5.0)
            ok = self.scale > 1.45 if kind == "bigger" else self.scale < 0.7
        elif what[0] == "key" and what[2]:
            self._steps += what[1] == kind
            ok = kind in ("play", "next", "previous") and self._steps > 0 or \
                kind in ("louder", "quieter") and self._steps > 3
        elif what[0] == "said":
            threw = what[1].startswith("Threw")
            self._thrown = self._thrown or threw
            if kind in ("throw", "catch") and what[1].startswith(("Put ", "Holding ")):
                self.tip = "" if what[1].startswith("Holding ") else \
                    "Put down. First throw it away. Then, at once, a fist." if kind == "catch" else \
                    "Put down. Throw it faster, and open your hand on the way."
            ok = kind == "swipe" and what[1].startswith("To another app") or \
                kind == "all windows" and what[1].startswith("All windows") or \
                kind == "throw" and threw or \
                kind == "catch" and self._thrown and what[1].startswith("Caught")
        if ok:
            self._over(True, now)

    def part(self) -> int:
        """How far its owner has got with a gesture of several parts."""
        view, kind = self.control.view(), self.step.kind
        held = view.held
        if kind == "play":
            return int(bool(view.thumb))
        if kind in ("throw", "catch"):                    # (for a throw that was all there is to do)
            return 0 if held is None else 2 if held.thrown and kind == "catch" else 1
        if kind == "carry":
            return 0 if held is None else 1 if held.screen == self.step.screen else 2
        if held and held.pull or view.ring == "zoom":
            return 2
        hands = self.latest.hands if self.latest else []
        both = len(hands) > 1 and all(not hand.guessed and classify(measure(hand)) is Shape.PALM
                                      for hand in hands)
        return int(both or held is not None)

    def dragged(self) -> Optional[Tuple[float, float]]:
        """Where the ball is right now."""
        where = self._mouse.real.where()
        if self.ball and self._down and where:
            return where[0] - self._down[2], where[1] - self._down[3]
        return self.ball

    def table(self) -> List[Tuple[str, int, int]]:
        """(gesture, how often it worked, how often it was tried)"""
        kinds = list(dict.fromkeys(r["kind"] for r in self.results if r["kind"] not in ("rest", "free")))
        return [(kind, sum(r["ok"] for r in self.results if r["kind"] == kind),
                 sum(r["kind"] == kind for r in self.results)) for kind in kinds]

    def speeds(self) -> List[Tuple[float, float]]:
        """(speed of the cursor, seconds that a circle took with it), if that was tried."""
        steps = [r for r in self.results if r["kind"] == "speed"]
        out = []
        for speed in sorted({r["speed"] for r in steps}):
            used_to = [r["seconds"] for before, r in zip(steps, steps[1:])
                       if r["speed"] == before["speed"] == speed]
            if used_to:
                out.append((self._usual * speed, float(np.median(used_to))))
        return out

    def _write(self, what: str, value) -> None:
        if not self._out.closed:
            self._out.write(json.dumps([what, value]) + "\n")

    def close(self) -> None:
        self._beat.stop()
        super().close()
        self._write("results", self.table())
        self._out.close()
        for window in (self._sheet, *self.boards):
            window.close()
        print("\n".join(f"  {KINDS[kind][0]:22} {good} of {tried}" for kind, good, tried in self.table()))
        for speed, seconds in self.speeds():
            print(f"  A circle took {seconds:.1f} s with speed = {speed:.1f} in config.toml")
        print(f"Written down in {self.file}")


# -- as plain numbers -------------------------------------------------------
def packed(o: Observation) -> Dict[str, Any]:
    face = o.face
    return {
        "t": round(o.t, 4), "frame": o.frame, "size": o.size, "light": round(o.light, 1),
        "blocked": o.blocked, "fps": o.fps, "busy": round(o.busy_ms, 1),
        "hands": [[h.id, bool(h.right), round(h.score, 3), round(h.px_per_m, 1), bool(h.guessed),
                   h.px.round(1).tolist(), h.world.round(4).tolist()] for h in o.hands],
        "face": face and [round(face.t, 4), face.centre, face.px_per_m, face.pos.round(1).tolist(),
                          face.head, face.iris, face.gaze, round(face.eyes_open, 3)]}


def unpacked(d: Dict[str, Any]) -> Observation:
    f = d["face"]
    return Observation(
        d["t"], d["frame"], tuple(d["size"]),
        [HandSeen(i, right, np.array(px), np.array(world), score, scale, guessed)
         for i, right, score, scale, guessed, px, world in d["hands"]],
        f and FaceSeen(tuple(f[1]), f[2], np.array(f[3]), f[4] and tuple(f[4]), tuple(f[5]),
                       tuple(f[6]), f[7], f[0]),
        d["light"], d["blocked"], d["fps"], d["busy"])


# -- what is shown ----------------------------------------------------------
def _called(screen: Screen, among: Sequence[Screen]) -> str:
    """What it says about itself, if that tells it from the others."""
    if screen.builtin:
        return "laptop"
    names = [s.name for s in among]
    return "other screen" if screen.name == "Screen" or names.count(screen.name) > 1 else screen.name


class _Sheet(QWidget):
    """The window to practise with."""

    def __init__(self, board: QWidget) -> None:
        super().__init__(board, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Practice")
        self._practice, self._on = board.practice, None

    def _put(self, rect: Rect) -> None:
        self.setGeometry(rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1])
        self.show()
        self.raise_()
        self._practice.sheets.there = {int(self.winId()): (self._on.device, rect)}

    def lie_on(self, screen: Screen) -> None:
        self._on = screen
        left, top, right, bottom = screen.rect
        wide, high = right - left, bottom - top
        self._put((left + round(0.27 * wide), top + round(0.43 * high),
                   left + round(0.73 * wide), top + round(0.92 * high)))

    def fill(self) -> None:
        self._put(self._on.work)

    def away(self) -> None:
        self._practice.sheets.there = {}
        self.hide()

    def paintEvent(self, _event) -> None:
        p, w, h = QPainter(self), self.width(), self.height()
        p.fillRect(self.rect(), QColor("#f4f1e6"))
        p.fillRect(0, 0, w, 46, QColor("#c9d3da"))
        p.setPen(QColor("#2a353c"))
        font = QFont(system.FONT)
        font.setPixelSize(24)
        p.setFont(font)
        p.drawText(QRect(18, 0, w, 46), Qt.AlignVCenter, "Practice")
        p.drawText(QRect(0, 0, w - 20, 46), Qt.AlignVCenter | Qt.AlignRight, "\u2715")
        font.setPixelSize(max(h // 9, 12))
        p.setFont(font)
        p.setPen(QColor("#8b8570"))
        p.drawText(QRect(0, 46, w, h - 46), Qt.AlignCenter, "A window to practise with")


class _Board(QWidget):
    """Fills a screen, and shows what to do there."""

    def __init__(self, practice: Practice, index: int) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.practice, self.index, self.screen_ = practice, index, practice.screens[index]
        self.setWindowTitle("PALMS practice")
        left, top, right, bottom = self.screen_.rect
        self.setGeometry(left, top, right - left, bottom - top)
        # Not every system lets this cover a bar at the top, and some Macs have a notch there.
        self.bar = self.screen_.work[1] - top
        # Larger than the display of PALMS, because this has to be read in between. The top of
        # the screen, 36 units high, is for words and pictures.
        self.u = min(1.35 * unit(self.screen_, 2.0), (0.37 * (bottom - top) - self.bar) / 36)
        self._shown, self._beats = None, 0
        self._moving: Tuple = (None, 0.0, 0.0, False)
        self.main = index == max(range(len(practice.screens)),
                                 key=lambda i: practice.screens[i].size_mm[0])

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.practice._ended.set()

    def look(self) -> None:
        """Draw anew what has changed."""
        p = self.practice
        asleep = p.phase == "do" and not p.control.awake
        here = p.step is not None and p.step.screen == self.index
        shown = p.n, p.phase, asleep, p.voice.wrong or p.control.trouble, p.paused, \
            p.phase == "walk" and (p.far and round(p.far, 1), p.control.awake), \
            p.phase == "do" and here and p.step.kind == "free" and int(p.seconds), \
            p.phase == "do" and here and "\n" in KINDS[p.step.kind][1] and p.part(), p.tip
        self._beats += 1
        if shown != self._shown:
            self._shown = shown
            self.update()
            return
        if here and p.phase in ("do", "well"):
            where = p._mouse.real.where()
            ball, on = p.dragged(), where is not None and p._on(*where)
            if (p.page, p.scale, on) != self._moving[1:]:
                self.update(QRect(0, int(37 * self.u) + self.bar, self.width(), self.height()))
            elif ball != self._moving[0]:                 # only where it was, and where it is
                for x, y in filter(None, (ball, self._moving[0])):
                    self.update(QRect(int(x) - self.screen_.rect[0] - 36,
                                      int(y) - self.screen_.rect[1] - 36, 72, 72))
            self._moving = ball, p.page, p.scale, on
        if (here or p.phase == "walk" and self.main) and self._beats % 2 == 0:
            self.update(self._mirror().toRect().adjusted(-4, -4, 4, int(9 * self.u)))

    # -- drawing --------------------------------------------------------------
    def words(self, p: QPainter, box: QRectF, text: str, size: float, colour=INK, bold=False,
              flags=Qt.AlignCenter, wraps=True) -> None:
        """``wraps``: there is room for several lines. If not, one that is too long gets smaller."""
        font = QFont(system.FONT)
        font.setPixelSize(max(round(size * self.u), 8))
        font.setWeight(QFont.DemiBold if bold else QFont.Normal)
        if not wraps:
            wide = QFontMetricsF(font).horizontalAdvance(text)
            font.setPixelSize(int(font.pixelSize() * min(1.0, 0.98 * box.width() / max(wide, 1))))
        p.setFont(font)
        p.setPen(colour)
        p.drawText(box, int(flags) | (Qt.TextWordWrap if wraps else Qt.TextSingleLine), text)

    def _mirror(self) -> QRectF:
        """Where the hand is shown as PALMS sees it."""
        u = self.u
        return QRectF(self.width() - 31 * u, 2 * u + self.bar, 27 * u, 27 * u)

    def paintEvent(self, event) -> None:
        q, p, u = self.practice, QPainter(self), self.u
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        p.fillRect(event.rect(), DARK)
        wide, high = self.width(), self.height()
        trouble = q.voice.wrong or q.control.trouble
        here = q.step is not None and q.step.screen == self.index
        if q.phase == "done":
            if self.main:
                self._results(p)
        elif trouble or q.paused:
            if self.main:
                self.words(p, QRectF(0, 0, wide, high), trouble or f"Paused. {system.PAUSE} goes on.",
                           11, WARN, True)
        elif q.phase == "walk":
            if self.main:
                self._walk(p)
        elif here:
            self._prompt(p)
            self._things(p)
        else:
            self._elsewhere(p)
        p.end()

    def _walk(self, p: QPainter) -> None:
        q, wide = self.practice, self.width()
        side = wide - self._mirror().x() + 2 * self.u     # clear of the hand's picture
        self.u, usual = self._whole(), self.u
        u = self.u
        far = f"You are at {q.far:.1f} m. " if q.far else "I can't see you yet. "
        if q.metres and q.far and not q.there():
            far += "Go back a little." if q.far < q.metres else "Come a little closer."
        self.words(p, QRectF(0, 6 * u, wide, 18 * u), "PALMS practice", 14, INK, True)
        self.words(p, QRectF(side, 26 * u, wide - 2 * side, 30 * u),
                   "If the camera has a shutter, open it. Stand " +
                   (f"about {q.metres} m away, " if q.metres else "") + "where you see the " +
                   ("screens" if len(q.screens) > 1 else "screen") + " well.\nThen hold up an open hand.", 7)
        self.words(p, QRectF(0, 58 * u, wide, 14 * u), far, 9,
                   GLOW if q.far and q.there() else WARN, True)
        pictures.gesture(p, "wake", QRectF(wide / 2 - 45 * u, 74 * u, 90 * u, 56 * u))
        _, high, low = screens.beeps(q.screens)
        beeps = f"The screen beeps when it is your turn: high for the {high} screen, low for the " \
                f"{low} one.\n" if len(q.screens) > 1 else ""
        self.words(p, QRectF(0, 134 * u, wide, 24 * u),
                   beeps + "Nothing here touches your own windows. Esc ends it.", 6, SOFT)
        self.u = usual
        self._hand(p)

    def _whole(self) -> float:
        """The unit of a page that fills the screen: 165 of them from top to bottom."""
        return min(self.u, self.height() / 165)

    def _elsewhere(self, p: QPainter) -> None:
        q = self.practice
        other = q.screens[q.step.screen]
        arrow = {"left": 0x2190, "up": 0x2191, "right": 0x2192, "down": 0x2193}
        self.words(p, QRectF(self.rect()), f"{chr(arrow[screens.way(self.screen_, other)])}  "
                   f"Look at the {_called(other, q.screens)}", 10, SOFT)

    def _prompt(self, p: QPainter) -> None:
        q, u = self.practice, self.u
        title, hint, picture = KINDS[q.step.kind]
        asleep = q.phase == "do" and not q.control.awake and q.step.kind not in ("rest", "free")
        if asleep:
            hint, title, picture = f"Then: {title}.", "Hold up your open hand", "wake"
        top = self.bar
        pictures.gesture(p, picture, QRectF(3 * u, top + 1.5 * u, 50 * u, 32 * u))
        words = QRectF(56 * u, top + 0.5 * u, self.width() - 90 * u, 12 * u)
        left = Qt.AlignLeft | Qt.AlignVCenter
        self.words(p, words, title, 9, WARN if asleep else INK, True, left, wraps=False)
        other = next((s for i, s in enumerate(q.screens) if i != q.step.screen), self.screen_)
        lines = hint.format(other=_called(other, q.screens)).split("\n")
        if len(lines) == 1:
            self.words(p, QRectF(words.x(), top + 13 * u, words.width(), 19 * u), hint, 5.6, SOFT,
                       False, Qt.AlignLeft | Qt.AlignTop)
        else:
            now, y = q.part() if q.phase == "do" else len(lines), 12.5
            for i, line in enumerate(lines):
                size = 5.4 if i == now else 3.9
                self.words(p, QRectF(words.x(), top + y * u, words.width(), 1.45 * size * u), line,
                           size, INK if i == now else SOFT, i == now, left, wraps=False)
                y += 1.45 * size
        self._dots(p)
        self._hand(p)
        p.setPen(QPen(QColor("#1b2a33"), max(0.3 * u, 1)))
        p.drawLine(QPointF(0, top + 36 * u), QPointF(self.width(), top + 36 * u))

    def _dots(self, p: QPainter) -> None:
        """How it went so far with this gesture."""
        q, u = self.practice, self.u
        steps = [i for i, s in enumerate(q.steps) if s.kind == q.step.kind]
        went = {r["n"]: r["ok"] for r in q.results}
        if len(steps) < 2 or q.step.kind == "rest":
            return
        apart = 5 if len(steps) < 9 else 3.6
        for i, n in enumerate(steps):
            colour = GOOD if went.get(n) else WARN if n in went else INK if n == q.n else SOFT
            p.setPen(QPen(colour, 0.5 * u))
            p.setBrush(colour if n in went else Qt.NoBrush)
            p.drawEllipse(QPointF((58 + apart * i) * u, self.bar + 33.6 * u), 1.2 * u, 1.2 * u)

    def _hand(self, p: QPainter) -> None:
        """The highest hand, as PALMS sees it, and what it takes it for."""
        q, u, box = self.practice, self.u, self._mirror()
        hands = q.latest.hands if q.latest else []
        mine = min(hands, key=lambda h: h.px[:, 1].mean(), default=None)
        p.setPen(QPen(SOFT if mine is None else GLOW, 0.4 * u))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(box, 2 * u, 2 * u)
        name = "no hand"
        if mine is not None:
            name = "too quick" if mine.guessed else classify(measure(mine)).value
            low, high = mine.px.min(0), mine.px.max(0)
            k = 0.78 * box.width() / max(float((high - low).max()), 1.0)
            at = (mine.px - (low + high) / 2) * (-k, k) + (box.center().x(), box.center().y())
            p.setPen(QPen(GLOW, 0.9 * u, Qt.SolidLine, Qt.RoundCap))
            for a, b in pictures.BONES:
                p.drawLine(QPointF(*at[a]), QPointF(*at[b]))
        self.words(p, QRectF(box.x() - 3 * u, box.bottom(), box.width() + 6 * u, 7 * u), name, 4.6,
                   SOFT)

    def _things(self, p: QPainter) -> None:
        """The targets."""
        q, u = self.practice, self.u
        step, kind = q.step, q.step.kind
        left, top = self.screen_.rect[:2]
        begin = self.bar + 37 * u
        area = QRectF(0, begin, self.width(), self.height() - begin)
        if q.phase == "well":
            ok = q.results[-1]["ok"]
            if kind not in ("rest", "free"):
                good = "Good! It closes now." if kind == "throw" else "Good!"
                self.words(p, area, good if ok else "Never mind. Next one.", 13,
                           GOOD if ok else WARN, True)
            return
        if q.tip:                                         # above the window, which lies there
            room = 0.43 * self.height() - begin + 0.5 * u
            self.words(p, QRectF(0, begin - 0.5 * u, self.width(), room), q.tip,
                       min(5.2, 0.7 * room / u), WARN, wraps=False)
        if kind == "free":
            self.words(p, QRectF(0, begin, self.width(), 5.5 * u),
                       f"{max(step.seconds - q.seconds, 0):.0f}", 5, SOFT)
        if kind in ("rest", "free"):
            return
        p.setBrush(Qt.NoBrush)
        middle, r = QPointF(q.target[0] - left, q.target[1] - top), q.target[2]
        if kind in ("point", "speed", "click", "double", "right", "middle"):
            where = q._mouse.real.where()
            on = where is not None and q._on(*where)
            p.setPen(QPen(GOOD if on else WARN, 5))
            p.setBrush(QColor(255, 179, 71, 60 if on else 25))
            p.drawEllipse(middle, r, r)
            p.setBrush(GOOD if on else WARN)
            p.drawEllipse(middle, 4, 4)
        elif kind == "drag" and q.ball:
            p.setPen(QPen(WARN, 5, Qt.DashLine))
            p.drawEllipse(middle, r + 12, r + 12)
            x, y = q.dragged()
            p.setPen(Qt.NoPen)
            p.setBrush(GOOD if q._on(x, y) else WARN)
            p.drawEllipse(QPointF(x - left, y - top), 30, 30)
        elif kind == "scroll":
            self._page(p, area)
        elif kind in ("bigger", "smaller"):
            goal = 1.5 if kind == "bigger" else 0.66
            for scale, pen in ((goal, QPen(WARN, 4, Qt.DashLine)), (q.scale, QPen(GLOW, 5))):
                side = 0.26 * area.height() * scale * (1 if kind == "bigger" else 1.6)
                p.setPen(pen)
                p.drawRect(QRectF(area.center().x() - side, area.center().y() - side / 2,
                                  2 * side, side))

    def _page(self, p: QPainter, area: QRectF) -> None:
        """A long page with a frame in the middle, and a bright line somewhere on it."""
        q, middle = self.practice, area.center().y()
        p.save()
        p.setClipRect(area)
        for i in range(-22, 23):
            y = middle + q.page + 70 * i
            if area.top() < y < area.bottom():
                box = QRectF(area.center().x() - 420, y - 26, 840, 52)
                if i == 0:
                    p.fillRect(box, GOOD if abs(q.page) < q.BAND / 2 else GLOW)
                else:
                    p.fillRect(box.adjusted(0, 18, -120 * (i % 4), -18), QColor("#22323c"))
        p.restore()
        p.setPen(QPen(WARN, 5))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(area.center().x() - 460, middle - q.BAND / 2 - 12, 920, q.BAND + 24))

    def _results(self, p: QPainter) -> None:
        rows = self.practice.table()
        self.u = u = self._whole()
        self.words(p, QRectF(0, 6 * u, self.width(), 18 * u), "Done. Thank you!", 14, INK, True)
        half = -(-len(rows) // 2)
        for i, (kind, good, tried) in enumerate(rows):
            x, y = self.width() * (0.08 + 0.45 * (i // half)), (30 + 11 * (i % half)) * u
            self.words(p, QRectF(x, y, 80 * u, 10 * u), KINDS[kind][0], 7, INK, False,
                       Qt.AlignLeft | Qt.AlignVCenter)
            self.words(p, QRectF(x + 85 * u, y, 45 * u, 10 * u), f"{good} of {tried}", 7,
                       GOOD if good == tried else WARN, True, Qt.AlignLeft | Qt.AlignVCenter)
        self.words(p, QRectF(0, self.height() - 14 * u, self.width(), 12 * u),
                   "This closes by itself.", 5, SOFT)


def main(only: Sequence[str] = (), metres: Optional[float] = None) -> int:
    wrong = [kind for kind in only if kind not in KINDS]
    if wrong:
        print(f"There is no {wrong[0]!r}. There are: {', '.join(k for k in KINDS if k != 'rest')}.")
        return 1
    system.prepare()
    Practice.only, Practice.metres = tuple(only), metres
    if set(only) == {"free"}:
        Practice.free = 300.0                # to see what happens in everyday life
    return run(kind=Practice)
