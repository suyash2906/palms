"""Pinches become clicks, double-clicks and drags. And nothing else does."""

import numpy as np
import pytest

from palms.shapes import Shape
from tests.test_gestures import Scene
from tests.test_screens import PANEL, TV


class Person(Scene):
    """Awake and pointing, with the cursor at rest."""

    def __init__(self, metres=2.0, seed=0):
        super().__init__(metres, seed)
        self.go(0.6).go(0.4, shape=Shape.POINT).go(0.5, right=0.06).go(0.5)
        self.there = self.cursor
        assert self.control.awake and not self.did

    @property
    def did(self):
        return self.desktop.did

    @property
    def what(self):
        return [what for what, _ in self.did]

    def pinch(self, seconds=0.13, shape=Shape.PINCH, shift=0.02, back=Shape.POINT):
        """Closing and opening the fingers moves the hand by some 2 cm. For the middle and the
        ring finger everybody opens the hand first: the thumb lies on them otherwise."""
        if shape is not Shape.PINCH:
            self.go(0.2, shape=Shape.PALM)
            back = Shape.PALM
        self.go(0.10, right=shift, up=-shift / 2)
        self.go(seconds, shape=shape)
        return self.go(0.10, right=-shift, up=shift / 2, shape=back)


@pytest.mark.parametrize("metres", [0.7, 2.1])
@pytest.mark.parametrize("shape,button", [(Shape.PINCH, "left"), (Shape.PINCH_MIDDLE, "right"),
                                          (Shape.PINCH_RING, "middle")])
def test_a_click_lands_where_the_cursor_rested(metres, shape, button):
    s = Person(metres)
    s.pinch(shape=shape).go(0.5)
    assert s.what == [f"{button} down", f"{button} up"]
    for _, place in s.did:
        assert np.abs(np.subtract(place, s.there)).max() <= 4
    assert sum("lick" in text for text in s.said) == 1


def test_a_click_from_an_open_hand():
    s = Person().go(0.4, shape=Shape.PALM).go(0.5, right=-0.1)
    s.pinch(back=Shape.PALM).go(0.3)
    assert s.what == ["left down", "left up"]
    assert np.abs(np.subtract(s.did[0][1], s.there)).max() <= 8


@pytest.mark.parametrize("closed,apart", [(0.10, 0.10), (0.13, 0.20), (0.20, 0.30)])
def test_a_double_click(closed, apart):
    s = Person()
    s.pinch(closed).go(apart - 0.1 if apart > 0.1 else 0.03).go(0.0)
    times = []
    old = s.desktop.button
    s.desktop.button = lambda *a: (times.append(s.t), old(*a))
    s.pinch(closed, shift=0.01).go(0.4)
    assert s.what == ["left down", "left up"] * 2
    assert len({place for _, place in s.did}) == 1        # Windows allows it 2 pixels
    assert "Double-click." in s.said
    first, _, second, _ = s.desktop.before                # and many programs no other move
    assert set(s.desktop.moves[first:second]) <= {s.did[0][1]}


def test_after_a_click_the_cursor_goes_on_with_the_hand():
    s = Person()
    s.pinch().go(0.5, right=0.08).go(0.2)
    assert s.cursor[0] > s.there[0] + 250                 # at once, if the hand means it
    there = s.cursor
    s.pinch().go(0.5).go(0.5, right=0.015)
    assert 15 < s.cursor[0] - there[0] < 90               # and finely, a moment later


def test_slow_clicks_stay_single():
    s = Person()
    for _ in range(3):
        s.pinch().go(0.6)
    assert s.what == ["left down", "left up"] * 3 and "Double-click." not in s.said


def test_drag_and_drop():
    s = Person()
    s.go(0.10, right=0.02).go(0.25, shape=Shape.PINCH).go(0.6, right=0.10, up=-0.03).go(0.4)
    assert s.what == ["left down"] and s.mouse.held == "left"
    assert np.abs(np.subtract(s.did[0][1], s.there)).max() <= 4
    end = s.cursor
    assert end[0] > s.there[0] + 250 and end[1] > s.there[1] + 40
    s.go(0.10, right=-0.02, shape=Shape.POINT).go(0.5)
    assert s.what == ["left down", "left up"]
    assert np.abs(np.subtract(s.did[1][1], end)).max() <= 12       # not where opening moved it
    assert not s.mouse.held


def test_a_quick_hand_that_looks_open_does_not_drop_it():
    s = Person()
    s.go(0.25, shape=Shape.PINCH).go(0.4, right=0.05)
    for pictures in (1, 2, 3):
        s.go(pictures / 30, right=0.01, shape=Shape.PALM).go(0.2, right=0.01, shape=Shape.PINCH)
    assert s.what == ["left down"]


def test_holding_still_presses():
    """For arrows that repeat, or things that wait for a long press."""
    s = Person()
    s.go(0.10, right=0.02).go(0.35, shape=Shape.PINCH)
    assert not s.did
    s.go(0.3)
    assert s.what == ["left down"]
    s.go(0.3, shape=Shape.POINT)
    assert s.what == ["left down", "left up"]
    assert s.did[0][1] == s.did[1][1]


def test_dragging_to_the_other_screen():
    s = Person()
    s.go(0.3, shape=Shape.PINCH).go(0.4, up=0.05)
    s.go(0.8, look=TV)
    assert s.pointer.screen == PANEL                      # a glance alone takes nothing along
    s.go(0.7, up=0.16).go(0.3)
    assert s.pointer.screen == TV and s.what == ["left down"]
    s.go(0.4, shape=Shape.POINT)
    assert s.what == ["left down", "left up"] and s.did[1][1][1] < 0


def test_the_first_pictures_can_show_the_wrong_finger():
    s = Person().go(0.2, shape=Shape.PALM)
    s.go(0.10, right=0.02).go(2 / 30, shape=Shape.PINCH)
    s.go(3 / 30, shape=Shape.PINCH_MIDDLE).go(0.4, shape=Shape.PALM)
    assert s.what == ["right down", "right up"]


def test_a_pointing_hand_that_opens_or_closes_is_no_right_click():
    """Its thumb lies on the middle finger, and the other fingers stretch or bend one by one."""
    s = Person()
    for _ in range(3):
        s.go(0.13, shape=Shape.PINCH_MIDDLE).go(0.4, shape=Shape.PALM)
        s.go(0.13, shape=Shape.PINCH_MIDDLE).go(0.4, shape=Shape.POINT)
    assert not s.did
    s.go(0.6, shape=Shape.PINCH_MIDDLE).go(0.3, shape=Shape.PALM)  # but held like that it is one
    assert s.what == ["right down", "right up"]


@pytest.mark.parametrize("shape, button", [(Shape.PINCH_MIDDLE, "right"),
                                           (Shape.PINCH_RING, "middle")])
@pytest.mark.parametrize("before", [Shape.PALM, Shape.POINT])
def test_only_the_first_finger_holds_a_button_down(shape, button, before):
    """The thumb of a hand at rest lay on the middle finger for seconds, and that held the right
    button down."""
    s = Person().go(0.3, shape=before)
    s.go(1.0, shape=shape)
    assert not s.did                                      # slow, but still a click
    s.go(0.4, shape=Shape.PALM)
    assert s.what == [f"{button} down", f"{button} up"]
    s.go(0.5, shape=shape).go(1.2, right=0.10).go(0.4, shape=Shape.PALM)
    assert len(s.what) == 2
    s.go(0.5, right=0.05).go(0.2, shape=shape).go(0.3, shape=Shape.PALM).go(0.13, shape=shape)
    s.go(0.3, shape=Shape.PALM)
    assert s.what[2:] == [f"{button} down", f"{button} up"] * 2           # two single ones
    assert not any("Double" in line for line in s.said)


def test_nobody_saw_the_fingers_open():
    """It pinched, was a smear for a while, and is open now: was that one click, or two, or none?"""
    s = Person()
    s.go(0.10, shape=Shape.PINCH).go(0.4, guessed=True).go(0.3, shape=Shape.POINT)
    assert not s.did
    s.go(0.10, shape=Shape.PINCH).go(0.13, guessed=True).go(0.3, shape=Shape.POINT)
    assert s.what == ["left down", "left up"]


def test_a_pointing_finger_can_look_like_a_fist():
    """In dim light the tracker often takes it for a folded one."""
    s = Person()
    s.go(4 / 30, shape=Shape.PINCH).go(1 / 30, shape=Shape.POINT).go(2 / 30, shape=Shape.FIST)
    s.go(0.4, shape=Shape.POINT)
    assert s.what == ["left down", "left up"]


def test_what_is_no_click():
    s = Person()
    for shape in (Shape.PINCH, Shape.PINCH_MIDDLE, Shape.PINCH_RING):
        s.go(1 / 30, shape=shape).go(0.3, shape=Shape.POINT)       # one odd picture
    assert not s.did
    for passing in (Shape.PINCH, Shape.PINCH_MIDDLE):              # on the way to another shape
        for end in (Shape.FIST, Shape.THUMB):
            s.go(0.4, shape=Shape.PALM).go(3 / 30, shape=passing).go(0.5, shape=end)
        s.go(0.4, shape=Shape.POINT).go(2 / 30, shape=passing).go(0.5, shape=Shape.FIST)
    assert not s.did
    s = Person()
    s.go(4 / 30, shape=Shape.PINCH).go(0.8, hand=False)            # out of sight
    assert not s.did and not s.control.awake
    s = Person()
    s.go(2 / 30, shape=Shape.PINCH).go(0.45, up=-0.7).go(0.5)      # lowered, fingers relaxed
    assert not s.did and not s.control.awake


@pytest.mark.parametrize("closed", [Shape.FIST, Shape.THUMB])
@pytest.mark.parametrize("looks", [Shape.PINCH, Shape.PINCH_MIDDLE])
def test_an_opening_hand_is_no_click(closed, looks):
    """Its fingers pass the thumb on their way, and can look like a pinch for a while."""
    s = Scene().go(0.7).go(0.5, shape=closed)
    s.go(0.13, shape=looks).go(0.8, shape=Shape.PALM)
    assert not s.desktop.did
    rests = Shape.POINT if looks is Shape.PINCH else Shape.PALM
    s.go(0.4, shape=rests).go(0.13, shape=looks).go(0.4, shape=rests)
    assert len(s.desktop.did) == 2                        # but later it is one again


def test_a_sweeping_hand_is_no_click():
    """Two pictures in a row can be misread, the more so of a hand in motion."""
    s = Scene().go(0.7).go(0.6, shape=Shape.POINT)
    s.go(0.13, right=-0.10).go(0.07, right=-0.10, shape=Shape.PINCH)
    s.go(0.13, right=-0.06, shape=Shape.POINT).go(0.5)
    assert not s.desktop.did


def test_lowering_the_hand_drops_what_it_holds():
    s = Person()
    s.go(0.3, shape=Shape.PINCH).go(0.5, right=0.08).go(0.4)
    end = s.cursor
    s.go(0.45, up=-0.7).go(0.5)
    assert not s.control.awake and s.what == ["left down", "left up"]
    assert np.abs(np.subtract(s.did[1][1], end)).max() < 80
    s.go(1.0, hand=False)
    assert s.what == ["left down", "left up"]


@pytest.mark.parametrize("how", ["lost", "silent", "closing"])
def test_nothing_stays_pressed(how):
    s = Person()
    s.go(0.3, shape=Shape.PINCH).go(0.4, right=0.05)
    assert s.mouse.held == "left"
    if how == "lost":
        s.go(0.7, hand=False)
    elif how == "silent":
        s.control.check(s.t + 0.6)
    else:
        s.control.sleep("PALMS is closing")
    assert s.what == ["left down", "left up"] and not s.mouse.held


def test_the_real_mouse_takes_over_a_drag():
    s = Person()
    s.go(0.3, shape=Shape.PINCH).go(0.4, right=0.05)
    s.desktop.at = (1500, 900)                            # the user's hand is on the mouse
    s.go(0.1)
    assert s.did[1:] == [("left up", (1500, 900))]        # let go there, at once
    s.go(0.5, right=0.1).go(0.3, shape=Shape.POINT)
    s.pinch()
    assert len(s.did) == 2 and s.cursor == (1500, 900)    # and nothing more for a while
    s.go(1.2).pinch().go(0.2)
    assert s.what[2:] == ["left down", "left up"]


def test_a_resting_hand_that_cannot_be_read_drags_nothing():
    """The tracker can follow something behind it for a moment."""
    s = Person()
    s.go(0.13, shape=Shape.PINCH)
    for i in range(6):
        s.at = s.at + (0.03, 0.0)
        hand = s.fake_hand(guessed=True)
        s.t += 1 / 30
        s.see(hand)
    s.at = s.at - (0.18, 0.0)
    s.go(0.1).go(0.3, shape=Shape.POINT)
    assert s.what in (["left down", "left up"], []) and len({p for _, p in s.did}) <= 1


def test_clicks_leave_what_is_known_of_the_look_alone():
    """Many on one screen would teach PALMS that every look is one at that screen."""
    s = Person()
    before = s.look._x.seen.copy()
    s.pinch().go(0.5)
    assert len(s.did) == 2 and (s.look._x.seen == before).all()


def test_it_works_when_windows_is_slow():
    s = Person()
    s.desktop.behind = 3
    s.pinch().go(0.3)
    s.go(0.3, shape=Shape.PINCH).go(0.5, right=0.08).go(0.3).go(0.3, shape=Shape.POINT)
    assert s.what == ["left down", "left up"] * 2
