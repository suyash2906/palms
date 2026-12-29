"""Someone takes hold of windows: carries, throws, and pulls at them with both hands."""

import pytest

from palms.grip import Grip
from palms.shapes import Shape
from tests import fake
from tests.test_gestures import Scene
from tests.test_screens import ABOVE, PANEL, TV, place, tv

LAPTOP, TELLY = ABOVE[PANEL].name, ABOVE[TV].name
FIST, PALM, POINT = Shape.FIST, Shape.PALM, Shape.POINT
GONE = Grip.CAUGHT + 0.4                 # seconds until a window that was thrown is closed for sure


def grab(s):
    """Open hand, then a fist: it moves by a centimetre or two."""
    return s.go(0.7, shape=PALM).go(0.1, right=0.01, up=-0.01).go(0.35, shape=FIST)


def throw(s, right=-0.35, up=-0.08, seconds=0.24, guessed=True):
    """The camera sees a smear, and the hand open at the end."""
    s.go(0.2, right=-0.15 * right)
    s.go(seconds, right, up, guessed=guessed)
    return s.go(0.2, shape=PALM)


@pytest.mark.parametrize("metres", [0.6, 1.0, 2.1])
@pytest.mark.parametrize("right, up", [(-0.35, -0.08), (0.30, 0.02), (-0.25, -0.18), (-0.30, 0.15)])
def test_a_throw_closes_the_window(metres, right, up):
    s = grab(Scene(metres))
    assert s.control.grip.window.title == "Notes" and not s.windows.did
    throw(s, right, up)
    assert s.control.grip.window is None
    s.go(Grip.CAUGHT - 0.3)
    assert not s.windows.did                              # there is time to catch it
    s.go(0.6)
    assert s.windows.did == [("closed", "Notes")]
    assert not s.desktop.did and not s.desktop.keys


def test_it_can_be_caught(metres=1.5):
    s = throw(grab(Scene(metres)))
    s.go(0.25).go(0.6, shape=FIST)
    assert s.control.grip.window.title == "Notes"
    s.go(2.0)
    s.go(1.5, shape=PALM)
    assert not s.windows.did
    throw(grab(s)).go(Grip.CAUGHT - 0.18).go(0.25, shape=FIST).go(1.0)       # just in time
    assert not s.windows.did


@pytest.mark.parametrize("metres", [0.6, 1.0, 2.1])
def test_it_closes_when_the_hand_comes_back(metres):
    """There the hand closes, to rest or to take the next window. That must not pass for a catch,
    or the window would stay open."""
    s = throw(grab(Scene(metres)))
    s.windows.on[LAPTOP] = "Mail"                         # the one below it
    s.go(0.35, right=0.30, up=0.07).go(0.25)
    assert s.windows.did == [("closed", "Notes")]
    s.go(0.5, shape=FIST)
    assert s.control.grip.window.title == "Mail"
    s.go(1.0, shape=PALM)
    assert s.windows.did == [("closed", "Notes")] and s.said[-1] == "Put Mail down again."


def test_until_then_it_can_be_caught():
    s = throw(grab(Scene(1.0)))                           # at once, though it is coming back
    s.go(0.25, right=0.25, shape=FIST).go(1.0)
    assert s.control.grip.window.title == "Notes"
    s.go(1.0, shape=PALM)
    throw(grab(s)).go(1.1, right=0.07).go(0.4, shape=FIST).go(1.0)       # or it stays out there
    assert s.control.grip.window.title == "Notes" and not s.windows.did


def test_a_fist_that_is_being_made_is_waited_for():
    """It takes a moment until it is certain. The app asks in between whether it is time."""
    s = throw(grab(Scene()))
    while s.t < s.control.grip._thrown.until - 0.01:
        s.picture()
    for _ in range(12):
        s.go(1 / 30, shape=FIST).control.check(s.t + 0.03)
    assert not s.windows.did and s.control.grip.window.title == "Notes"


def test_the_hand_may_drop_after_a_throw():
    s = throw(grab(Scene()))
    s.go(0.35, up=-0.6).go(1.5, hand=False)
    assert not s.control.awake
    for i in range(10):
        s.control.check(s.t + i / 10)
    assert s.windows.did == [("closed", "Notes")]


@pytest.mark.parametrize("unread", [0.2, 0.5, 0.8])
def test_a_throw_that_shows_only_afterwards(unread):
    """The hand is a smear all the way, and read again only a while after it has stopped. So
    nobody knows when it opened: as in most throws of real people."""
    s = grab(Scene())
    s.go(0.25, right=0.45, up=0.10, guessed=True).go(unread, guessed=True).go(0.3, shape=PALM)
    assert s.control.grip.window is None
    s.go(GONE)
    assert s.windows.did == [("closed", "Notes")]


@pytest.mark.parametrize("screen", [PANEL, TV])
@pytest.mark.parametrize("right, up", [(0.13, 0.0), (-0.12, 0.02), (0.10, 0.08), (-0.14, -0.02)])
def test_a_flick_will_do_if_the_hand_opens_on_its_way(right, up, screen):
    """From nearby people throw less far."""
    for how in (dict(seconds=0.2, opens=0.6), dict(seconds=0.1, guessed=True)):   # or it is a smear
        s = grab(Scene(1.0).go(0.6, look=screen)).go(0.5)
        s.go(right=right, up=up, **how).go(GONE, shape=PALM)
        assert s.windows.did == [("closed", "Notes" if screen == PANEL else "Film")]


@pytest.mark.parametrize("right, up", [(0.13, 0.0), (-0.12, 0.02), (0.10, 0.08), (-0.14, -0.02)])
def test_but_not_if_it_opens_at_rest(right, up):
    s = grab(Scene(1.0))
    s.go(0.5).go(0.1, shape=PALM).go(0.2, right, up).go(GONE)         # and then goes on
    s = grab(s)
    s.go(0.2, right, up).go(0.2).go(GONE, shape=PALM)                 # or it went before
    s = grab(s)
    s.go(0.7, 2 * right, 2 * up, opens=0.5).go(GONE)                  # or slowly
    assert not s.windows.did and s.said.count("Put Notes down again.") == 3


def test_up_and_away_from_the_tv():
    """Above the laptop screen there is the TV, but above the TV there is nothing."""
    s = grab(Scene().go(0.6, look=TV))
    throw(s, 0.18, 0.26).go(GONE)
    assert s.windows.did == [("closed", "Film")]


@pytest.mark.parametrize("opens", [0.2, 0.5, 0.8])
def test_a_tired_hand_that_opens_on_its_way_down(opens):
    s = grab(Scene().go(0.6, look=TV))
    s.go(0.5, right=0.05, up=-0.55, opens=opens).go(1.0)
    assert not s.control.awake and not s.windows.did and "Let go of Film." in s.said


def test_but_nothing_that_was_put_down_gently():
    s = grab(Scene())                                     # carried aside quickly, then it rests
    s.go(0.25, right=0.45, guessed=True).go(0.5).go(0.3, shape=PALM).go(GONE)
    assert not s.windows.did
    s = grab(Scene())                                     # or it went aside slowly, and unread
    s.go(0.8, right=0.40, guessed=True).go(0.3, shape=PALM).go(GONE)
    assert not s.windows.did


@pytest.mark.parametrize("right, thrown", [(0.30, True), (-0.35, False)])
def test_a_throw_out_of_the_picture(right, thrown):
    """At the edge it did fly out. Anywhere else nobody knows what became of the hand: maybe
    something passed in front of it, or the light went out."""
    s = grab(Scene(0.7))
    s.go(0.2, right=-0.05).go(0.17, right=right, guessed=True).go(1.0, hand=False)
    assert not s.control.awake
    s.control.check(s.t + GONE)
    assert s.windows.did == ([("closed", "Notes")] if thrown else [])


@pytest.mark.parametrize("right, up, seconds", [
    (0.0, 0.0, 0.2), (0.12, 0.03, 0.4), (-0.20, 0.0, 0.5), (0.06, -0.05, 0.3), (-0.12, 0.0, 0.2)])
def test_opening_the_hand_gently_changes_nothing(right, up, seconds):
    s = grab(Scene())
    s.go(seconds, right, up).go(0.1).go(1.5, shape=PALM)
    assert not s.windows.did and "Put Notes down again." in s.said


def test_moving_on_right_after_letting_go_is_no_throw():
    s = grab(Scene())
    s.go(0.07, shape=PALM).go(0.3, right=-0.35).go(GONE)
    assert not s.windows.did


@pytest.mark.parametrize("how", ["lowered", "gone", "slowly gone"])
def test_a_hand_that_goes_away_closes_nothing(how):
    s = grab(Scene())
    if how == "lowered":
        s.go(0.35, right=0.05, up=-0.70).go(0.6, shape=PALM)
    elif how == "slowly gone":
        s.go(0.6, right=-0.25)
    s.go(1.0, hand=False)
    s.control.check(s.t + 2)
    assert not s.control.awake and not s.windows.did


def test_only_an_open_hand_takes_hold():
    s = Scene().go(0.7).go(0.8, shape=POINT).go(0.5, shape=FIST)
    assert s.control.grip.window is None
    throw(s).go(GONE)
    assert not s.windows.did
    s.go(0.5, shape=POINT).go(0.4, shape=Shape.PINCH).go(0.5, shape=FIST)
    assert s.control.grip.window is None


def test_look_at_the_tv_to_put_it_there():
    s = grab(Scene())
    s.go(1.0, look=TV)
    assert f"Notes goes to {TELLY}." in s.said and not s.windows.did
    s.go(0.5, shape=PALM)
    assert s.windows.did == [("carried", "Notes", TELLY)]
    assert ABOVE[TV].contains(*s.cursor)
    s.go(1.0)
    grab(s).go(1.0, look=PANEL).go(0.4, shape=PALM)       # what is on top there goes to the laptop
    assert s.windows.did[1:] == [("carried", "Film", LAPTOP)]


@pytest.mark.parametrize("held, before, goes", [(0.8, 0.13, True), (0.0, 0.13, False),
                                               (0.8, -0.4, False)])
def test_a_look_that_comes_with_the_hand_or_a_moment_later(held, before, goes):
    """The head turns ``before`` the hand opens, but it takes a while to get there."""
    s = grab(Scene())
    s.go(held) if held else None
    if before > 0:
        s.go(before, look=TV).go(1.5, look=TV, shape=PALM)
    else:
        s.go(-before, shape=PALM).go(1.5, look=TV)
    assert "Put Notes down again." in s.said and s.look.current == TV
    assert s.windows.did == ([("carried", "Notes", TELLY)] if goes else [])


@pytest.mark.parametrize("seconds, toss", [(0.6, False), (0.25, True)])
def test_or_move_the_hand_there(seconds, toss):
    """Upwards is no throw here: that is where the TV is."""
    s = grab(Scene())
    s.go(seconds, right=0.03, up=0.30, guessed=toss)
    s.go(0.0 if toss else 0.2).go(0.4, shape=PALM)
    assert s.windows.did == [("carried", "Notes", TELLY)]
    s.go(2.0)
    assert len(s.windows.did) == 1


def test_a_window_on_its_way_to_the_other_screen_is_never_thrown():
    s = grab(Scene()).go(1.0, look=TV)
    assert f"Notes goes to {TELLY}." in s.said
    throw(s).go(GONE)
    assert s.windows.did == [("carried", "Notes", TELLY)]


def test_a_glance_that_follows_a_throw_changes_nothing():
    s = grab(Scene())
    s.go(0.25, right=0.45, guessed=True).go(0.7, look=TV, guessed=True).go(0.3, shape=PALM)
    s.go(GONE)
    assert s.windows.did == [("closed", "Notes")]


def test_there_and_back_again():
    s = grab(Scene())
    s.go(0.5, up=0.28).go(0.5, up=-0.28).go(0.4, shape=PALM)
    assert not s.windows.did
    grab(s).go(0.9, look=TV).go(0.9, look=PANEL).go(0.4, shape=PALM)
    assert not s.windows.did


def test_towards_a_screen_beside_it_is_no_throw():
    for way, right in ((1, 1920), (-1, -1920)):
        s = Scene()
        s.control.set_screens(place([tv((right, 0, right + 1920, 1080)), ABOVE[PANEL]]))
        throw(grab(s), right=0.35 * way).go(GONE)          # there it is a way to bring it over
        assert s.windows.did == [("carried", "Notes", TELLY)]
        s.go(0.8, look=PANEL)
        throw(grab(s), right=-0.35 * way).go(GONE)         # and to the other side it is one
        assert s.windows.did[1:] == [("closed", "Notes")]


@pytest.mark.parametrize("seconds, right, up", [(0.25, 0.35, 0.05), (0.3, 0.05, 0.35), (0.2, -0.2, 0)])
def test_a_sweeping_hand_that_looks_like_a_fist_holds_nothing(seconds, right, up):
    """Otherwise a swipe could throw a window away."""
    s = Scene().go(0.8).go(0.1, right / 5, up / 5)
    s.go(seconds, right, up, shape=FIST).go(0.3, shape=PALM).go(GONE)
    assert not s.windows.did and not any("Holding" in line for line in s.said)


def test_a_hand_that_is_lowered_holds_nothing():
    s = Scene().go(0.8).go(0.15, up=-0.15).go(0.3, up=-0.25, shape=FIST).go(0.2)
    assert s.control.grip.window is None
    s = Scene().go(0.8).go(0.6, up=-0.38).go(0.25, shape=FIST)     # it lies on the lap
    assert s.control.grip.window is None and not any("Holding" in line for line in s.said)


def test_an_empty_screen():
    s = Scene()
    s.windows.on = {}
    grab(s)
    assert s.control.grip.window is None and f"There is no window on {LAPTOP}." in s.said
    throw(s).go(GONE)
    assert not s.windows.did


def both(s, shape=FIST, late=0.1):
    """Two open hands, that close one after the other."""
    s.go(0.9, shape=PALM, left=PALM).go(late, shape=shape)
    return s.go(0.4, left=shape)


@pytest.mark.parametrize("metres", [0.6, 2.1])
@pytest.mark.parametrize("apart, what", [(0.25, "maximised"), (-0.20, "minimised"),
                                         (0.08, None), (-0.06, None)])
def test_two_fists(metres, apart, what):
    s = both(Scene(metres))
    s.go(0.5, apart=apart)
    assert s.windows.did == ([(what, "Notes")] if what else [])
    s.go(0.3, apart=-apart).go(0.2)                       # once is enough
    s.go(0.6, shape=PALM, left=PALM).go(GONE)
    assert len(s.windows.did) == bool(what) and not s.desktop.did


def test_two_hands_that_fly_apart_are_no_throw():
    s = both(Scene())
    s.go(0.25, apart=0.7).go(1.2, shape=PALM, left=PALM)
    assert s.windows.did == [("maximised", "Notes")]
    s = Scene().go(0.9, left=PALM).go(0.4, shape=FIST)    # the other one was not seen to close
    s.go(0.22, apart=0.7, guessed=True).go(1.2, shape=PALM)
    assert not s.windows.did


@pytest.mark.parametrize("which", ["left", "right", "both"])
@pytest.mark.parametrize("smear", [True, False])
@pytest.mark.parametrize("aside, down", [(0.12, 0.60), (-0.16, 0.40), (0.20, 0.40)])
def test_two_fists_and_one_is_lowered(which, smear, aside, down):
    """Then they are further apart as well, or nearer."""
    s = both(Scene())
    right, left = s.at.copy(), s.left_at.copy()
    for i in range(1, 13):
        k = (i / 12) ** 3 * (10 - 15 * i / 12 + 6 * (i / 12) ** 2)       # it slows down again
        if which != "left":
            s.at = right + (aside * k, -down * k)
        if which != "right":
            s.left_at = left + (-aside * k, -down * k)
        s.picture(guessed=smear)
    s.go(0.6)
    assert not s.windows.did


def test_a_fist_of_the_other_hand_alone_does_nothing():
    s = Scene().go(0.9, left=PALM).go(0.5, left=FIST).go(0.4, apart=0.3)
    assert not s.windows.did


def test_the_second_hand_can_come_as_a_fist():
    s = grab(Scene())
    s.left_at = s.left_at - (0.0, 0.45)                   # up from below
    s.left = FIST
    for _ in range(12):
        s.left_at = s.left_at + (0.02, 0.45 / 12)
        s.picture()
    s.go(0.4)
    assert not s.windows.did                              # that is no push
    s.go(0.4, apart=0.3)
    assert s.windows.did == [("maximised", "Notes")]


@pytest.mark.parametrize("apart, what", [(0.30, "maximised"), (-0.30, "minimised")])
def test_the_second_fist_is_recognised_late(apart, what):
    """They pull or push at once, and it takes a moment until that hand is a fist for certain."""
    s = Scene().go(0.9, left=PALM).go(0.35, shape=FIST)
    s.go(0.25, apart=apart).go(0.3, left=FIST).go(0.3, left=PALM, shape=PALM).go(GONE)
    assert s.windows.did == [(what, "Notes")]


@pytest.mark.parametrize("apart, what", [(0.34, "maximised"), (-0.30, "minimised"), (0.12, None),
                                         (-0.14, None)])
def test_the_second_hand_is_read_only_when_all_is_over(apart, what):
    """Until then nobody could say that it was a hand at all. What it did before counts half."""
    s = grab(Scene())
    s.left = POINT
    s.go(0.3).go(0.3, apart=apart).go(0.4, left=FIST)
    assert s.windows.did == ([(what, "Notes")] if what else [])


def test_the_second_hand_comes_from_the_side():
    """Raised on the way, it has not pushed anything."""
    s = grab(Scene())
    s.left_at, s.left = s.left_at - (0.25, 0.50), POINT
    for i in range(12):
        s.left_at = s.left_at + (0.25 / 12, 0.50 / 12)
        s.picture()
    s.go(0.5, left=FIST)
    assert not s.windows.did


def test_a_fist_that_looks_open_as_they_set_off():
    s = both(Scene())
    s.go(0.10, apart=0.04).go(0.14, apart=0.10, shape=POINT).go(0.15, apart=0.06, shape=FIST)
    assert s.windows.did == [("maximised", "Notes")]
    s = both(Scene())                                     # open for longer, it has let go
    s.go(0.6, shape=POINT).go(0.4, apart=0.3)
    assert not s.windows.did and "Let go of Notes." in s.said


@pytest.mark.parametrize("apart, what", [(0.70, "maximised"), (0.20, None)])
def test_two_fists_that_fly_apart_unseen(apart, what):
    """Their outlines go apart. To be sure they have to go further than what was read."""
    s = both(Scene())
    for i in range(1, 9):
        s.t += 1 / 30
        right, left = s.at + (apart * i / 16, 0), s.left_at - (apart * i / 16, 0)
        hands = [fake.hand(FIST, tuple(right), s.metres, id=1),
                 fake.hand(FIST, tuple(left), s.metres, id=9, right=False)]
        for hand in hands:
            hand.guessed = True
        s.see(*hands)
    assert s.windows.did == ([(what, "Notes")] if what else [])


def test_the_real_mouse_takes_it_out_of_the_hand():
    s = grab(Scene())
    s.desktop.at = (900, 700)                             # somebody moved it
    s.go(0.2)
    assert s.control.grip.window is None
    throw(s).go(GONE)
    assert not s.windows.did
    s.go(2.0, shape=PALM)
    throw(grab(s)).go(0.2)
    s.desktop.at = (300, 200)
    s.go(1.5)
    assert not s.windows.did                              # nor is it closed then


def test_a_thumb_on_its_way_up_holds_nothing():
    s = grab(Scene()).go(0.6, shape=Shape.THUMB)
    assert s.control.grip.window is None
    s = grab(Scene()).go(0.9).go(0.6, shape=Shape.THUMB)  # but one that slips out of a fist does
    assert s.control.grip.window.title == "Notes"
    s.go(1.0, shape=PALM)
    assert not s.windows.did and not s.desktop.keys


def test_nothing_happens_when_palms_ends():
    s = grab(Scene())
    s.control.sleep("PALMS is closing")
    assert not s.windows.did and "Let go of Notes." in s.said
