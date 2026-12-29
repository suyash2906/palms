"""The real cursor, on the real screens. Only on request, because it takes over the
mouse for some seconds and opens a window:   PALMS_REAL=1   pytest tests/test_real.py

The camera stays off: a made-up person stands in for it. Nothing is clicked.
"""

import os
import threading
import time

import numpy as np
import pytest

from palms import app, system
from palms.screens import read_screens
from palms.shapes import Shape
from tests import fake
from tests.real import CURSOR, nudge, screen

pytestmark = pytest.mark.skipif(not os.environ.get("PALMS_REAL"), reason="moves the real cursor")


@pytest.fixture(autouse=True)
def put_back():
    system.prepare()
    before = CURSOR.where()
    yield
    CURSOR.place(*before)


class Person:
    """Stands in for the camera and the tracker, in real time: 30 pictures a second, each
    reported 20 ms late. ``script``: (seconds, shape, metres right, metres up, screen looked at)."""

    script, screens = [], []

    def __init__(self, seen, _problem, **_camera):
        self.seen, self.done = seen, threading.Event()
        self.thread = threading.Thread(target=self.act, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.done.set()
        self.thread.join()

    def act(self):
        rng = np.random.default_rng(0)
        at, eyes, due = np.array([0.30, -0.15]), None, time.perf_counter()
        for seconds, shape, right, up, screen in self.script:
            start, n = at.copy(), max(int(seconds * 30), 1)
            aim = np.array(self.screens[screen].centre_mm)
            old = aim if eyes is None else eyes
            for i in range(1, n + 1):
                s = i / n
                at = start + np.array([right, up]) * s ** 3 * (10 - 15 * s + 6 * s * s)
                eyes = old + (aim - old) * min(i / 12, 1.0)
                due += 1 / 30
                time.sleep(max(due - time.perf_counter(), 0))
                if self.done.is_set():
                    return
                t = time.perf_counter()
                o = fake.see(t, fake.hand(shape, tuple(at), 2.0, 0.5, rng=rng),
                             face=fake.face(2.0, tuple(eyes), t=t, noise=0.5, rng=rng))
                time.sleep(0.02)
                self.seen(o)


def watch(seconds, script, meanwhile=lambda t: None):
    """Run PALMS with that person. Returns (time, x, y) every 2 ms."""
    Person.script, Person.screens = script, read_screens()
    ended, over = threading.Event(), threading.Event()
    threading.Timer(seconds, ended.set).start()
    begin, seen, failed = time.perf_counter(), [], []

    def look():
        try:
            while not over.wait(0.002):
                t = time.perf_counter() - begin
                meanwhile(t)
                here = CURSOR.where()
                if here:
                    seen.append((t, *here))
        except Exception as exc:
            failed.append(exc)

    watcher = threading.Thread(target=look)
    watcher.start()
    app.run(Person, ended)
    over.set()
    watcher.join()
    if failed:
        raise failed[0]
    return np.array(seen)


def test_every_pixel_can_be_hit():
    rng = np.random.default_rng(0)
    for screen in read_screens():
        left, top, right, bottom = screen.rect
        spots = [(x, y) for x in (left, right - 1) for y in (top, bottom - 1)]
        spots += [(int(rng.integers(left, right)), int(rng.integers(top, bottom))) for _ in range(40)]
        for spot in spots:
            CURSOR.place(*spot)
            end = time.perf_counter() + 0.2               # not every system is there at once
            while CURSOR.where() != spot and time.perf_counter() < end:
                time.sleep(0.002)
            # Some desktops push the cursor out of a corner again, by one pixel.
            off, corner = np.abs(np.subtract(CURSOR.where(), spot)).max(), spot in spots[:4]
            assert off == 0 or corner and off == 1, f"meant {spot}, and it is at {CURSOR.where()}"


def test_from_start_to_finish(monkeypatch, tmp_path):
    screens, laptop, tv = read_screens(), screen("laptop"), screen("tv")
    left, top, right, bottom = screens[laptop].rect
    CURSOR.place((left + right) // 2, (top + bottom) // 2)
    monkeypatch.setattr("palms.config.DATA", tmp_path)            # nothing learned before
    seen = watch(9.0, [(1.5, Shape.PALM, 0, 0, laptop), (0.4, Shape.POINT, 0, 0, laptop),
                       (0.5, Shape.POINT, 0.08, 0, laptop), (0.5, Shape.POINT, 0, 0, laptop),
                       (1.2, Shape.POINT, 0, 0, tv),
                       (0.5, Shape.POINT, -0.08, 0, tv), (0.5, Shape.POINT, 0, 0, tv),
                       (1.2, Shape.POINT, 0, 0, laptop), (0.5, Shape.POINT, 0, -0.65, laptop),
                       (3.0, Shape.POINT, 0, 0, laptop)])
    on_tv = np.array([screens[tv].contains(x, y) for _, x, y in seen])
    first, last = np.flatnonzero(on_tv)[[0, -1]]
    assert on_tv[first:last + 1].all()                            # there and back, once
    before, meanwhile, after = seen[:first], seen[first:last + 1], seen[last + 1:]
    middle = (left + right) / 2
    assert before[-1, 1] > middle + 250 and abs(before[-1, 2] - (top + bottom) / 2) < 40
    assert meanwhile[-1, 1] < meanwhile[0, 1] - 250
    assert np.abs(after[0, 1:] - before[-1, 1:]).max() < 40       # back where it was
    assert np.abs(after[-1, 1:] - before[-1, 1:]).max() < 80      # and it stays when the hand drops
    # It glides: while it moves, a new place about every 8 ms, and no big leaps.
    sweep = before[before[:, 0] > before[-1, 0] - 2.2]
    moves = sweep[1:][np.abs(np.diff(sweep[:, 1])) > 0]
    steps, gaps = np.abs(np.diff(moves[:, 1])), np.diff(moves[:, 0]) * 1000
    print(f"\n{len(moves)} moves, every {np.median(gaps):.1f} ms (90% within {np.percentile(gaps, 90):.1f}), "
          f"largest step {steps.max():.0f} px")
    assert np.median(gaps) < 14 and steps.max() < 90


def test_the_real_mouse_wins(monkeypatch, tmp_path):
    """Relative moves, as a real mouse sends them, while the hand sweeps to and fro."""
    screens, laptop = read_screens(), screen("laptop")
    left, top, right, bottom = screens[laptop].rect
    CURSOR.place(left + 400, top + 400)
    monkeypatch.setattr("palms.config.DATA", tmp_path)
    sent = []

    def user(t):
        if 3.0 < t < 3.4 and len(sent) < 20:
            nudge(6, 9)
            sent.append(t)
            time.sleep(0.008)

    script = [(1.2, Shape.PALM, 0, 0, laptop), (0.4, Shape.POINT, 0, 0, laptop)]
    script += [(0.5, Shape.POINT, 0.05 * (-1) ** i, 0, laptop) for i in range(12)]
    seen = watch(6.8, script, user)
    assert len(sent) > 8                                          # 20, or less on a slow machine
    held = seen[(seen[:, 0] > sent[-1] + 0.1) & (seen[:, 0] < sent[-1] + 1.4)]
    assert np.ptp(held[:, 1]) == 0 and np.ptp(held[:, 2]) == 0    # PALMS keeps its hands off
    assert held[0, 2] > top + 380 + 9 * len(sent) * 0.7           # and it is where the mouse went
    again = seen[seen[:, 0] > sent[-1] + 1.8]
    assert np.ptp(again[:, 1]) > 100                              # then the hand moves it again
    assert np.abs(np.diff(again[:, 1])).max() < 90                # from there on, without a leap
