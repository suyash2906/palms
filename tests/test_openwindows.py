"""Which window it is, what it is called, and where it belongs on another screen. What PALMS
does to real ones is in test_windows.py."""

import pytest

from palms.system.kinds import Refused, Window, fitted
from palms.windows import OpenWindows
from tests.test_screens import ABOVE, PANEL, TV as TELLY

LAPTOP, TV = (0, 0, 1920, 1020), (0, -1080, 1920, -60)           # without their taskbars


def test_the_same_place_on_an_equal_screen():
    assert fitted((300, 200, 1000, 620), LAPTOP, TV) == (300, -880, 1000, -460)
    assert fitted(LAPTOP, LAPTOP, TV) == TV


@pytest.mark.parametrize("place", [(0, 0, 960, 1020), (960, 0, 1920, 1020), (480, 255, 1440, 765)])
def test_the_same_part_of_another_one(place):
    large = (1920, 0, 5760, 2100)
    out = fitted(place, LAPTOP, large)
    for i, (start, wide) in enumerate(((1920, 3840), (0, 2100))):
        size = (1920, 1020)[i]
        for j in (i, i + 2):
            assert abs((out[j] - start) / wide - place[j] / size) < 0.001
    assert all(abs(a - b) <= 1 for a, b in zip(fitted(out, large, LAPTOP), place))     # and back


def test_it_does_not_hang_over_the_edge():
    out = fitted((1500, -30, 2400, 700), LAPTOP, TV)
    assert out[0] >= TV[0] and out[1] >= TV[1] and out[2] <= TV[2] and out[3] <= TV[3]
    assert (out[2] - out[0], out[3] - out[1]) == (900, 730)
    assert fitted((-200, -200, 2500, 1500), LAPTOP, TV) == TV             # larger than the screen


def test_names_are_short():
    assert Window(1, 1, "Notes").name == "Notes"
    name = Window(1, 1, "A very long title of a page that somebody has open - Browser").name
    assert len(name) <= 40 and name.endswith("…")


class Desk:
    """Windows that are only made up, front to back."""

    def __init__(self, *windows):
        self.windows, self.did, self.fails = list(windows), [], None

    def stack(self):
        return list(self.windows)

    def there(self, window):
        return window in self.windows

    def hangs(self, handle):
        return handle == 9

    def close(self, handle):
        if self.fails:
            raise self.fails
        self.did.append(("close", handle))
        return "{} is still open." if handle == 2 else None

    def carry(self, handle, screens, to):
        self.did.append(("carry", handle, len(screens), to.name))


def window(handle, screen, **more):
    left, top, *_ = ABOVE[screen].rect
    return Window(handle, 1, f"window {handle}", (left + 100, top + 100, left + 500, top + 400), **more)


def test_the_one_on_top_of_a_screen():
    video, notes, mail, film = (window(1, PANEL, floats=True), window(2, PANEL), window(3, PANEL),
                                window(4, TELLY))
    windows = OpenWindows(desk=Desk(video, notes, film, mail))
    assert windows.top(ABOVE[PANEL]) is notes and windows.top(ABOVE[TELLY]) is film
    windows.desk.windows = [video, notes, window(3, PANEL, active=True)]
    assert windows.top(ABOVE[PANEL]).handle == 3          # the active one, wherever it lies
    windows.desk.windows = [window(1, PANEL, floats=True, active=True), notes]
    assert windows.top(ABOVE[PANEL]).handle == 1 and windows.top(ABOVE[TELLY]) is None


@pytest.mark.parametrize("handle, fails, says", [
    (1, None, "Closed window 1."), (2, None, "window 2 is still open."),
    (3, None, "window 3 is gone already."), (9, None, "window 9 does not react right now."),
    (1, Refused("{} has no X."), "window 1 has no X."),
    (1, RuntimeError("what?"), "That did not work with window 1: what?")])
def test_what_it_says(handle, fails, says):
    said, desk = [], Desk(*(window(n, TELLY) for n in (1, 2, 9)))
    windows, desk.fails = OpenWindows(said.append, desk), fails
    windows.close(window(handle, TELLY))
    windows.finish()
    assert [str(line) for line in said] == [says]
    desk.fails = None
    windows.carry(window(1, TELLY), ABOVE, ABOVE[PANEL])     # and it goes on after all that
    windows.finish()
    assert said[-1] == "Put window 1 on Laptop screen." and desk.did[-1] == ("carry", 1, 2, "Laptop screen")
