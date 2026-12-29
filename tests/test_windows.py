"""PALMS uses real windows, with the real cursor. Only on request, like test_real.py:

    PALMS_REAL=1   pytest tests/test_windows.py

It only ever presses a button over a window that these tests opened themselves.
"""

import os
import time

import numpy as np
import pytest

from palms import system
from palms.screens import read_screens
from palms.shapes import Shape
from palms.system.kinds import fitted, middle
from tests.person import use
from tests.real import CURSOR, boards, panes, screen                          # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("PALMS_REAL"), reason="clicks for real")
KEY = system.Cursor.key                                   # (the tests put another one there)


@pytest.mark.parametrize("where", ["laptop", "tv"])
def test_every_button(boards, where):                             # noqa: F811
    here = screen(where)
    board = boards(here)
    spots = board.ready

    def act(me):
        me.look(here, 1.2)
        me.aim(*spots["button"])
        me.pinch()                                        # a click
        me.rest()
        me.aim(*spots["charlie"][1])
        me.pinch()                                        # a double-click
        me.go(0.07)
        me.pinch()
        me.go(0.6)
        me.rest()
        me.aim(*spots["bravo"][0])
        me.drag(*spots["echo"][2])                        # select
        me.go(0.3)
        me.rest()
        me.aim(*spots["golf"][1])
        me.pinch(shape=Shape.PINCH_RING)                  # the middle button
        me.go(0.5)
        me.pinch(shape=Shape.PINCH_MIDDLE)                # the menu
        me.go(0.6)
        me.rest()
        me.aim(*spots["charlie"][0])
        me.pinch()                                        # away with it
        me.go(0.5)

    use(act)
    notes = board.notes()
    print("\n" + "\n".join(str(n)[:150] for n in notes if n["what"] not in ("ready", "moved", "selected")))
    assert len([n for n in notes if n["what"] == "clicked"]) == 1
    first = next(n for n in notes if n["what"] == "press")
    assert first["on"] == "button" and np.abs(np.subtract(first["at"], spots["button"])).max() <= 5
    assert len([n for n in notes if n["what"] == "double"]) == 1
    texts = [n["text"] for n in notes if n["what"] == "selected"]
    assert "charlie" in texts
    longest = max(texts, key=len).split("\u2029")
    assert len(longest) == 3 and longest[0].startswith(("bravo charlie", "ravo", " bravo"))
    assert longest[2].rstrip().endswith(("delta echo", "delta ech"))
    assert [n["button"] for n in notes if n["what"] == "press" and n["button"] != "left"] == \
        ["middle", "right"]
    assert len([n for n in notes if n["what"] == "menu"]) == 1


@pytest.mark.parametrize("where", ["laptop", "tv"])
def test_scrolling(boards, where):                             # noqa: F811
    here = screen(where)
    board = boards(here)
    marks = []

    def act(me):
        me.look(here, 1.2)
        me.aim(*board.ready["golf"][1])
        for right, up in ((0, 0.12), (0, 0.12), (0, -0.10), (-0.12, 0), (0.12, 0)):
            me.go(0.13, shape=Shape.TWO)
            me.go(0.4)
            me.go(0.45, right, up)
            me.go(0.3)
            marks.append(len(board.notes()))
            me.rest()
        me.go(0.2)

    use(act)
    notes = board.notes()
    turned = [np.sum([n["by"] for n in notes[a:b] if n["what"] == "wheel"], axis=0)
              for a, b in zip([0] + marks, marks)]
    lines = [n["line"] for n in notes if n["what"] == "down to"]
    print("\nwheel (across, forwards):", [t.tolist() for t in turned], "| lines:", max(lines), "then",
          lines[-1], "| events:", len(board.notes("wheel")))
    natural = 1 if CURSOR.follows() else -1
    assert turned[0][1] * natural < -500 and turned[1][1] * natural < -500
    assert turned[2][1] * natural > 400
    assert turned[3][0] * natural < -500 and turned[4][0] * natural > 500
    if natural == 1:                                      # it goes with the hand: up is further down
        assert 25 < max(lines) < 100 and lines[-1] < max(lines) - 8
    top = lines.index(max(lines))                         # one way, then the other, and never jerks
    steps = *np.diff(lines[:top + 1]), *-np.diff(lines[top:])
    assert min(steps) >= -1 and not board.notes("press")  # (a slow computer can be a line ahead)


def test_a_window_goes_to_the_other_screen(boards):
    """By its title bar, as with a mouse: look over there, and move on past the edge."""
    laptop, tv = screen("laptop"), screen("tv")
    board = boards(laptop, 700, 420)
    grip = board.ready["grip"]
    here, over = (read_screens()[which].rect for which in (laptop, tv))
    way = np.subtract(middle(over), middle(here))
    way = np.where(np.abs(way) == np.abs(way).max(), np.sign(way), 0)       # over there, on the desktop

    def deep():
        """How many pixels the cursor is beyond the edge between the two."""
        for at, begin, end, step in zip(CURSOR.where(), over[:2], over[2:], way):
            if step:
                return at - begin if step > 0 else end - at

    def act(me):
        me.look(laptop, 1.2)
        me.aim(*grip)
        me.go(0.1, right=0.01)
        me.go(0.2, shape=Shape.PINCH)
        me.go(0.5, right=0.04, up=0.03)
        me.look(tv, 0.6)
        end = time.perf_counter() + 6
        while deep() < 500:
            assert time.perf_counter() < end, f"it never got there: {CURSOR.where()}"
            me.at = me.at + 0.012 * way * (1, -1)
            me.picture()
        me.go(0.4)
        me.go(0.1, right=-0.01, shape=Shape.POINT)
        me.go(0.5)

    use(act)
    a, b, c, d = board.notes("moved")[-1]["box"]
    assert over[0] <= (a + c) / 2 < over[2] and over[1] <= (b + d) / 2 < over[3]


# -- a fist holds a window ---------------------------------------------------
def test_carrying_a_window(panes):
    """Grab it, look at the other screen, let go. And back again, to the very same place."""
    laptop, tv = screen("laptop"), screen("tv")
    screens, pane, after = read_screens(), panes(laptop), []

    def carry(me, to):
        me.grab()
        me.look(to, 0.9)
        me.go(0.8, shape=Shape.PALM)
        after.append(pane.now)

    def act(me):
        me.look(laptop, 1.2)
        carry(me, tv)
        carry(me, laptop)
        me.grab()                                         # and one that is put down where it is
        me.go(0.6, shape=Shape.PALM)
        after.append(pane.now)

    first = pane.now
    use(act)
    print("\n", first, *after, sep="\n ")
    assert screens[tv].contains(*middle(after[0]["box"])) and after[0]["active"]
    there = fitted(first["box"], screens[laptop].work, screens[tv].work)
    assert np.abs(np.subtract(after[0]["box"], there)).max() <= 1
    for now in after[1:]:
        assert (now["state"], now["active"]) == ("normal", True)
        assert np.abs(np.subtract(now["box"], first["box"])).max() <= 1


def test_two_fists_and_a_window(panes):
    """Pull it large, carry it like that, and put it away."""
    laptop, tv = screen("laptop"), screen("tv")
    screens, pane, after = read_screens(), panes(laptop), []

    def pull(me, apart):
        me.go(0.9, shape=Shape.PALM, left=Shape.PALM)
        me.go(0.1, shape=Shape.FIST)
        me.go(0.4, left=Shape.FIST)
        me.go(0.5, apart=apart)
        me.go(0.5, shape=Shape.PALM, left=Shape.PALM)
        after.append(pane.now)

    def act(me):
        me.look(laptop, 1.2)
        pull(me, 0.25)
        me.left = None
        me.grab()
        me.look(tv, 0.9)
        me.go(0.8, shape=Shape.PALM)
        after.append(pane.now)
        me.go(0.4, right=-0.10)
        pull(me, -0.20)

    use(act)
    print("\n", *after, sep="\n ")
    assert [a["state"] for a in after] == ["maximised", "maximised", "minimised"]
    assert screens[laptop].contains(*middle(after[0]["box"]))
    assert screens[tv].contains(*middle(after[1]["box"]))


def test_throwing_windows_away(panes):
    """The one thrown closes, the one below it stays. One that is caught again stays as well. But
    a hand that comes back and closes there wants the next one."""
    laptop = screen("laptop")
    below, top, after = panes(laptop, width=820, height=520), panes(laptop), []

    def act(me):
        me.look(laptop, 1.2)
        me.grab()
        me.throw()
        me.go(0.2, right=0.02)                            # there is still time
        after.append(top.process.poll())
        me.go(0.6, shape=Shape.FIST)                      # caught
        me.go(0.8)
        me.go(0.8, shape=Shape.PALM)
        after.append(top.process.poll())
        me.go(0.4, *(me.home - me.at))
        me.grab()
        me.throw()
        me.go(0.4, *(me.home - me.at))
        me.go(0.7, shape=Shape.FIST)
        me.go(0.7, shape=Shape.PALM)
        after.append(top.process.poll())

    use(act)
    print("\n", [n for n in top.notes() if n["what"] != "is"], after)
    assert after == [None, None, 0]
    assert [n["what"] for n in top.notes() if n["what"] != "is"] == ["ready", "asked to close", "closed"]
    assert not below.notes("asked to close") and below.process.poll() is None


def test_unsaved_work_is_safe(panes):
    """It is asked to close, as by its X. So it can still ask back, and stays."""
    laptop = screen("laptop")
    pane, after = panes(laptop, "asks"), []

    def act(me):
        me.look(laptop, 1.2)
        me.grab()
        me.throw()
        end = time.perf_counter() + 6                     # some take a while to open a question
        while not pane.notes("asks") and time.perf_counter() < end:
            me.picture()
        me.go(1.4)
        after.append((pane.process.poll(), [n["what"] for n in pane.notes() if n["what"] != "is"]))

    use(act)
    assert after == [(None, ["ready", "asked to close", "asks"])]


# -- other apps --------------------------------------------------------------
def test_changing_between_apps(panes, monkeypatch):
    """With the real keys. Three windows of this test were in use last, so it stays among
    them: a swipe goes to the one before, two right after each other to the one before that."""
    monkeypatch.setattr(system.Cursor, "key", KEY)
    laptop, after = screen("laptop"), []
    mine = [panes(laptop, width=600 + 80 * i) for i in range(3)]

    def front(me):
        me.go(1.4)
        after.append([i for i, pane in enumerate(mine) if pane.now["active"]])

    def act(me):
        me.look(laptop, 1.2)
        front(me)
        for swipes in ([-0.30], [0.28], [-0.30, -0.30]):
            for right in swipes:
                me.swipe(right)
            front(me)

    use(act)
    assert after == [[2], [1], [2], [0]]
