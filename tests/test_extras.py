"""Swipes, zooming with both hands, and a thumbs-up."""

import math

import pytest

from palms.keys import Keys
from palms.shapes import Shape
from palms.view import Note
from tests.test_gestures import Scene
from tests.test_mouse import Desktop

PALM, POINT, THUMB, PINCH = Shape.PALM, Shape.POINT, Shape.THUMB, Shape.PINCH
SWITCH = ["apps down", "tab down", "tab up", "apps up"]


# -- swipes -----------------------------------------------------------------
@pytest.mark.parametrize("metres", [0.6, 1.0, 2.1])
@pytest.mark.parametrize("right", [-0.30, 0.25])
def test_a_swipe_goes_to_another_app(metres, right):
    s = Scene(metres).go(0.8)
    s.go(0.24, right=right, up=0.04, guessed=True).go(0.05)
    assert s.desktop.keys == SWITCH[:3]                   # the row of apps stays open for a while
    s.go(0.45)
    assert s.desktop.keys == SWITCH[:3]
    s.go(0.6, right=-right).go(1.0)                       # the arm comes back
    assert s.desktop.keys == SWITCH and not s.desktop.did and not s.windows.did


@pytest.mark.parametrize("waits", [0.9, 1.8, 3.2])
@pytest.mark.parametrize("new", [False, True])
def test_the_arm_comes_back_late_and_as_quickly(waits, new):
    """Only once it was seen what the swipe did. By then the tracker may take the hand for
    another one."""
    s = Scene(1.0).go(0.8).go(0.24, right=0.42, guessed=True).go(waits)
    s.id += new
    s.go(0.6).go(0.2, right=-0.40).go(1.0)
    assert s.desktop.keys == SWITCH
    s.go(0.24, right=-0.40).go(1.0)                       # from there on it is meant
    assert s.desktop.keys == 2 * SWITCH


def test_a_swipe_the_other_way():
    """The arm comes back slowly, and rests."""
    s = Scene(1.0).go(0.8)
    for way in (1, -1, 1, -1):
        s.go(0.24, right=0.45 * way).go(0.1).go(0.9, right=-0.38 * way).go(0.7)
    assert s.desktop.keys == 4 * SWITCH


def test_several_go_further_back():
    s = Scene().go(0.8)
    for _ in range(3):
        s.go(0.2, right=-0.28).go(0.1).go(0.3, right=0.28).go(0.1)
    s.go(1.2)
    assert s.desktop.keys == ["apps down"] + ["tab down", "tab up"] * 3 + ["apps up"]


def test_a_swipe_up_shows_all_windows():
    s = Scene().go(0.8, up=-0.1).go(0.3).go(0.22, up=0.30).go(0.3)
    assert s.desktop.keys == ["overview"]
    s.go(0.7, up=-0.28).go(1.0)
    assert len(s.desktop.keys) == 1


def test_a_desktop_that_cannot_show_all_windows():
    s = Scene().go(0.8, up=-0.1)
    s.desktop.overview = lambda: False
    s.go(0.3).go(0.22, up=0.30).go(0.3)
    assert "nothing that shows all windows" in str(s.said[-1]) and isinstance(s.said[-1], Note)


def test_bringing_the_arm_back_is_no_swipe():
    s = Scene().go(0.7).go(0.4, shape=POINT)
    for far, there, back in ((0.20, 0.4, 0.5), (-0.28, 0.45, 0.42), (0.25, 0.35, 0.6), (-0.2, 0.3, 0.3)):
        s.go(there, right=far).go(0.3).go(0.1, shape=PALM).go(back, right=-far).go(0.1)
        s.go(0.4, shape=POINT)
    s.go(0.5, shape=PALM).go(0.35, up=-0.3).go(0.6, up=0.3)
    assert not s.desktop.keys


def test_a_pointing_hand_swipes_nothing():
    s = Scene().go(0.7).go(0.8, shape=POINT).go(0.2, right=-0.35).go(0.5).go(0.2, right=0.35).go(1.0)
    assert not s.desktop.keys


def test_a_hand_that_is_gone_swiped_nothing():
    """The tracker took something behind it for the hand. Nobody ever saw it go there."""
    s = Scene().go(0.8).go(0.2, right=-0.30, guessed=True).go(1.0, hand=False)
    assert not s.control.awake and not s.desktop.keys
    s = Scene().go(0.8).go(0.2, right=-0.30, guessed=True)
    s.at = s.at + (0.30, 0)                               # and there it is, where it always was
    s.go(1.0)
    assert not s.desktop.keys


@pytest.mark.parametrize("looks", [Shape.TWO, POINT, THUMB, PINCH])
def test_a_smeared_hand_can_look_like_anything(looks):
    """Read once as it sets off and once as it arrives, that counted as its shape."""
    s = Scene().go(0.8).go(0.03, right=-0.04, shape=looks)
    s.go(0.13, right=-0.24, guessed=True).go(0.03, right=-0.02).go(0.6, shape=PALM)
    s.go(0.6, right=0.3).go(1.0)
    assert s.desktop.keys == SWITCH and not s.desktop.did and not s.desktop.wheeled


@pytest.mark.parametrize("seconds, counts", [(0.8, True), (0.3, False)])
def test_a_swipe_that_the_tracker_lost(seconds, counts):
    """It stuck to something for a moment, and then found the hand where it had got to. That
    looks slower than it was. An arm that is just brought back can look like that too, but
    then the hand was not open for long."""
    s = Scene().go(0.8).go(0.5, shape=POINT).go(seconds, shape=PALM).go(0.07, up=0.04)
    s.go(0.13, guessed=True)
    s.at = s.at + (0, 0.20)
    s.go(0.5)
    assert bool(s.desktop.keys) == counts


@pytest.mark.parametrize("does", [Shape.TWO, POINT, THUMB, PINCH, Shape.FIST])
@pytest.mark.parametrize("smear", [True, False])
@pytest.mark.parametrize("up", [0.0, 0.30])
def test_an_open_hand_that_does_something_else_quickly(does, smear, up):
    """It was open when it set off, but that was no swipe."""
    s = Scene().go(0.8, up=-up / 2).go(0.04, right=-0.01, shape=does)
    s.go(0.18, right=0.0 if up else -0.30, up=up, guessed=smear).go(0.8)
    assert not s.desktop.keys


def test_a_quick_drag_is_no_swipe():
    s = Scene().go(0.8).go(0.2, shape=PINCH).go(0.2, right=-0.30).go(0.1).go(0.8, shape=PALM)
    assert not s.desktop.keys and [what for what, _ in s.desktop.did] == ["left down", "left up"]


def test_nothing_stays_pressed_when_the_hand_goes():
    s = Scene().go(0.8).go(0.2, right=-0.3).go(0.1)
    s.control.sleep("PALMS is closing")
    assert s.desktop.keys == SWITCH


def test_the_lock_screen_gets_in_between():
    """Windows does not hear that Alt is let go then. So it is told again."""
    desktop = Desktop()
    keys, real = Keys(desktop), desktop.where
    keys.switch(1.0)
    desktop.where = lambda: None
    keys.tick(2.0)
    assert desktop.keys == SWITCH[:3]
    desktop.where = real
    keys.tick(2.1)
    keys.tick(2.2)
    assert desktop.keys == SWITCH


# -- zooming ----------------------------------------------------------------
@pytest.mark.parametrize("metres", [0.6, 1.0, 2.1])
@pytest.mark.parametrize("apart", [0.45, -0.25, 0.02])
@pytest.mark.parametrize("late", [0.0, 0.13, 0.3])
def test_both_hands_zoom(metres, apart, late):
    s = Scene(metres).go(0.9, left=PALM)
    s.go(late, shape=PINCH).go(0.2, left=PINCH)           # not quite at the same time
    there = s.cursor
    s.go(0.8, apart=apart).go(0.2)
    steps = math.log((0.6 + apart) / 0.6) / math.log(1.15)
    assert abs(sum(s.desktop.zoomed) - steps) < 1.1       # only whole ones
    assert all(n * apart > 0 for n in s.desktop.zoomed)   # and never to and fro
    s.go(0.1, left=PALM).go(0.5).go(0.5, shape=PALM)
    assert not s.desktop.did and not s.desktop.wheeled and s.cursor == there


def test_a_hand_that_is_lowered_zooms_nothing():
    s = Scene().go(0.9, left=PALM).go(0.2, shape=PINCH, left=PINCH).go(0.3)
    for _ in range(12):
        s.left_at = s.left_at + (-0.01, -0.05)
        s.picture()
    s.go(0.5)
    assert not s.desktop.zoomed and not s.desktop.did


def test_the_hand_in_charge_may_let_go_first():
    s = Scene().go(0.9, left=PALM).go(0.2, shape=PINCH, left=PINCH).go(0.5, apart=0.2)
    s.go(0.6, shape=POINT).go(0.3, left=PALM)
    assert not s.desktop.did
    s.go(0.13, shape=PINCH).go(0.4, shape=POINT)          # after that it clicks again
    assert [what for what, _ in s.desktop.did] == ["left down", "left up"]


def test_a_drag_is_not_turned_into_a_zoom():
    s = Scene().go(0.9, left=PALM).go(0.3, shape=POINT)
    s.go(0.7, shape=PINCH).go(0.4, right=0.1).go(0.4, left=PINCH).go(0.4, apart=0.2)
    assert not s.desktop.zoomed and [what for what, _ in s.desktop.did] == ["left down"]


# -- a thumbs-up ------------------------------------------------------------
@pytest.mark.parametrize("metres", [0.6, 1.0, 2.1])
@pytest.mark.parametrize("seconds", [0.45, 0.8, 1.8, 2.9])
def test_a_thumb_plays_or_pauses(metres, seconds):
    s = Scene(metres).go(0.8).go(seconds, shape=THUMB)
    assert not s.desktop.keys                             # not before it is clear what it is
    s.go(0.8, shape=PALM)
    assert s.desktop.keys == ["play down", "play up"]
    s.go(0.5, shape=POINT)
    assert len(s.desktop.keys) == 2 and not s.desktop.did


def test_or_the_hand_is_just_lowered_afterwards():
    s = Scene().go(0.8).go(0.6, shape=THUMB).go(0.5, up=-0.65).go(0.6)
    assert not s.control.awake and s.desktop.keys == ["play down", "play up"]


@pytest.mark.parametrize("tilt, what", [(45, "louder"), (-45, "quieter"), (70, "louder")])
def test_leaning_it_over_changes_the_volume(tilt, what):
    s = Scene().go(0.8).go(0.6, shape=THUMB).go(0.2, tilt=tilt).go(1.5)
    steps = len(s.desktop.keys) // 2
    assert set(s.desktop.keys) == {f"{what} down", f"{what} up"}
    assert 8 < steps < 26
    s.go(0.2, tilt=0.0).go(0.6)
    assert len(s.desktop.keys) // 2 <= steps + 2          # it stops when it is upright again
    s.go(0.8, shape=PALM)
    assert "play down" not in s.desktop.keys


def test_further_over_is_quicker():
    def steps(tilt):
        s = Scene().go(0.8).go(0.5, shape=THUMB).go(0.2, tilt=tilt).go(2.0)
        return len(s.desktop.keys) // 2
    assert 3 < steps(38) < 0.6 * steps(60)


@pytest.mark.parametrize("right, what", [(0.24, "next"), (-0.24, "previous")])
def test_flicking_it_aside_changes_the_track(right, what):
    s = Scene().go(0.8).go(0.5, shape=THUMB).go(0.2, right=right, guessed=True).go(0.3)
    s.go(0.3, right=-right).go(0.3).go(0.8, shape=PALM)
    assert s.desktop.keys == [f"{what} down", f"{what} up"]


@pytest.mark.parametrize("tilt, what", [(45, "louder"), (-45, "quieter")])
def test_or_leaning_it_over_at_once(tilt, what):
    """Before it was even certain that this is a thumbs-up."""
    s = Scene().go(0.8).go(0.17, shape=THUMB).go(0.2, tilt=tilt).go(1.0)
    assert set(s.desktop.keys) == {f"{what} down", f"{what} up"}
    many = len(s.desktop.keys)
    s.go(0.2, tilt=0.0).go(0.3, shape=PALM).go(0.5)
    assert len(s.desktop.keys) <= many + 2 and "play down" not in s.desktop.keys


@pytest.mark.parametrize("tilt, what", [(50, "next"), (-50, "previous")])
def test_so_does_a_flick_of_the_wrist(tilt, what):
    s = Scene().go(0.8).go(0.5, shape=THUMB).go(0.13, tilt=tilt).go(0.13, tilt=0).go(0.4)
    s.go(0.8, shape=PALM)
    assert s.desktop.keys == [f"{what} down", f"{what} up"]


@pytest.mark.parametrize("stays", [0.0, 0.1, 0.2])
@pytest.mark.parametrize("tilt, what", [(60, "next"), (-70, "previous")])
def test_a_flick_may_take_its_time(tilt, what, stays):
    """It takes up to 0.75 s until the thumb is back. For the volume it is turned more slowly,
    and stays there."""
    s = Scene().go(0.8).go(0.5, shape=THUMB).go(0.13, tilt=tilt).go(stays).go(0.27, tilt=0)
    s.go(0.6)
    assert s.desktop.keys == [f"{what} down", f"{what} up"]
    s.go(0.13, tilt=tilt).go(1.5)                         # turned as quickly, but it stays
    assert set(s.desktop.keys[2:]) == {("louder" if tilt > 0 else "quieter") + end
                                       for end in (" down", " up")}


def test_a_thumb_that_comes_back_a_little_too_far():
    """After the volume it rests further inwards than before. That is no "quieter" yet."""
    s = Scene().go(0.8).go(0.6, shape=THUMB).go(0.3, tilt=50).go(1.0).go(0.3, tilt=-25).go(1.5)
    assert set(s.desktop.keys) == {"louder down", "louder up"}


@pytest.mark.parametrize("stuck", [0.0, 0.5])
@pytest.mark.parametrize("right", [0.2, -0.2])
def test_a_flick_that_nobody_saw_does_nothing(right, stuck):
    """It got lost as it set off, and is found again further on, open already. That might have
    been the next track or just a hand moved aside, but nobody shows a thumb like that."""
    s = Scene().go(0.8).go(0.4, shape=THUMB)
    if stuck:
        s.go(stuck, guessed=True)
    s.go(0.3, hand=False).go(0.034, right=right, shape=PALM).go(1.0)
    assert s.control.awake and not s.desktop.keys


def test_found_again_where_it_was_it_plays():
    s = Scene().go(0.8).go(0.4, shape=THUMB).go(0.5, guessed=True).go(0.12, hand=False)
    s.go(0.034, right=0.05, shape=PALM).go(1.0)
    assert s.desktop.keys == ["play down", "play up"]


def test_a_resting_hand_with_its_thumb_up_does_nothing():
    s = Scene().go(0.8).go(5.0, shape=THUMB).go(1.0, shape=PALM)
    assert not s.desktop.keys


def test_a_thumb_that_is_folded_in_does_nothing():
    s = Scene().go(0.8).go(0.3, shape=THUMB).go(0.5, shape=Shape.FIST)
    assert s.control.grip.window is not None and not s.desktop.keys
    s.go(1.0, shape=PALM)
    assert not s.desktop.keys and not s.windows.did


def test_but_one_that_was_shown_for_a_while_plays():
    s = Scene().go(0.8).go(0.9, shape=THUMB).go(0.8, shape=Shape.FIST)
    assert s.desktop.keys == ["play down", "play up"] and s.control.grip.window is None


@pytest.mark.parametrize("tilt", [75, -75])
def test_a_thumb_that_lies_on_its_side_does_not_play(tilt):
    """So does that of a fist, or of a hand that points at the camera."""
    s = Scene().go(0.8)
    s.tilt = tilt
    s.go(0.5, shape=THUMB).go(0.8, shape=PALM)
    assert "play down" not in s.desktop.keys


def test_a_hand_that_looks_like_it_only_now_and_then():
    """Fingers that point at the camera flicker between a thumbs-up and other shapes."""
    s = Scene().go(0.8).go(0.2, shape=THUMB)
    for _ in range(8):
        s.go(1 / 30, shape=POINT).go(1 / 30, shape=THUMB)
    s.go(0.6, shape=PALM)
    assert not s.desktop.keys


def test_the_real_mouse_wins_here_too():
    s = Scene().go(0.8).go(0.6, shape=THUMB)
    s.desktop.at = (900, 700)
    s.go(0.1).go(0.5, shape=PALM).go(0.2, right=-0.3).go(0.5)
    assert not s.desktop.keys
