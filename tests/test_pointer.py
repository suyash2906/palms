"""The cursor follows the hand: finely when slow, far when fast, across both screens."""

import numpy as np
import pytest

from palms.pointer import Pointer, Wheel
from palms.system.kinds import Screen
from tests.test_screens import ABOVE

TV, LAPTOP = 0, 1


def reach(pointer, right, up, seconds, t=0.0, fps=30, tail=0.5):
    """A natural movement: speeds up, slows down. Returns (time, place each 1/120 s)."""
    if not pointer.moving:
        pointer.move((0, 0), t)
        pointer._began = t - 1                            # it has been pointing for a while
    shown, done = [], 0.0
    for i in range(1, int((seconds + tail) * fps) + 1):
        s = min(i / fps / seconds, 1.0)
        now = s ** 3 * (10 - 15 * s + 6 * s * s)
        pointer.move(((now - done) * right, (now - done) * up), t + i / fps)
        done = now
        shown += [pointer.at(t + i / fps + 0.02 + k / 120) for k in range(4)]
    return t + i / fps, np.array(shown)


def test_a_slow_hand_is_fine_and_a_fast_one_goes_far():
    p = Pointer(ABOVE)
    _, slow = reach(p, 0.01, 0, 0.5)
    assert 8 < np.ptp(slow[:, 0]) < 40                    # one centimetre: within a button
    p = Pointer(ABOVE)
    p.adopt(5, 540)
    _, fast = reach(p, 0.25, 0, 0.6)
    assert fast[-1, 0] > 1700                             # an easy reach: nearly across the screen
    assert np.ptp(fast[:, 1]) == 0


@pytest.mark.parametrize("cm,seconds", [(3, 0.33), (10, 0.45), (25, 0.65)])
def test_it_stops_where_the_hand_stops(cm, seconds):
    p = Pointer(ABOVE)
    p.adopt(2, 540)
    _, shown = reach(p, cm / 100, 0, seconds)
    assert shown[:, 0].max() - shown[-1, 0] <= 12         # does not shoot past
    assert (np.diff(shown[:, 0]) >= -8).all()             # nor jerks back
    assert abs(shown[-1, 0] - p.place[0]) <= 1


def test_a_resting_hand_does_not_shake_it():
    """It shakes like a real one from 2 m."""
    rng = np.random.default_rng(4)
    p, at = Pointer(ABOVE), np.zeros(2)
    p.move((0, 0), 0.0)
    shown = []
    for i in range(1, 300):
        new = np.array([0.0005 * np.sin(i / 9), 0.0004 * np.cos(i / 7)]) + rng.normal(0, 0.0005, 2)
        p.move(new - at, i / 30)
        at = new
        shown += [p.at(i / 30 + 0.02 + k / 120) for k in range(4)]
    shown = np.array(shown)
    assert (np.ptp(shown, axis=0) <= 10).all()


def test_one_misread_picture_does_not_throw_it():
    """At 2.1 m the knuckles were once read 4 cm off, for a single picture."""
    p = Pointer(ABOVE)
    t, before = reach(p, 0.05, 0, 0.5)
    shown = []
    for i, step in enumerate([(0.028, -0.024), (-0.027, 0.023), (0, 0), (0, 0)], 1):
        p.move(step, t + i / 30)
        shown += [p.at(t + i / 30 + 0.02 + k / 120) for k in range(4)]
    assert np.abs(np.array(shown) - before[-1]).max() < 15
    # A hand that really is there now is followed, one picture later.
    for i, step in enumerate([(0.05, 0), (0, 0), (0, 0)], 5):
        p.move(step, t + i / 30)
    assert p.place[0] > before[-1, 0] + 100


def test_a_hand_that_is_covered_does_not_drag_the_cursor_off():
    """When a resting hand vanishes, the tracker may follow something behind it for a
    moment. A quick hand is a smear that cannot be read either, but that one counts."""
    p = Pointer(ABOVE)
    t, before = reach(p, 0.04, 0, 0.4)
    for i in range(1, 8):
        p.move((-0.03, 0.02), t + i / 30, read=False)
        assert p.at(t + i / 30 + 0.02) == tuple(before[-1])
    p.move((0.21, -0.14), t + 8 / 30)                     # it is back, where it was
    p.move((0, 0), t + 9 / 30)
    assert np.abs(np.subtract(p.place, before[-1])).max() < 5
    p = Pointer(ABOVE)
    p.adopt(0, 540)
    p.move((0, 0), 0.0)
    p._began = -1
    for i in range(1, 9):                                 # a flick: too quick to read half way
        p.move((min(0.012 * i, 0.05), 0), i / 30, read=i < 4)
    assert p.place[0] > 1300


def test_edges_hold_unless_pushed():
    p = Pointer(ABOVE)
    p.adopt(300, 100)
    p.wall = 0.12
    t, _ = reach(p, 0, 0.10, 0.45)                        # up, against the edge below the TV
    assert p.screen == LAPTOP and p.place[1] == 0
    t, _ = reach(p, 0, 0.10, 0.45, t)                     # pushed again, on purpose
    assert p.screen == TV and p.place[1] < 0
    assert abs(p.place[0] - 300) < 5                      # straight up, as with a mouse
    for right, up, edge, value in ((-0.6, 0, 0, 0), (0.6, 0, 0, 1919), (0, 0.6, 1, -1080)):
        t, _ = reach(p, right, up, 1.0, t)
        assert p.screen == TV and p.place[edge] == value  # nothing beyond these edges


def test_reaching_for_the_top_edge_now_and_then_does_not_cross_it():
    """That is where the close buttons and tabs of full-screen windows are."""
    p, t = Pointer(ABOVE), 0.0
    p.wall = 0.12
    p.adopt(300, 100)
    for _ in range(6):
        t, _ = reach(p, 0, 0.08, 0.4, t, tail=2.0)
        assert p.screen == LAPTOP and p.place[1] == 0


def test_sliding_along_an_edge_does_not_cross_it():
    p = Pointer(ABOVE)
    p.adopt(100, 0)
    reach(p, 0.25, 0.05, 0.8)
    assert p.screen == LAPTOP and p.place[1] == 0


def test_a_shaking_hand_at_an_edge_does_not_cross_it():
    rng = np.random.default_rng(1)
    p, at = Pointer(ABOVE), np.zeros(2)
    p.adopt(700, 0)
    p.move((0, 0), 0.0)
    for i in range(1, 1800):                              # a whole minute
        new = rng.normal(0, 0.001, 2)
        assert not p.move(new - at, i / 30)
        at = new


def test_pushing_into_a_corner_counts_for_one_edge_only():
    """Close buttons are in the top right corner. Going far to the right to get there,
    where there is no other screen, is not a push at the top edge."""
    p = Pointer(ABOVE)
    p.wall = 0.12
    p.adopt(1500, 60)
    t, _ = reach(p, 0.30, 0, 0.5)
    t, _ = reach(p, 0, 0.05, 0.3, t)
    assert p.screen == LAPTOP and p.place == (1919, 0)
    reach(p, 0, 0.20, 0.5, t)                             # but this is one
    assert p.screen == TV


def test_an_edge_is_forgotten_once_the_cursor_has_left_it():
    p = Pointer(ABOVE)
    p.adopt(700, 0)
    t, _ = reach(p, 0, 0.02, 0.3)
    for i in range(1, 121):                               # slowly away from it, and back
        assert not p.move((0, (-0.05 if i <= 60 else 0.05) / 30), t + i / 30)
        assert p.screen == LAPTOP
    assert p.place[1] < 40


def test_each_screen_keeps_its_own_place():
    p = Pointer(ABOVE)
    p.adopt(300, 900)
    p.go(TV)
    assert p.place == (960, -540) == p.at(1.0)            # first time: the middle, at once
    reach(p, 0.05, 0, 0.4)
    there = p.place
    p.go(LAPTOP)
    assert p.place == (300, 900)
    p.go(TV)
    assert p.place == there


def test_undo():
    p = Pointer(ABOVE)
    t, _ = reach(p, 0.05, 0, 0.4)
    before = p.place
    reach(p, 0, -0.3, 0.5, t)
    assert p.place[1] > before[1] + 300
    p.back_to(t)
    assert p.place == before


def test_a_big_screen_is_crossed_with_the_same_reach():
    big = Screen("b", "4K", (0, 0, 3840, 2160), (0, 0, 3840, 2160), True, True, (600, 340))
    share = []
    for screen in (ABOVE[LAPTOP], big):
        p = Pointer([screen])
        p.adopt(0, 500)
        reach(p, 0.12, 0, 0.45)
        share.append(p.place[0] / screen.width)
    assert abs(share[0] - share[1]) < 0.01


def test_speed_is_a_setting():
    far = []
    for speed in (1.0, 1.5):
        p = Pointer(ABOVE, speed)
        p.adopt(0, 500)
        reach(p, 0.06, 0, 0.4)
        far.append(p.place[0])
    assert abs(far[1] / far[0] - 1.5) < 0.02


def two_fingers(right, up, seconds, wheel=None, t=0.0, **how):
    """Held still for a moment first. Returns (wheel, time, place each 1/120 s)."""
    wheel = wheel or Wheel()
    if not wheel.moving:
        for i in range(8):
            wheel.move((0, 0), t + i / 30)
        t += 8 / 30
    t, shown = reach(wheel, right, up, seconds, t - 1 / 30, **how)
    return wheel, t + 1 / 30, shown


def test_a_page_goes_with_two_fingers():
    far = {}
    for cm, seconds in ((3, 1.0), (10, 0.4), (20, 0.4)):
        _, _, page = two_fingers(0.004, cm / 100, seconds)
        assert np.ptp(page[:, 0]) == 0                    # straight along, never across
        assert (np.diff(page[:, 1]) <= 1).all()           # and never back
        far[cm] = -page[-1, 1]
    assert 20 < far[3] < 100                              # a few lines
    assert 450 < far[10] < 900                            # half a screen and more
    assert far[20] > 1200
    _, _, page = two_fingers(-0.10, 0.02, 0.4)
    assert np.ptp(page[:, 1]) == 0 and page[-1, 0] < -400


def test_a_hand_that_only_wanders_scrolls_nothing():
    rng = np.random.default_rng(2)
    wheel, at = Wheel(), np.zeros(2)
    for i in range(300):
        new = 0.006 * np.array([np.sin(i / 20), np.cos(i / 13)]) + rng.normal(0, 0.0008, 2)
        wheel.move(new - at, i / 30)
        at = new
    assert wheel.place == (0, 0) and not wheel.going


def test_a_page_waits_while_the_fingers_are_a_blur():
    clear = two_fingers(0, 0.12, 0.4)[2][-1, 1]
    wheel, t = Wheel(), 0.0
    for i in range(8):
        wheel.move((0, 0), i / 30)
    done, waiting = 0.0, []
    for i in range(1, 25):
        s = min(i / 12, 1.0)
        now, t = 0.12 * s ** 3 * (10 - 15 * s + 6 * s * s), (7 + i) / 30
        blur = 5 <= i < 9
        before = wheel.place
        wheel.move((0, now - done), t, read=not blur)
        if blur:
            waiting.append(wheel.place == before)
        done = now
    assert all(waiting) and abs(wheel.place[1] - clear) < 0.25 * abs(clear)


def test_a_falling_hand_scrolls_little():
    wheel, t, before = two_fingers(0, 0.10, 0.4)
    _, _, page = two_fingers(0, -0.65, 0.6, wheel, t, tail=0.0)
    assert np.abs(page[:, 1] - before[-1, 1]).max() < 450
