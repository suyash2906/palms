"""Someone who watches the cursor and the screens, and uses PALMS with their hands."""

import threading
import time

import numpy as np

from palms import app, screens, system
from palms.pointer import Pointer
from palms.shapes import Shape
from tests import fake
from tests.test_screens import ABOVE

# Pixels a second that a hand of so many metres a second makes: to know how to steer.
HAND = np.linspace(0, 0.8, 200)
PIXELS = np.array([v * Pointer(ABOVE[:1])._gain(v) for v in HAND])


class Person:
    """Stands in for the camera: someone who watches the cursor and steers it with a hand.
    30 pictures a second, each reported 20 ms late. ``act`` is what they do."""

    act, end, failed, smear = None, None, None, False

    def __init__(self, seen, _problem, **_camera):
        self.seen, self.screens, self.rng = seen, screens.read_screens(), np.random.default_rng(0)
        self.real = system.Cursor()                       # to see where the cursor is
        self.home = np.array([0.28, -0.12])               # of the hand: metres from the head
        self.at, self.shape = self.home.copy(), Shape.PALM
        self.left_at, self.left = np.array([-0.28, -0.12]), None         # the other hand's shape
        self.tilt = 0.0                                   # of a thumbs-up, to the right
        self.eyes, self.due, self.stopped = None, time.perf_counter(), threading.Event()
        self.thread = threading.Thread(target=self._live, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.stopped.set()
        self.thread.join()

    def _live(self):
        try:
            Person.act(self)
        except Exception as exc:
            Person.failed = exc
        Person.end.set()

    def picture(self):
        self.due = max(self.due + 1 / 30, time.perf_counter() - 0.05)
        time.sleep(max(self.due - time.perf_counter(), 0))
        if self.stopped.is_set():
            raise RuntimeError("PALMS ended first")
        t = time.perf_counter()
        hand = fake.hand(self.shape, tuple(self.at), 2.0, 0.5, tilt=self.tilt, rng=self.rng)
        hand.guessed = self.smear
        hands = [hand]
        if self.left:
            hands.append(fake.hand(self.left, tuple(self.left_at), 2.0, 0.5, right=False, id=2,
                                   rng=self.rng))
        face = fake.face(2.0, tuple(self.eyes), t=t, noise=0.5, rng=self.rng)
        time.sleep(0.02)
        self.seen(fake.see(t, *hands, face=face))

    def go(self, seconds, right=0.0, up=0.0, shape=None, left=None, apart=0.0, smear=False):
        """Move the hand by that much. ``left``: the shape of the other one. Both together move
        ``apart`` by that much. ``smear``: too quick to be read."""
        self.shape, self.left, self.smear = shape or self.shape, left or self.left, smear
        start, n = self.at.copy(), max(int(round(seconds * 30)), 1)
        other = self.left_at.copy()
        for i in range(1, n + 1):
            s = i / n
            s = s ** 3 * (10 - 15 * s + 6 * s * s)
            self.at = start + np.array([right + apart / 2, up]) * s
            self.left_at = other - (apart / 2 * s, 0)
            self.picture()
        self.smear = False

    def grab(self):
        """Close the open hand to a fist."""
        self.go(0.5, shape=Shape.PALM)
        self.go(0.1, right=0.01, up=-0.01)
        self.go(0.4, shape=Shape.FIST)

    def swipe(self, right=0.0, up=0.0):
        """Sweep the open hand that way, and bring it back."""
        self.go(0.22, right, up, smear=True)
        self.go(0.1)
        self.go(0.32, -right, -up)
        self.go(0.1)

    def throw(self):
        """Wind up, fling it across, and let go."""
        self.go(0.25, right=0.05)
        self.go(0.23, right=-0.33, up=-0.08, smear=True)
        self.go(0.25, shape=Shape.PALM)

    def look(self, screen, seconds=0.7):
        aim = np.array(self.screens[screen].centre_mm, float)
        old = aim if self.eyes is None else self.eyes
        for i in range(1, int(seconds * 30) + 1):
            self.eyes = old + (aim - old) * min(i / 12, 1.0)
            self.picture()

    def rest(self):
        """Take the arm back to where it is comfortable, with an open hand. A long way takes
        longer: 35 cm in 0.3 s are a sweep."""
        self.go(0.25, shape=Shape.PALM)
        way = self.home - self.at
        self.go(max(0.3, float(np.linalg.norm(way)) / 0.5), *way)

    def aim(self, x, y, seconds=9.0, near=2):
        """Point, and steer until the cursor rests there."""
        self.shape, still, end = Shape.POINT, 0, time.perf_counter() + seconds
        while still < 12:
            assert time.perf_counter() < end, f"the cursor is at {self.real.where()}, not at {x, y}"
            off = np.subtract((x, y), self.real.where()).astype(float)
            far = float(np.linalg.norm(off))
            still = still + 1 if far <= near else 0
            speed = np.interp(min(4.0 * far, 2500.0), PIXELS, HAND)
            self.at = self.at + (0 if still else speed / 30) * off / max(far, 1e-6) * (1, -1)
            self.picture()

    def pinch(self, seconds=0.13, shape=Shape.PINCH):
        """Closing the fingers moves the hand by 2 cm, and back. For the others than the first
        one the hand is opened before."""
        rests = Shape.POINT if shape is Shape.PINCH else Shape.PALM
        self.go(0.1, right=0.02, up=-0.01, shape=rests)
        self.go(seconds, shape=shape)
        self.go(0.1, right=-0.02, up=0.01, shape=rests)

    def drag(self, x, y):
        """Pinch, steer to that place, and let go."""
        self.go(0.1, right=0.01)
        self.go(0.2, shape=Shape.PINCH)
        end = time.perf_counter() + 6
        while np.abs(np.subtract((x, y), self.real.where())).max() > 3:
            assert time.perf_counter() < end, f"dragged to {self.real.where()}, not to {x, y}"
            off = np.subtract((x, y), self.real.where()).astype(float)
            far = float(np.linalg.norm(off))
            speed = max(np.interp(min(4.0 * far, 2500.0), PIXELS, HAND), 0.03)
            self.at = self.at + speed / 30 * off / far * (1, -1)
            self.picture()
        self.go(0.4)
        self.go(0.1, right=-0.01, shape=Shape.POINT)


def use(act, seconds=80, **how):
    """Run PALMS while that person does ``act``."""
    Person.act, Person.end, Person.failed = staticmethod(act), threading.Event(), None
    late = threading.Timer(seconds, Person.end.set)       # (then the person fails)
    late.start()
    app.run(Person, Person.end, **how)
    late.cancel()
    if Person.failed:
        raise Person.failed
