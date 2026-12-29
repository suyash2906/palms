"""Someone in front of the screens uses PALMS: waking, pointing, looking, stopping."""

import numpy as np
import pytest

from palms import system
from palms.gestures import Control
from palms.mouse import Mouse
from palms.pointer import Pointer
from palms.screens import Look
from palms.shapes import Shape, upward
from palms.system.kinds import Window
from palms.view import Note
from tests import fake
from tests.shelf import Shelf
from tests.test_mouse import Desktop
from tests.test_screens import ABOVE, PANEL, TV


class Scene:
    """A person whose hand and head do what a test says, 30 pictures a second."""

    def __init__(self, metres=2.0, seed=0):
        self.desktop, self.said = Desktop(), []
        self.pointer, self.look = Pointer(ABOVE), Look(ABOVE)
        self.mouse = Mouse(self.pointer, self.desktop, clock=lambda: self.t + 0.02)
        self.windows = Shelf({ABOVE[PANEL].name: "Notes", ABOVE[TV].name: "Film"})
        self.control = Control(self.look, self.pointer, self.mouse, self.windows, self.said.append)
        self.rng, self.metres, self.t = np.random.default_rng(seed), metres, 0.0
        self.at = np.array([0.30, -0.15])                 # metres from the head: right, up
        self.eyes = np.array(ABOVE[PANEL].centre_mm)      # what the head is turned to, mm
        self.shape, self.id, self.others, self.tilt = Shape.PALM, 1, [], 0.0
        self.left_at, self.left = np.array([-0.30, -0.15]), None         # the other hand's shape
        self.light = 110.0                                # in the room
        self.hanging = 0.0                                # degrees by which the hand is turned down

    def fake_hand(self, guessed=False):
        noise = 0.6 / self.metres * fake.FOCAL / 1000     # 0.6 mm, in pixels
        hand = fake.hand(self.shape, tuple(self.at), self.metres, noise, id=self.id, rng=self.rng,
                         tilt=self.tilt)
        hand.guessed = guessed
        return fake.turned(hand, self.hanging)

    def picture(self, hand=True, guessed=False):
        self.t += 1 / 30
        seen = [self.fake_hand(guessed)] if hand else []
        if self.left:
            noise = 0.6 / self.metres * fake.FOCAL / 1000
            seen.append(fake.hand(self.left, tuple(self.left_at), self.metres, noise, id=9,
                                  right=False, rng=self.rng))
        self.see(*seen)

    def see(self, *hands):
        face = fake.face(self.metres, tuple(self.eyes), t=self.t, noise=0.5, rng=self.rng)
        self.control.see(fake.see(self.t, *hands, *self.others, face=face, light=self.light))
        for k in range(4):
            if self.control.awake:
                self.mouse.tick(self.t + 0.02 + k / 120)

    def go(self, seconds, right=0.0, up=0.0, shape=None, look=None, hand=True, left=None,
           apart=0.0, tilt=None, guessed=False, opens=None):
        """Move the hand by that much meanwhile. ``look``: a screen, or millimetres.
        ``left``: the shape of the other hand. Both together move ``apart`` by that much.
        ``opens``: after this share of the time the hand is open."""
        self.shape, self.left = shape or self.shape, left or self.left
        start, eyes = self.at.copy(), self.eyes.copy()
        other, lean = self.left_at.copy(), self.tilt
        right = right + apart / 2
        aim = eyes if look is None else np.array(
            ABOVE[look].centre_mm if isinstance(look, int) else look, float)
        n = max(int(round(seconds * 30)), 1)
        for i in range(1, n + 1):
            s = i / n
            s = s ** 3 * (10 - 15 * s + 6 * s * s)
            self.at = start + np.array([right, up]) * s
            self.left_at = other + np.array([-apart / 2, 0]) * s
            self.tilt = lean if tilt is None else lean + (tilt - lean) * s
            if opens is not None and i / n >= opens:
                self.shape = Shape.PALM
            h = min(i / 12, 1.0)                          # a head takes 0.4 s to turn
            self.eyes = eyes + (aim - eyes) * h * h * (3 - 2 * h)
            self.picture(hand, guessed)
        return self

    @property
    def cursor(self):
        return self.desktop.at

    @property
    def view(self):
        return self.control.view()


@pytest.mark.parametrize("metres", [0.6, 1.0, 2.1])
def test_wake_point_and_stop(metres):
    s = Scene(metres)
    s.go(0.2)
    assert not s.control.awake                            # not at the first glimpse
    s.go(0.4)
    assert s.control.awake and s.cursor == (400, 300)     # it starts where the cursor is
    s.go(0.3, shape=Shape.POINT).go(0.5, right=0.10)
    assert 400 + 400 < s.cursor[0] < 400 + 900 and abs(s.cursor[1] - 300) < 30
    there = s.cursor
    s.go(0.5, up=-0.65)                                   # lowers the hand
    s.go(0.6)
    assert not s.control.awake
    assert np.abs(np.subtract(s.cursor, there)).max() < 60        # the cursor stayed up there
    count = len(s.desktop.moves)
    s.go(1.0, right=0.2, shape=Shape.POINT)
    assert len(s.desktop.moves) == count                  # and is left alone
    assert s.said[0].startswith("Awake") and s.said[-1].startswith("Asleep")


def test_what_does_not_wake_it():
    s = Scene()
    s.go(2.0, shape=Shape.POINT).go(2.0, shape=Shape.FIST)        # not an open hand
    assert not s.control.awake
    s.go(0.3, shape=Shape.PALM, up=-0.6)
    s.go(2.0)                                             # an open hand hanging down
    assert not s.control.awake
    s = Scene()
    s.eyes = np.array([2500.0, 0.0])                      # talking to somebody else
    s.go(2.0)
    assert not s.control.awake
    s = Scene()
    for _ in range(6):                                    # waving
        s.go(0.35, right=0.3).go(0.35, right=-0.3)
    assert not s.control.awake


def test_an_open_hand_leaves_the_cursor_and_can_go_back():
    """Like lifting a mouse."""
    s = Scene().go(0.6).go(0.3, shape=Shape.POINT).go(0.5, right=0.1)
    there = s.cursor
    s.go(0.3, shape=Shape.PALM).go(0.5, right=-0.25)
    assert np.abs(np.subtract(s.cursor, there)).max() <= 6
    s.go(0.3, shape=Shape.POINT).go(0.5, right=0.05)
    assert s.cursor[0] > there[0] + 150


def test_changing_shape_does_not_move_the_cursor():
    """The knuckles move by 2 to 6 cm whenever the fingers change."""
    s = Scene().go(0.6).go(0.3, shape=Shape.POINT).go(0.4, right=0.05)
    there = s.cursor
    for shape in (Shape.PALM, Shape.POINT, Shape.FIST, Shape.POINT, Shape.TWO):
        s.go(0.35, shape=shape, right=0.0 if shape is Shape.POINT else 0.03)
    assert np.abs(np.subtract(s.cursor, there)).max() < 45


def test_the_cursor_goes_where_the_user_looks():
    s = Scene().go(1.0).go(0.3, shape=Shape.POINT).go(0.4, right=0.05)
    there = s.cursor
    assert there[1] >= 0
    s.go(1.0, look=TV)
    assert s.pointer.screen == TV and s.cursor[1] < 0     # above the laptop: negative
    s.go(0.5, right=0.05)
    on_tv = s.cursor
    s.go(1.0, look=PANEL)
    assert np.abs(np.subtract(s.cursor, there)).max() < 12        # back where it was
    s.go(1.0, look=TV)
    assert np.abs(np.subtract(s.cursor, on_tv)).max() < 12


def test_a_drag_is_not_taken_along_by_a_glance():
    s = Scene().go(1.0).go(0.3, shape=Shape.POINT).go(0.3, shape=Shape.PINCH)
    s.go(1.0, look=TV)
    assert s.pointer.screen == PANEL
    s.go(0.3, shape=Shape.POINT)                          # let go: now it follows
    assert s.pointer.screen == TV


@pytest.mark.parametrize("shape, turn", [(Shape.THUMB, -25), (Shape.POINT, 95), (Shape.PALM, 95)])
def test_a_hand_that_leaves_at_the_lower_edge_does_nothing(shape, turn):
    """On its way down, half of a hand is still in the picture. It is taken for twice as large, so
    for not that far down, and for a thumbs-up, say: that would turn the volume."""
    s = Scene(1.1).go(0.8, shape=Shape.PALM)
    assert s.control.awake
    there = s.cursor
    for i in range(45):
        s.t += 1 / 30
        hand = fake.turned(fake.hand(shape, (0.05, -0.40), 1.1, 0.4, rng=s.rng), turn)
        middle = hand.px.mean(0)
        hand.px = (hand.px - middle) * 2.4 + (middle[0], fake.SIZE[1])
        hand.px_per_m *= 2.4
        assert -0.4 < upward(hand) < 0.1
        s.see(hand)
    assert not s.control.awake and not s.desktop.keys and s.cursor == there
    assert s.said[-1] == "Asleep: the hand was lowered."


def test_but_one_that_points_up_there_goes_on():
    """Near the camera, with the wrist below the picture."""
    s = Scene(0.6)
    s.at = np.array([0.20, -0.33])
    s.go(0.8).go(0.3, shape=Shape.POINT)
    assert (s.fake_hand().px[:, 1] > fake.SIZE[1]).mean() > s.control.CUT
    there = s.cursor
    s.go(0.5, right=0.10).go(1.0)
    assert s.control.awake and s.cursor[0] > there[0] + 300


def test_pushing_over_the_edge_when_the_look_is_misread():
    """The fallback: it must work, and must not jump straight back."""
    s = Scene().go(1.0).go(0.3, shape=Shape.POINT)
    s.go(0.6, up=0.2).go(0.6, up=0.2)
    assert s.pointer.screen == TV and s.look.current == TV
    s.go(2.0, right=-0.05)
    assert s.pointer.screen == TV
    assert any("Pushed" in text for text in s.said)


def test_stopping_by_itself():
    for how in ("lost", "away", "silent"):
        s = Scene().go(0.6).go(0.5, shape=Shape.POINT)
        assert s.control.awake
        if how == "lost":
            s.go(0.4, hand=False)
            assert s.control.awake                        # a short gap is nothing
            s.go(0.1)
            s.go(0.7, hand=False)
        elif how == "away":
            s.go(1.0, look=(2500.0, 0.0))
            assert s.control.awake
            s.go(1.0)
        else:
            s.control.check(s.t + 0.4)
            assert s.control.awake
            s.control.check(s.t + 0.6)
        assert not s.control.awake, how


def test_the_second_hand_changes_nothing():
    s = Scene().go(0.6).go(0.3, shape=Shape.POINT)
    before = s.cursor
    for i in range(30):
        s.others = [fake.hand(Shape.PALM, (-0.3 - i / 100, -0.1), s.metres, id=2, right=False)]
        s.picture()
    assert np.abs(np.subtract(s.cursor, before)).max() <= 6
    s.others = []
    s.id, s.at = 3, s.at + (-0.7, 0.0)                    # and a hand that is new must ask again
    s.go(1.0, right=0.1)
    assert not s.control.awake


def test_a_hand_that_got_lost_goes_on_where_it_is_found():
    """The tracker lost it for a moment, and may think that it is another one now."""
    s = Scene().go(0.6).go(0.3, shape=Shape.POINT).go(0.7, hand=False)
    assert not s.control.awake
    s.id, s.at = 3, s.at + (0.3, 0.1)
    s.go(0.2)
    assert s.control.awake and s.control.hand == 3
    s.go(1.8, hand=False).go(0.5)                         # much later it has to be shown open
    assert not s.control.awake
    s.go(0.6, shape=Shape.PALM).go(0.3, shape=Shape.POINT).go(0.5, up=-0.65).go(0.4)
    s.id, s.at = 4, s.at + (0.0, 0.5)                     # and so it has to after it was lowered
    assert not s.go(0.4).control.awake


def test_a_hand_at_rest_is_not_in_charge_for_long():
    """On a lap, or on a table: it points down there, or hangs."""
    s = Scene().go(0.8).go(0.3, shape=Shape.POINT).go(0.4, up=-0.15)
    s.hanging = 200.0
    assert not s.go(0.9).control.awake
    s = Scene().go(0.8).go(0.3, shape=Shape.POINT).go(0.4, up=-0.15)
    s.hanging = 60.0                                      # but pointing at a laptop is no rest
    assert s.go(1.5).control.awake


def test_it_says_what_it_waits_for():
    def told(s):
        return [line for line in s.said if "Open your hand" in line]
    s = Scene().go(0.8).go(0.4, up=-0.65).go(0.6)
    s.at = s.at + (0.0, 0.65)
    s.go(0.8, shape=Shape.THUMB)
    assert not told(s)                                    # not at once,
    s.go(0.6)
    assert len(told(s)) == 1 and isinstance(told(s)[0], Note) and not s.control.awake
    s.go(5.0)
    assert len(told(s)) == 1                              # nor again and again,
    s.go(40.0)
    assert len(told(s)) == 2                              # but once more: then it was not meant,
    s.go(0.5, shape=Shape.PALM).go(0.4, up=-0.65).go(0.6)
    s.at = s.at + (0.0, 0.65)
    assert len(told(s.go(1.5, shape=Shape.THUMB))) == 3   # until PALMS was in use again,
    s = Scene().go(0.8).go(0.4, up=-0.65).go(0.6)
    s.t += 100
    s.at = s.at + (0.0, 0.65)
    assert not told(s.go(3.0, shape=Shape.POINT))         # nor if nobody used it for a while


@pytest.mark.parametrize("shape", [Shape.PALM, Shape.THUMB])
@pytest.mark.parametrize("right, up, near", [(0.05, 0.10, True), (-0.05, -0.14, True),
                                             (0.12, 0.03, True), (0.11, -0.16, False),
                                             (0.20, 0.05, False)])
def test_a_hand_at_the_head_wants_nothing(shape, right, up, near):
    """It scratches, or holds the chin: real places, of hands that woke PALMS by chance, and
    of the two nearest that meant it."""
    s = Scene().go(0.8).go(0.4, up=-0.65).go(0.6)
    s.at = np.array([right, up])
    s.said.clear()
    s.go(1.6, shape=shape)
    assert s.control.awake == (shape is Shape.PALM and not near)
    assert bool(s.said) == (not near)


@pytest.mark.parametrize("seconds, across", [(0.9, True), (0.12, False)])
def test_only_a_push_takes_the_cursor_to_the_other_screen(seconds, across):
    """A hand that is flung somewhere, or lowered quickly, pushes nothing."""
    s = Scene().go(0.8).go(0.4, shape=Shape.POINT).go(0.5, up=0.10).go(0.3)
    s.go(0.4, up=0.03).go(0.2)
    assert s.cursor[1] < 3 and s.pointer.screen == PANEL
    s.go(seconds, up=0.25)
    assert (s.pointer.screen == TV) == across


def test_the_other_hand_can_take_over():
    s = Scene().go(0.6).go(0.3, shape=Shape.POINT)
    s.others = [fake.hand(Shape.PALM, (-0.3, -0.1), s.metres, id=2, right=False)]
    s.go(0.5, up=-0.65).go(0.6)
    assert s.control.hand == 2


def test_screens_can_change_while_it_runs():
    s = Scene().go(1.0, look=TV).go(0.5, shape=Shape.POINT)
    assert s.control.awake and s.pointer.screen == TV
    s.control.set_screens([ABOVE[PANEL]])                 # the TV is switched off
    assert not s.control.awake
    s.desktop.at = (100, 100)
    s.go(0.3, shape=Shape.PALM).go(0.6).go(0.5, shape=Shape.POINT).go(0.5, up=0.3)
    assert s.control.awake and s.cursor[1] == 0


def test_a_closed_shutter_is_reported_once():
    s = Scene()
    for i in range(5):
        o = fake.see(i / 30)
        o.blocked = i > 1
        s.control.see(o)
    assert [t for t in s.said if "shutter" in t] == ["The camera's shutter is closed."]


# -- what there is to see of it ----------------------------------------------
@pytest.mark.parametrize("shape, ring, button", [
    (Shape.POINT, "point", ""), (Shape.PALM, "rest", ""), (Shape.TWO, "scroll", ""),
    (Shape.PINCH, "pinch", "left"), (Shape.PINCH_MIDDLE, "pinch", "right"),
    (Shape.PINCH_RING, "pinch", "middle")])
def test_the_display_shows_what_the_fingers_do(shape, ring, button):
    s = Scene(1.6)
    assert not s.view.awake and not s.view.ring
    s.go(0.8, look=PANEL).go(0.4, shape=Shape.POINT).go(0.25, shape=shape)
    assert s.view.awake and (s.view.ring, s.view.button) == (ring, button)
    assert s.view.screen == PANEL and s.view.metres == pytest.approx(1.6, abs=0.1)
    assert not s.view.clicked and not s.view.held and not s.view.thumb


def test_and_when_it_clicks_or_holds():
    s = Scene().go(0.8).go(0.5, shape=Shape.POINT).go(0.2, shape=Shape.PINCH)
    s.go(0.3, shape=Shape.POINT)
    assert s.view.clicked == pytest.approx(s.t, abs=0.3) and s.view.ring == "point"
    s.go(0.8, shape=Shape.POINT).go(0.8, shape=Shape.PINCH)
    assert (s.view.ring, s.view.button) == ("hold", "left")


def test_it_shows_nothing_at_the_cursor_while_the_real_mouse_is_used():
    s = Scene().go(0.8).go(0.5, shape=Shape.POINT)
    s.desktop.at = 900, 700
    s.go(0.3)
    assert s.view.awake and not s.view.ring
    assert s.go(2.0).view.ring == "point"


def test_it_shows_which_window_is_in_the_hand():
    s = Scene().go(0.8, look=PANEL).go(0.5, shape=Shape.FIST)
    held = s.view.held
    assert held.name == "Notes" and held.screen == PANEL and not held.thrown and not s.view.ring
    assert held.way == pytest.approx((0, 0), abs=0.02)
    s.go(0.5, right=0.12)
    assert s.view.held.way[0] == pytest.approx(0.12, abs=0.03)
    s.go(1.0, look=TV)
    assert s.view.held.screen == s.view.screen == TV
    assert s.go(0.6, shape=Shape.PALM).view.held is None


@pytest.mark.parametrize("side", [1, -1])
def test_it_shows_which_way_a_window_was_thrown(side):
    s = Scene().go(0.8, look=PANEL).go(0.5, shape=Shape.FIST)
    s.go(0.2, right=0.35 * side).go(0.15, shape=Shape.PALM)
    assert s.view.held.name == "Notes" and s.view.held.thrown == side
    assert s.go(1.8).view.held is None and s.windows.did == [("closed", "Notes")]


@pytest.mark.parametrize("apart", [0.25, -0.25])
def test_it_shows_how_far_two_fists_got(apart):
    s = Scene().go(0.8, look=PANEL, left=Shape.PALM).go(0.5, shape=Shape.FIST, left=Shape.FIST)
    assert s.view.held.pull == pytest.approx(0, abs=0.2)
    pulls = []
    for _ in range(10):
        s.go(0.06, apart=apart / 10)
        pulls.append(s.view.held.pull if s.view.held else None)
    seen = [abs(pull) for pull in pulls if pull is not None]
    assert seen == sorted(seen) and 0.6 < seen[-1] < 1.1 and pulls[-1] is None
    assert all(pull * apart > 0 for pull in pulls[2:] if pull is not None)


def test_it_shows_the_thumb():
    s = Scene().go(0.8).go(0.5, shape=Shape.THUMB)
    assert s.view.thumb == "up"
    assert s.go(0.2, tilt=45).go(0.6).view.thumb == "leans"
    assert s.go(0.2, tilt=-45).go(0.5, shape=Shape.PALM).view.thumb == ""


def test_it_says_why_it_stopped_but_not_if_that_was_meant():
    lowered = Scene().go(0.8).go(0.5, up=-0.65).go(0.6)
    gone = Scene().go(0.8).go(1.0, hand=False)
    away = Scene().go(0.8, look=PANEL).go(2.5, look=(3000.0, 0.0))
    for s, told in ((lowered, False), (gone, True), (away, True)):
        last = s.said[-1]
        assert not s.control.awake and last.startswith("Asleep") and isinstance(last, Note) == told


def test_it_says_when_it_is_dark_but_not_every_time():
    s = Scene()
    s.light = 20.0

    def told():
        return [line for line in s.said if "dark" in line]
    s.go(0.8)
    assert s.control.awake and not told()                 # the camera may still adjust itself
    s.go(1.5)
    assert len(told()) == 1 and isinstance(told()[0], Note)
    s.go(1.0, hand=False).go(0.8)
    assert s.control.awake and len(told()) == 1
    s.go(1.0, hand=False)
    s.t += 700                                            # a pause: it starts again after it
    s.go(0.8)
    assert s.control.awake and len(told()) == 1
    s.go(1.5)
    assert len(told()) == 2


def test_nor_does_it_say_so_when_the_light_only_flickers():
    """Some hold up a hand within a second after the start. The camera adjusts itself just then,
    and looks dark in a lit room."""
    s = Scene()
    for light in (110, 20, 110, 20, 110):
        s.light = light
        s.go(1.0)
    assert s.control.awake and not [line for line in s.said if "dark" in line]


def test_it_says_why_a_window_does_not_react():
    s = Scene()
    s.windows.locked = Window(5, 1, "Task Manager")
    s.control.check(s.t)
    assert not s.said                                     # nobody wants anything from it
    s.go(0.8)
    for _ in range(5):
        s.control.check(s.t)
    told = [line for line in s.said if line == system.BARRED.format("Task Manager")]
    assert len(told) == 1 and isinstance(told[0], Note)
