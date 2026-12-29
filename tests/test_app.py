"""PALMS from start to end, without its camera and without the real cursor."""

import sys
import threading
import time

import pytest

from palms import app
from palms.shapes import Shape
from tests import conftest, fake
from tests.shelf import Shelf
from tests.test_mouse import Desktop
from tests.test_screens import ABOVE


@pytest.fixture
def desktop(monkeypatch, tmp_path):
    desktop = Desktop()
    monkeypatch.setattr("palms.system.Cursor", lambda: desktop)
    monkeypatch.setattr("palms.screens.read_screens", lambda: list(ABOVE))
    monkeypatch.setattr("palms.screens.layout", lambda: "as always")
    monkeypatch.setattr("palms.config.DATA", tmp_path)
    return desktop


@pytest.fixture
def shelf(desktop, monkeypatch):
    shelf = Shelf({screen.name: "Notes" for screen in ABOVE})
    monkeypatch.setattr("palms.windows.OpenWindows", lambda _say: shelf)
    return shelf


def person(*script):
    """Stands in for the camera: (seconds, shape) one after the other, or (seconds, shape,
    metres to the right) for a hand that moves. A shape can also be a line of trouble to
    report, or None: something that PALMS stumbles over."""
    class Feed:
        def __init__(self, seen, problem, **_camera):
            self.seen, self.problem, self.done = seen, problem, threading.Event()
            self.thread = threading.Thread(target=self.act, daemon=True)

        def start(self):
            self.thread.start()
            return self

        def stop(self):
            self.done.set()
            self.thread.join()

        def act(self):
            at, due = 0.3, time.perf_counter()
            for seconds, shape, *right in script:
                for _ in range(int(seconds * 30)):
                    due += 1 / 30                         # on time, however late the last one was
                    if self.done.wait(max(due - time.perf_counter(), 0)):
                        return
                    at += right[0] / int(seconds * 30) if right else 0.0
                    t = time.perf_counter()
                    if isinstance(shape, str):
                        self.problem(shape)
                    elif shape is None:
                        self.seen("not an observation")
                    else:
                        self.seen(fake.see(t, fake.hand(shape, (at, -0.15)),
                                           face=fake.face(t=t, look_at=ABOVE[1].centre_mm)))
    return Feed


def palms(feed, seconds):
    ended = threading.Event()
    threading.Timer(seconds, ended.set).start()
    code = app.run(feed, ended)
    assert code == 0, "another PALMS is running, or another one of these tests"
    return code


def test_it_lets_go_when_it_ends(desktop, capsys, tmp_path):
    assert palms(person((0.8, Shape.PALM), (0.3, Shape.POINT), (9.0, Shape.PINCH)), 3.5) == 0
    assert [what for what, _ in desktop.did] == ["left down", "left up"]
    text = capsys.readouterr().out
    assert "two fingers up" in text and "Asleep: PALMS is closing." in text
    assert not list(tmp_path.iterdir())                           # nothing is written


def test_it_lets_go_and_goes_on_after_a_stumble(desktop, capsys):
    palms(person((0.8, Shape.PALM), (0.3, Shape.POINT), (0.8, Shape.PINCH), (0.3, None),
                 (0.4, Shape.PINCH), (0.8, Shape.PALM), (9.0, Shape.PALM)), 4.5)
    assert [what for what, _ in desktop.did] == ["left down", "left up"]
    text = capsys.readouterr().out
    assert text.count("Traceback") == 1 and text.count("Awake on") == 2


THROW = (0.8, Shape.PALM), (0.5, Shape.FIST), (0.2, Shape.FIST, -0.35), (9.0, Shape.PALM)


def test_a_throw(shelf, capsys):
    palms(person(*THROW), 3.2)
    assert shelf.did == [("closed", "Notes")]
    text = capsys.readouterr().out
    assert text.index("Holding Notes.") < text.index("Threw Notes away.")


@pytest.mark.parametrize("seconds, what", [(1.35, "Let go of Notes."), (2.2, "Threw Notes away.")])
def test_it_ends_in_the_middle_of_a_throw(shelf, capsys, seconds, what):
    """Then the window stays."""
    palms(person(*THROW), seconds)
    assert not shelf.did and what in capsys.readouterr().out


def test_it_ends_while_changing_apps(desktop, shelf):
    palms(person((1.0, Shape.PALM), (0.2, Shape.PALM, -0.35), (9.0, Shape.PALM)), 1.8)
    assert desktop.keys == ["apps down", "tab down", "tab up", "apps up"]


def watched(*script):
    """The same person, and a list of what became of each camera that looked at them."""
    cameras = []

    class Feed(person(*script)):
        def start(self):
            cameras.append("on")
            return super().start()

        def stop(self):
            super().stop()
            time.sleep(0.4)                               # it takes a moment
            cameras[-1] = "off again"
    return Feed, cameras


def later(seconds, do):
    threading.Timer(seconds, lambda: do()).start()


def test_the_pause_key_turns_the_camera_off_and_on(desktop, capsys, monkeypatch):
    from palms import hud, tray
    feed, cameras = watched((9.0, Shape.PALM))
    shown, states = [], []                                # each with what the camera did then
    monkeypatch.setattr(hud.Hud, "tell", lambda _self, note: shown.append((str(note), cameras[-1:])))
    monkeypatch.setattr(tray.Tray, "show", lambda _self, *state: states.append((state, cameras[-1:])))
    later(1.2, lambda: conftest.NoKey.pressed())
    later(2.2, lambda: conftest.NoKey.pressed())
    palms(feed, 3.6)
    off = "Paused. The camera is off"
    assert cameras == ["off again", "off again"]
    assert shown == [("PALMS is ready. Hold up an open hand.", ["on"]), ("Paused", ["on"]),
                     (off, ["off again"]), ("PALMS starts again", ["off again"]),
                     ("PALMS is ready. Hold up an open hand.", ["on"])]
    assert (("paused", ""), ["on"]) in states and (("paused", off), ["off again"]) in states
    assert (("paused", off), ["on"]) not in states
    text = capsys.readouterr().out
    assert text.count("Awake on") == 2 and "Asleep: PALMS is paused." in text


def test_a_nervous_finger_on_the_pause_key(desktop, capsys):
    """It ends up as the last press says, and no camera is left on."""
    feed, cameras = watched((9.0, Shape.PALM))
    for i in range(7):
        later(1.0 + 0.05 * i, lambda: conftest.NoKey.pressed())
    palms(feed, 2.8)
    assert set(cameras) == {"off again"} and len(cameras) <= 3
    assert capsys.readouterr().out.rstrip().endswith("Paused. The camera is off")


@pytest.mark.parametrize("seconds, what", [(1.35, "Let go of Notes."), (2.2, "Threw Notes away.")])
def test_pausing_in_the_middle_of_a_throw(shelf, capsys, seconds, what):
    """The window stays: that is probably why."""
    later(seconds, lambda: conftest.NoKey.pressed())
    palms(person(*THROW), 3.4)
    text = capsys.readouterr().out
    assert not shelf.did and text.index(what) < text.index("Paused")


def test_a_hand_does_nothing_while_it_is_paused(desktop, shelf):
    later(0.1, lambda: conftest.NoKey.pressed())
    palms(person(*THROW), 3.0)
    assert not shelf.did and not desktop.did and not desktop.keys


def test_the_display_and_the_icon_know(desktop, monkeypatch):
    """Everything that happens gets there: the real display and icon, only not on a screen."""
    from palms import hud, tray
    shown, states = [], []
    tell, show = hud.Hud.tell, tray.Tray.show
    monkeypatch.setattr(hud.Hud, "tell",
                        lambda self, note: (shown.append(str(note)), tell(self, note)))
    monkeypatch.setattr(tray.Tray, "show",
                        lambda self, *state: (states.append(state), show(self, *state)))
    no = "The camera is used by another program."
    palms(person((0.5, no), (0.8, Shape.PALM), (0.4, None), (0.5, Shape.PALM), (0.3, no),
                 (9.0, Shape.PALM)), 3.6)
    ready = "PALMS is ready. Hold up an open hand."
    assert shown[:2] == [no, ready] and shown[-2:] == [no, ready]
    assert "Something went wrong. PALMS goes on." in shown
    order = list(dict.fromkeys(states))
    assert order[:4] == [("starting",), ("trouble", no), ("ready", ""), ("in use", "")] or \
        order[:5] == [("starting",), ("starting", ""), ("trouble", no), ("ready", ""), ("in use", "")]


def test_the_icon_ends_it(desktop, monkeypatch):
    from palms import tray
    made, start = [], tray.Tray.__init__
    monkeypatch.setattr(tray.Tray, "__init__",
                        lambda self, *a: (made.append(self), start(self, *a))[0])
    later(0.8, lambda: made[0]._menu.actions()[-1].trigger())
    began = time.perf_counter()
    assert palms(person((9.0, Shape.PALM)), 8.0) == 0
    assert time.perf_counter() - began < 4.0


def test_lasting_trouble_is_told_once(desktop, capsys):
    no, light = "The camera is used by another program.", (0.2, Shape.PALM)
    palms(person((0.3, no), light, (0.3, no), (9.0, Shape.PALM)), 1.6)
    assert capsys.readouterr().out.count(no) == 2                 # and again when it is back


def test_nothing_waits_for_the_window(monkeypatch):
    """Selecting text in a console window stops whoever prints there."""
    selected, printed = threading.Event(), []

    class Window:
        def write(self, text):
            selected.wait()
            printed.append(text)

        def flush(self):
            pass

    monkeypatch.setattr(sys, "stdout", Window())
    voice = app._Voice()
    start = time.perf_counter()
    for _ in range(1000):
        voice.say("Click.")
    assert time.perf_counter() - start < 0.5 and not printed
    selected.set()
    voice.finish()
    lines = "".join(printed).splitlines()
    assert 200 <= len(lines) <= 201 and all(line.endswith("Click.") for line in lines)
