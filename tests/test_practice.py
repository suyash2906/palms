"""The practice, done by someone who knows all the gestures. Nothing of it is real: neither the
cursor, nor the screens, nor the time limit."""

import dataclasses
import gzip
import json
import time

import numpy as np
import pytest

from palms import practice, system
from palms.practice import KINDS, Practice, Step, packed, program, unpacked
from palms.shapes import Shape
from tests import fake
from tests.person import Person, use
from tests.test_app import desktop                                # noqa: F401
from tests.test_screens import ABOVE, LAPTOP as ONE

TV, LAPTOP = 0, 1


class Watched(Practice):
    """So that the person can see what it asks for."""

    now = None

    def __init__(self, *how):
        Watched.now = self
        super().__init__(*how)


def both(me, shape, right, seconds=0.6):
    """A second hand, held up open first. Then both make that ``shape`` and move apart."""
    me.left_at = np.array([-0.18, -0.12])
    me.go(0.4, shape=Shape.PALM, left=Shape.PALM)
    me.go(0.4, shape=shape, left=shape)
    me.go(seconds, apart=right)
    me.go(0.3)
    me.go(0.3, shape=Shape.PALM, left=Shape.PALM)
    me.left = None
    me.rest()


def flick(me, side):
    me.go(0.5, shape=Shape.THUMB)
    me.go(0.13, right=0.22 * side)
    me.go(0.13, right=-0.22 * side)


def lean(me, side):
    me.go(0.6, shape=Shape.THUMB)
    for tilt in (*range(0, 46, 9), *[45] * 45, *range(45, -1, -9)):
        me.tilt = tilt * side
        me.picture()
    me.tilt = 0.0


def drag(me, p):
    me.aim(*p.ball)
    me.drag(*p.target[:2])


def scroll(me, p):
    me.go(0.2, shape=Shape.TWO)
    me.go(0.3)
    end = time.perf_counter() + 8
    while abs(p.page) > 30 and time.perf_counter() < end:
        me.at = me.at + (0, 0.006 if p.page > 0 else -0.006)       # the page goes with the hand
        me.picture()
    me.go(0.6)


def carry(me, p):
    me.grab()
    me.look(1 - p.step.screen)
    me.go(0.5, shape=Shape.PALM)


def catch(me, _p):
    me.grab()
    me.throw()
    me.go(0.5, shape=Shape.FIST)
    me.go(0.5, shape=Shape.PALM)


HOW = {
    "point": lambda me, p: (me.aim(*p.target[:2]), me.go(0.4)),
    "speed": lambda me, p: (me.aim(*p.target[:2], near=4), me.go(0.4)),
    "click": lambda me, p: (me.aim(*p.target[:2]), me.pinch()),
    "double": lambda me, p: (me.aim(*p.target[:2]), me.pinch(), me.go(0.07), me.pinch()),
    "right": lambda me, p: (me.aim(*p.target[:2]), me.pinch(shape=Shape.PINCH_MIDDLE)),
    "middle": lambda me, p: (me.aim(*p.target[:2]), me.pinch(shape=Shape.PINCH_RING)),
    "drag": drag, "scroll": scroll, "carry": carry, "catch": catch,
    "throw": lambda me, p: (me.grab(), me.throw(), me.go(0.9)),
    "larger": lambda me, p: both(me, Shape.FIST, 0.24),
    "away": lambda me, p: both(me, Shape.FIST, -0.20),
    "bigger": lambda me, p: both(me, Shape.PINCH, 0.40),
    "smaller": lambda me, p: both(me, Shape.PINCH, -0.22),
    "swipe": lambda me, p: (me.go(0.5, shape=Shape.PALM), me.swipe(right=0.4)),
    "all windows": lambda me, p: (me.go(0.5, shape=Shape.PALM), me.swipe(up=0.35)),
    "play": lambda me, p: (me.go(0.7, shape=Shape.THUMB), me.go(0.4, shape=Shape.PALM)),
    "louder": lambda me, p: lean(me, 1), "quieter": lambda me, p: lean(me, -1),
    "next": lambda me, p: flick(me, 1), "previous": lambda me, p: flick(me, -1),
}


def pupil(me):
    """Does whatever the practice asks for."""
    p = Watched.now
    me.look(TV, 1.0)
    while p.phase != "done":
        n, step = p.n, p.step
        if p.phase != "do":
            me.picture()
            continue
        if step.kind == "rest":
            me.go(0.3, up=-0.75)
            me.go(1.0)
            me.go(0.3, up=0.75, shape=Shape.PALM)
            me.go(2.5)
        elif step.kind == "free":
            me.go(0.5)
            continue
        else:
            me.rest()
            if np.any(me.eyes != ABOVE[step.screen].centre_mm):
                me.look(step.screen, 0.7)
            HOW[step.kind](me, p)
        for _ in range(60):                               # it takes notice in a moment
            if p.n != n or p.phase == "done":
                break
            me.picture()
    me.go(0.3)


@pytest.fixture
def does(desktop, monkeypatch, tmp_path):                          # noqa: F811
    monkeypatch.setattr(system, "beep", lambda *_: None)
    monkeypatch.setattr(system, "come_forward", lambda _window: None)
    monkeypatch.setattr(Practice, "WELL", 0.1)

    def does(*steps, seconds=30, by=pupil):
        monkeypatch.setattr(practice, "program", lambda *_how: list(steps))
        use(by, seconds, kind=Watched)
        return Watched.now, saved(tmp_path)
    return does


def saved(folder):
    [file] = folder.glob("practice-*.json.gz")
    with gzip.open(file, "rt", encoding="utf-8") as lines:
        return [json.loads(line) for line in lines]


@pytest.mark.parametrize("kinds", [("point", "click", "double"), ("right", "middle", "drag", "scroll"),
                                   ("throw", "carry", "catch"), ("larger", "away", "bigger", "smaller"),
                                   ("swipe", "all windows", "play"),
                                   ("louder", "quieter", "next", "previous")],
                         ids=lambda kinds: "-".join(kinds).replace(" ", "-"))
def test_every_gesture_counts(does, desktop, kinds):               # noqa: F811
    p, lines = does(*[Step(kind, i % 2, (0.6, 0.7)) for i, kind in enumerate(kinds)])
    assert [(r["kind"], r["ok"]) for r in p.results] == [(kind, True) for kind in kinds]
    # Nothing but the cursor is real.
    assert not desktop.did and not desktop.keys and not desktop.wheeled and not desktop.zoomed
    assert [value for what, value in lines if what == "results"][-1] == \
        [[kind, 1, 1] for kind in kinds]


def test_a_throw_counts_at_once(does):
    """And there is time for it to close, or for a second thought, before the next one begins."""
    p, lines = does(Step("throw", TV), Step("throw", LAPTOP))
    assert [r["ok"] for r in p.results] == [True, True]
    when = {name: [v[0] for w, v in lines if w == name] for name in ("over", "begin")}
    closed = [v[0] for w, v in lines if w == "did" and v[3:5] == ["window", "closed"]]
    assert len(closed) == 2 and when["over"][0] < closed[0] - 1 < closed[0] < when["begin"][1]


def test_a_window_that_is_gone_comes_back(does):
    """Not caught in time: there is another one to try it with. And it says what went wrong."""
    tips = []

    def by(me):
        p = Watched.now
        me.look(TV, 1.0)
        me.grab()
        me.go(0.5, shape=Shape.PALM)                      # not thrown at all
        tips.append(p.tip)
        me.grab()
        tips.append(p.tip)
        me.throw()
        me.go(3.0)                                        # not caught
        tips.append(p.tip)
        catch(me, p)
        me.go(1.0)
    p, _ = does(Step("catch", TV), by=by)
    assert [r["ok"] for r in p.results] == [True]
    assert tips[0].startswith("Put down. First throw it away") and tips[1] == ""
    assert tips[2].startswith("Too late")


def test_a_break_lasts_as_long_as_its_owner_wants(does):
    p, lines = does(Step("rest"), Step("swipe"))
    assert [(r["kind"], r["ok"]) for r in p.results] == [("rest", True), ("swipe", True)]
    assert p.results[0]["seconds"] >= 3
    asleep = [value for what, value in lines if what == "did" and value[1] == 0 and
              str(value[-1]).startswith("Asleep")]
    assert len(asleep) == 1


def test_it_shows_which_part_comes_next(does):
    parts = {}

    def by(me):
        p, real = Watched.now, Watched.part
        def part(self):
            n = real(self)
            if self.phase == "do" and n not in parts.setdefault(self.step.kind, []):
                parts[self.step.kind].append(n)
            return n
        Watched.part = part
        try:
            pupil(me)
        finally:
            del Watched.part
    kinds = ("throw", "catch", "carry", "larger", "away", "bigger", "smaller", "play")
    p, _ = does(*[Step(kind, TV) for kind in kinds], by=by, seconds=60)
    assert all(r["ok"] for r in p.results)
    assert {kind: sorted(seen) for kind, seen in parts.items()} == \
        {**{kind: [0, 1, 2] for kind in kinds}, "throw": [0, 1], "play": [0, 1]}
    assert all(KINDS[kind][1].count("\n") == max(parts[kind]) for kind in kinds)


def clumsy(me):
    """Holds a hand up, and does nothing with it."""
    p = Watched.now
    me.look(TV, 0.3)
    while p.phase != "done":
        me.go(0.2, shape=Shape.PALM)


def test_what_does_not_work_is_left_alone_after_two_times(does):
    p, lines = does(*[Step("throw", TV, seconds=0.5)] * 5, Step("play", TV, seconds=0.5), by=clumsy)
    assert [r["kind"] for r in p.results] == ["throw", "throw", "play"]
    assert not any(r["ok"] for r in p.results) and p.table() == [("throw", 0, 2), ("play", 0, 1)]


def test_it_ends_if_nobody_is_there(does, monkeypatch):
    monkeypatch.setattr(Practice, "ALONE", 1.5)
    ended = []

    def nobody(me):
        me.look(TV, 0.1)
        me.shape, began = Shape.POINT, time.perf_counter()
        while not Person.end.is_set() and time.perf_counter() - began < 10:
            me.picture()
        ended.append(time.perf_counter() - began)
    p, _ = does(Step("click"), by=nobody)
    assert ended[0] < 4 and p.phase == "walk"


def test_the_recording_holds_what_was_seen(does):
    _, lines = does(Step("play", TV))
    whats = [what for what, _ in lines]
    assert whats[:2] == ["screens", "steps"] and whats[-1] == "results"
    seen = [unpacked(value[0]) for what, value in lines if what == "saw"]
    assert len(seen) > 40 and all(np.diff([o.t for o in seen]) > 0)
    begin, over = ([v for w, v in lines if w == name] for name in ("begin", "over"))
    assert begin[0][0] < over[0][0] and over[0][1:] == [0, True]


def test_an_observation_comes_out_as_it_went_in():
    before = fake.see(3.21, fake.hand(Shape.PINCH, metres=1.7, noise=1.0),
                      fake.hand(Shape.FIST, (-0.3, 0.1), right=False, id=2), face=fake.face(t=3.2))
    before.hands[1].guessed = True
    after = unpacked(json.loads(json.dumps(packed(before))))
    for a, b in ((before, after), *zip(before.hands, after.hands), (before.face, after.face)):
        for field in dataclasses.fields(a):
            if field.name not in ("hands", "face"):
                x, y = getattr(a, field.name), getattr(b, field.name)
                assert np.allclose(x, y, atol=0.06), field.name
    empty = unpacked(json.loads(json.dumps(packed(fake.see(1.0)))))
    assert empty.hands == [] and empty.face is None


# -- what is asked for -------------------------------------------------------
def test_the_whole_program():
    steps = program(ABOVE, np.random.default_rng(0))
    kinds = [s.kind for s in steps]
    assert set(kinds) == set(KINDS) - {"speed"} and kinds[0] == "point" and kinds[-1] == "free"
    assert not any(a == b == "rest" for a, b in zip(kinds, kinds[1:]))
    for kind in ("click", "right", "throw"):              # both screens, and equally often
        on = [s.screen for s in steps if s.kind == kind]
        assert on.count(TV) == on.count(LAPTOP) >= 2
    assert {s.wide for s in steps if s.kind == "click"} == {90, 60, 36}


def test_a_part_of_it():
    steps = program(ABOVE, np.random.default_rng(0), ("throw", "swipe"))
    assert [s.kind for s in steps] == ["throw"] * 4 + ["rest"] + ["swipe"] * 4
    assert all(s.kind == "free" and s.seconds == 300
               for s in program(ABOVE, np.random.default_rng(0), ("free",), 300))


def test_two_speeds_of_the_cursor(does, monkeypatch, capsys):
    steps = program(ABOVE, np.random.default_rng(0), ("speed",))
    assert [s.speed for s in steps] == [1.0] * 5 + [practice.FASTER] * 10 + [1.0] * 5
    ways = [np.hypot(1920 * (a.at[0] - b.at[0]), 1080 * (a.at[1] - b.at[1]))
            for a, b in zip(steps, steps[1:])]
    assert max(ways) < 1.06 * min(ways)                   # as far each time
    p, _ = does(*[Step("speed", TV, (0.4 + 0.1 * (i % 2), 0.7), speed=s)
                  for i, s in enumerate((1.0, 1.0, 1.5, 1.5))])
    assert [r["ok"] for r in p.results] == [True] * 4
    speeds = p.speeds()
    assert [speed for speed, _ in speeds] == [1.0, 1.5] and all(0.3 < s < 9 for _, s in speeds)
    assert speeds[1][1] == p.results[3]["seconds"]        # the first of each does not count
    assert "with speed = 1.5 in config.toml" in capsys.readouterr().out


def test_what_the_screens_are_called():
    tv, laptop = ABOVE
    twin = dataclasses.replace(tv, device="another", rect=(1920, -1080, 3840, 0))
    assert [practice._called(s, ABOVE) for s in ABOVE] == [tv.name, "laptop"]
    assert [practice._called(s, (tv, twin)) for s in (tv, twin)] == ["other screen"] * 2


def test_with_a_single_screen():
    steps = program([ONE], np.random.default_rng(0))
    assert {s.screen for s in steps} == {0} and "carry" not in [s.kind for s in steps]


def test_a_gesture_that_does_not_exist(capsys):
    assert practice.main(["thrwo"]) == 1
    assert "There is no 'thrwo'" in capsys.readouterr().out


# -- the drawings ------------------------------------------------------------
def test_there_is_a_picture_of_every_gesture():
    from PySide6.QtWidgets import QApplication

    from palms import pictures
    app = QApplication.instance() or QApplication(["test"])       # noqa: F841
    assert {picture for _, _, picture in KINDS.values()} <= set(pictures.GESTURES)
    shown = [card[0] for row in pictures._SHEET for card in row[2]]
    assert len(shown) == len(set(shown)) == 21 and set(shown) <= set(pictures.GESTURES)
    page = pictures.sheet()
    assert page.width() > 2000 and not page.isNull()


def test_the_logo_comes_in_every_size(tmp_path):
    """As a file for Windows, and that is the one which lies in the project."""
    from PySide6.QtGui import QImageReader
    from PySide6.QtWidgets import QApplication

    from palms import config, pictures
    app = QApplication.instance() or QApplication(["test"])       # noqa: F841
    (tmp_path / "logo.ico").write_bytes(pictures.icon())
    for file in (tmp_path / "logo.ico", config.ROOT / "palms.ico"):
        reader, sizes = QImageReader(str(file)), []
        for i in range(reader.imageCount()):
            reader.jumpToImage(i)
            picture = reader.read()
            sizes.append(picture.width())
            assert picture.pixelColor(0, 0).alpha() < 40          # its corners are round,
            assert picture.pixelColor(picture.width() // 2, picture.height() // 3).blue() > 200
        assert tuple(sizes) == pictures.SIZES                     # and a finger is in the middle
