"""Flings, swipes and what only looks like one."""

import numpy as np
import pytest

from palms.strokes import Path

RATE = 1 / 30


def ease(s):
    return s ** 3 * (10 - 15 * s + 6 * s * s)


class Track:
    """A path, picture by picture."""

    def __init__(self):
        self.path, self.t, self.strokes = Path(), 0.0, []

    def step(self, right=0.0, up=0.0, read=True):
        self.t += RATE
        self.path.add(np.array([right, up], float), self.t, read)
        stroke = self.path.struck()
        if stroke:
            self.strokes.append(stroke)
        return self

    def rest(self, seconds, read=True):
        for _ in range(round(seconds / RATE)):
            self.step(read=read)
        return self

    def go(self, seconds, right=0.0, up=0.0, read=True):
        n = round(seconds / RATE)
        for i in range(n):
            part = ease((i + 1) / n) - ease(i / n)
            self.step(right * part, up * part, read)
        return self


@pytest.mark.parametrize("read", [True, False])
@pytest.mark.parametrize("right, up", [(0.30, 0.03), (-0.25, 0.0), (0.02, 0.30)])
def test_a_quick_stroke_counts_once(right, up, read):
    track = Track().rest(0.5).go(0.23, right, up, read).rest(0.2)
    assert len(track.strokes) == 1
    stroke = track.strokes[0]
    assert stroke.sideways == (abs(right) > abs(up)) and stroke.way @ (right, up) > 0
    assert 1.2 < stroke.pace < 2.6 and abs(stroke.began - 0.5) < 0.1
    track.go(0.5, -right, -up).rest(0.5)                  # the way back
    assert len(track.strokes) == 1


def gentle(first, top, up, down):
    """A sweep that sets off gently: its steps from picture to picture in centimetres. They grow
    from the ``first`` one to the ``top`` one within ``up`` pictures, and ``down`` more end it."""
    return (*np.geomspace(first, top, up), *np.linspace(0.8 * top, 0.2 * top, down))


GENTLE = [gentle(1.2, 6.0, 8, 6), gentle(0.9, 6.0, 10, 3), gentle(1.5, 5.2, 8, 7)]


@pytest.mark.parametrize("steps", GENTLE)
@pytest.mark.parametrize("lost", [0, 6, 14])
def test_a_sweep_that_sets_off_gently(steps, lost):
    track = Track().rest(0.5)
    for k, step in enumerate(steps):
        track.step(-step / 100, read=k < 6 or not lost)
    track.rest(max(lost - 6, 0) / 30, read=False).rest(0.5)
    assert len(track.strokes) == 1
    stroke = track.strokes[0]
    assert stroke.way[0] < -0.19 and stroke.pace > 1.4 and abs(stroke.began - 0.5) < 0.15


def test_a_hand_that_is_lowered_goes_aside_as_well():
    """Down with the hand after a flick, with the thumb still up."""
    track = Track().rest(0.5)
    for step in GENTLE[1]:
        track.step(-step / 100, -0.65 * step / 100)
    assert not track.rest(0.5).strokes


def test_three_in_a_row_count_three_times():
    track = Track().rest(0.4)
    for _ in range(3):
        track.go(0.2, 0.28).rest(0.13).go(0.33, -0.28).rest(0.13)
    assert len(track.strokes) == 3 and all(s.way[0] > 0 for s in track.strokes)


def test_what_is_no_stroke():
    assert not Track().rest(0.5).go(0.7, 0.35).rest(0.3).strokes               # too slow
    assert not Track().rest(0.5).go(0.2, 0.10).rest(0.3).strokes               # too short
    assert not Track().go(0.2, 0.30).rest(0.3).strokes                         # it came in like that
    assert not Track().rest(0.5).step(0.2).step(-0.2).rest(0.3).strokes        # one misread picture


def test_a_smear_that_ends_is_not_yet_at_rest():
    track = Track().rest(0.5).go(0.2, 0.30, read=False).rest(0.05)
    assert not track.path.rests
    assert track.rest(0.1).path.rests


def test_a_stroke_counts_once_it_is_read():
    track = Track().rest(0.5).go(0.2, 0.30, read=False)
    assert not track.strokes
    track.step()
    assert len(track.strokes) == 1
    track = Track().rest(0.5).go(0.2, 0.30, read=False).rest(0.4, read=False)
    assert len(track.rest(0.3).strokes) == 1
    track = Track().rest(0.5).go(0.2, 0.30, read=False).rest(0.6, read=False)
    assert not track.rest(0.3).strokes                    # too late: who knows
    track = Track().rest(0.5).go(0.2, 0.0, 0.30, read=False).rest(0.4, read=False)
    assert not track.rest(0.3).strokes                    # and sooner if it went up


@pytest.mark.parametrize("pictures, strokes", [(4, 1), (15, 1), (21, 0)])
def test_a_stroke_that_shows_only_afterwards(pictures, strokes):
    """The tracker lost the hand half way. Once it is found again, it is clear where it went,
    but not how quickly, if that took long."""
    track = Track().rest(0.5)
    for step in (0.03, 0.04, 0.06):
        track.step(step)
    track.rest(pictures / 30, read=False).step(0.20)
    assert len(track.strokes) == strokes
    assert all(s.pace > 1.4 and s.way[0] > (0.25 if pictures == 4 else 0.17) for s in track.strokes)
    assert len(track.rest(0.3).strokes) == strokes


def test_the_tracker_got_stuck():
    """It took something behind the hand for it, and found it again a moment later."""
    track = Track().rest(0.5).go(0.1, 0.05)
    track.rest(0.2, read=False)                           # it seems to rest there
    assert not track.path.rests
    track.step(0.11).step(0.04).rest(0.3)                 # and seems to leap
    assert not track.strokes
    assert track.path.fling(0, 9, 0.15, 1.0) is None


def test_a_leap_is_spread_over_the_guesses_before_it():
    track = Track().rest(0.2).rest(0.1, read=False).step(0.08)
    places = [round(float(at[0]), 3) for _, at, _ in list(track.path._spots)[-4:]]
    assert places == [0.02, 0.04, 0.06, 0.08]


def test_found_again_where_it_always_was():
    """It never moved: something behind it did, and was followed for a while."""
    track = Track().rest(0.5).go(0.2, 0.30, read=False)
    track.step(-0.30).rest(0.3)
    assert not track.strokes and abs(track.path.at[0]) < 0.01
    assert track.path.fling(0, 9, 0.10, 1.0) is None


def test_nothing_flies_across_the_room():
    """Mixed up with something else, a hand can seem to be anywhere."""
    track = Track().rest(0.3).step(1.5)
    assert track.path.at[0] < 0.13


def test_out_of_sight_for_a_moment():
    """A fist, nothing for a quarter of a second, an open hand."""
    for far, gone, thrown in ((0.19, 0.24, True), (0.17, 0.20, True), (0.17, 0.45, False),
                              (0.08, 0.20, False)):
        track = Track().rest(0.4)
        track.t += gone - RATE
        track.step(-far, -0.03).rest(0.1)
        assert (track.path.fling(0, 9, 0.15, 1.0) is not None) == thrown, (far, gone)


def test_raised_and_lowered():
    track = Track().rest(0.3).go(0.4, 0.05, 0.5)
    assert not track.path.falls and not track.path.rises  # it has arrived
    track = Track().rest(0.3).step(0.01, 0.04).step(0.01, 0.04)
    assert track.path.rises and not track.path.falls
    track.step(0.01, -0.04).step(0.01, -0.04)
    assert track.path.falls and not track.path.rises
    track.step(0.05, -0.04).step(0.05, -0.04)
    assert not track.path.falls                           # rather aside


def test_how_far_it_went_since():
    track = Track().rest(0.5).go(0.2, 0.30).rest(0.2)
    assert track.path.gone(0.5) == pytest.approx(0.30, abs=0.02)
    assert track.path.gone(0.75) < 0.01 and track.path.gone(5.0) == 0
    assert track.path.long(0.8) and not track.path.long(0.95)


def test_a_fling_is_the_quick_part_of_the_way():
    track = Track().rest(0.3).go(1.0, 0.20).go(0.2, -0.35, -0.1).go(1.0, 0.2)
    fling = track.path.fling(0, 9, 0.15, 1.0)
    assert fling.way[0] < -0.28 and fling.way[1] < -0.05 and fling.pace > 1.0
    assert 1.28 < fling.began < fling.ended < 1.54
    assert track.path.fling(0, 1.2, 0.15, 1.0) is None    # not in that time
    assert track.path.fling(0, 9, 0.45, 1.0) is None      # not that far
    assert track.path.fling(0, 9, 0.15, 3.5) is None      # not that quick
