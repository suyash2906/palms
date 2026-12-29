"""Two fingers up scroll what is under the cursor. And nothing else does."""

import numpy as np
import pytest

from palms.shapes import Shape
from tests import fake
from tests.test_buttons import Person
from tests.test_screens import ABOVE, PANEL, TV


class Reader(Person):
    """Awake, the cursor at rest, and two fingers up."""

    def __init__(self, metres=2.0, seed=0):
        super().__init__(metres, seed)
        self.go(0.13, right=0.01, up=0.015, shape=Shape.TWO).go(0.4)
        assert not self.page.any()

    @property
    def page(self):
        """How far the wheel went: (forwards, right), in 120ths of a notch."""
        return np.sum(self.desktop.wheeled, axis=0) if self.desktop.wheeled else np.zeros(2)

    def rested(self):
        """The cursor is where it was, and nothing was pressed."""
        return np.abs(np.subtract(self.cursor, self.there)).max() <= 6 and not self.did


@pytest.mark.parametrize("metres", [0.7, 2.1])
@pytest.mark.parametrize("right,up,axis,way", [(0, 0.12, 0, -1), (0.01, -0.12, 0, 1),
                                               (0.12, 0.02, 1, -1), (-0.12, 0, 1, 1)])
def test_the_page_goes_with_the_hand(metres, right, up, axis, way):
    s = Reader(metres).go(0.5, right=right, up=up).go(0.3)
    assert 500 < way * s.page[axis] < 1600 and s.page[1 - axis] == 0
    assert s.rested() and s.said.count("Scrolling.") == 1


def test_a_long_page_is_scrolled_in_several_goes():
    """Up with two fingers, back with an open hand: like lifting them off a touchpad."""
    s, last = Reader(), 0
    for _ in range(4):
        s.go(0.5, up=0.12).go(0.1)
        assert s.page[0] < last - 500
        last = s.page[0]
        s.go(0.13, shape=Shape.PALM, right=0.01).go(0.5, up=-0.12)
        assert abs(s.page[0] - last) < 60
        s.go(0.13, shape=Shape.TWO, right=-0.01).go(0.2)
        assert abs(s.page[0] - last) < 60
    assert s.rested()


def test_relaxing_the_fingers_does_not_scroll():
    s = Reader().go(0.5, up=0.12).go(0.3)
    there = s.page[0]
    for shape in (Shape.POINT, Shape.FIST, Shape.PALM):
        s.go(0.15, right=0.02, up=-0.03, shape=shape).go(0.3)
        assert abs(s.page[0] - there) < 45, shape
        s.go(0.15, right=-0.02, up=0.03, shape=Shape.TWO).go(0.3)
        assert abs(s.page[0] - there) < 45, shape


def test_a_stroke_can_end_on_the_move():
    """It goes on from there, rather than springing back."""
    s = Reader().go(0.25, up=0.10)
    far = s.page[0]
    s.go(0.25, up=0.05, shape=Shape.PALM).go(0.3)
    assert s.page[0] < 0.9 * far < -200


def test_a_quick_hand_that_looks_different_goes_on():
    s = Reader()
    whole = Reader().go(0.5, up=0.15).go(0.3).page[0]
    start = s.at.copy()
    for i in range(1, 16):
        k = i / 15
        s.at = start + np.array([0, 0.15]) * k ** 3 * (10 - 15 * k + 6 * k * k)
        s.shape = Shape.POINT if i in (6, 7, 8, 9) else Shape.PALM if i == 11 else Shape.TWO
        s.picture()
    s.go(0.3)
    assert abs(s.page[0] - whole) < 0.25 * abs(whole) and s.rested()


def test_lowering_the_hand_leaves_the_page():
    s = Reader().go(0.5, up=0.12).go(0.5)
    there = s.page[0]
    s.go(0.5, up=-0.75).go(0.5)
    assert not s.control.awake and abs(s.page[0] - there) < 90


def test_the_page_under_the_look_is_the_one_that_scrolls():
    s = Reader().go(0.5, up=0.10).go(0.3)
    s.go(1.0, look=TV)
    assert s.pointer.screen == TV and s.cursor[1] < 0     # with two fingers still up
    before = s.page[0]
    s.go(0.5, up=-0.10).go(0.3)
    assert s.page[0] > before + 400 and s.cursor[1] < 0


def test_a_glance_does_not_interrupt_a_stroke():
    s = Reader()
    s.eyes = np.array(ABOVE[TV].centre_mm, float)
    for _ in range(20):
        s.go(1 / 30, up=0.4 / 30)
        assert s.pointer.screen == PANEL
    s.go(0.5)
    assert s.pointer.screen == TV and s.page[0] < -1500


def test_then_a_click_is_a_click():
    s = Reader().go(0.5, up=0.12).go(0.2)
    s.go(0.13, shape=Shape.POINT).go(0.4).pinch().go(0.3)
    assert s.what == ["left down", "left up"]
    assert np.abs(np.subtract(s.did[0][1], s.there)).max() <= 12


def test_the_second_hand_does_not_scroll():
    s = Person()
    for i in range(30):
        s.others = [fake.hand(Shape.TWO, (-0.3, -0.2 + i / 100), s.metres, id=2, right=False)]
        s.picture()
    assert not s.desktop.wheeled
