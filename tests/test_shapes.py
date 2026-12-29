"""Every hand shape is read correctly, near and far, either hand."""

import numpy as np
import pytest

from palms.shapes import PINCHES, Shape, Steady, classify, measure
from tests import fake
from tests.misread import HANDS


@pytest.mark.parametrize("right", [True, False])
@pytest.mark.parametrize("shape", list(Shape))
def test_clean_shapes(shape, right):
    assert classify(measure(fake.hand(shape, right=right))) is shape


@pytest.mark.parametrize("metres,noise,least", [(1, 1.5, .98), (2, 1.2, .97), (3, 1.0, .95), (4, 0.9, .90)])
def test_shapes_survive_distance(metres, noise, least):
    rng = np.random.default_rng(3)
    for shape in Shape:
        right = np.mean([classify(measure(fake.hand(shape, metres=metres, noise=noise, rng=rng)))
                         is shape for _ in range(200)])
        assert right >= least, f"{shape.value} at {metres} m: {right:.0%}"


def test_a_shape_must_settle_before_it_counts():
    steady = Steady()
    for i in range(5):
        steady.update(fake.hand(Shape.PALM), i / 30)
    assert steady.shape is Shape.PALM
    # One odd frame is not a fist.
    assert steady.update(fake.hand(Shape.FIST), 6 / 30) == (Shape.PALM, False)
    assert steady.update(fake.hand(Shape.PALM), 7 / 30) == (Shape.PALM, False)
    changes = [steady.update(fake.hand(Shape.FIST), (8 + i) / 30) for i in range(6)]
    assert (Shape.FIST, True) in changes and changes[0] == (Shape.PALM, False)


@pytest.mark.parametrize("shape", [s for s in Shape if s not in (Shape.POINT, Shape.THUMB)])
def test_a_hand_that_hangs_down_shows_nothing(shape):
    """At rest it can look like anything."""
    hangs = fake.turned(fake.hand(shape), 180)
    assert classify(measure(hangs)) is Shape.POINT
    leans = fake.turned(fake.hand(shape), 60)             # but nobody holds it quite upright
    assert classify(measure(leans)) is shape
    if shape in PINCHES:
        assert classify(measure(hangs), shape) is shape   # and a held one may go anywhere


def test_a_reading_that_is_hardly_more_than_a_guess_changes_nothing():
    steady = Steady()
    for i in range(8):
        steady.update(fake.hand(Shape.PALM), i / 30)
    for i in range(8, 16):
        hand = fake.hand(Shape.FIST)
        hand.score = 0.5
        assert steady.update(hand, i / 30) == (Shape.PALM, False)


def test_when_it_changed_if_it_could_not_be_read():
    steady, t = fist()
    for i in range(12):
        hand = fake.hand(Shape.PALM)
        hand.guessed = i < 9
        steady.update(hand, t + i / 30)
    assert steady.shape is Shape.PALM
    assert abs(steady.until - (t - 1 / 30)) < 0.01 and abs(steady.since - (t + 9 / 30)) < 0.01


def test_what_it_clearly_looked_like():
    steady = Steady()
    for i, (shape, score) in enumerate([(Shape.PALM, .99)] * 3 + [(Shape.FIST, .7)] * 3
                                       + [(Shape.FIST, .99), (Shape.PALM, .99)]):
        hand = fake.hand(shape)
        hand.score = score
        steady.update(hand, i / 30)
    assert steady.clearly == {Shape.PALM: 2 / 30}         # twice running, and with no doubt


def test_how_far_a_finger_is_from_the_thumb():
    steady = Steady()
    for i in range(20):
        steady.update(fake.hand(Shape.PALM if i < 15 else Shape.PINCH_MIDDLE), i / 30)
    assert steady.apart(Shape.PINCH_MIDDLE) < 0.3 < 0.8 < steady.apart(Shape.PINCH_MIDDLE, 0.4)


def test_pinches_are_told_apart():
    for shape in PINCHES:
        gap = measure(fake.hand(shape))["gap"]
        assert gap[:3].argmin() == PINCHES.index(shape)


def test_a_smear_does_not_change_the_shape():
    """While a hand is too fast to read, its last shape stands."""
    steady = Steady()
    for i in range(8):
        steady.update(fake.hand(Shape.FIST), i / 30)
    for i in range(8, 16):
        hand = fake.hand(Shape.PALM)
        hand.guessed = True
        assert steady.update(hand, i / 30) == (Shape.FIST, False)


def fist(before=Shape.PALM):
    """A fist that is settled, 0.5 s after ``before`` was. Returns it and the next time."""
    steady = Steady()
    for i in range(15):
        steady.update(fake.hand(before), i / 30)
    for i in range(15, 30):
        steady.update(fake.hand(Shape.FIST), i / 30)
    return steady, 1.0


@pytest.mark.parametrize("before", [Shape.PALM, Shape.POINT, Shape.TWO])
def test_a_fist_stays_one_whatever_was_before(before):
    steady, t = fist(before)
    assert steady.shape is Shape.FIST and abs(steady.since - 0.5) < 0.01


@pytest.mark.parametrize("looks", [Shape.PALM, Shape.POINT, Shape.PINCH_MIDDLE, Shape.TWO])
def test_a_fist_that_opens(looks):
    """It can look like many things on its way. One picture can be misread, two in a row not."""
    steady, t = fist()
    assert steady.update(fake.hand(looks), t) == (Shape.FIST, False)
    assert steady.update(fake.hand(Shape.FIST), t + 1 / 30) == (Shape.FIST, False)
    changes = [steady.update(fake.hand(looks), t + (2 + i) / 30)[0] for i in range(3)]
    assert changes[-1] is not Shape.FIST and abs(steady.since - (t + 2 / 30)) < 0.01


@pytest.mark.parametrize("how", ["a smear", "out of sight"])
def test_a_fist_that_looks_open_as_it_is_flung(how):
    """When it opened shows only after the smear."""
    steady, t = fist()
    steady.update(fake.hand(Shape.POINT), t)
    for i in range(1, 7):
        hand = fake.hand(Shape.FIST)
        hand.guessed = True
        if how == "a smear":
            assert steady.update(hand, t + i / 30) == (Shape.FIST, False)
    for i in range(7, 10):
        steady.update(fake.hand(Shape.PALM), t + i / 30)
    assert steady.shape is Shape.PALM and abs(steady.since - (t + 7 / 30)) < 0.01


def test_a_fist_may_get_looser_once_it_is_one():
    """On its way to a throw the first finger already comes up a little."""
    m = measure(fake.hand(Shape.FIST))
    assert m["reach"].max() < 1.2 and m["lead"] < 0.2
    m["reach"][0], m["lead"] = 1.45, 0.5
    assert classify(m, Shape.FIST) is Shape.FIST
    assert all(classify(m, now) is not Shape.FIST for now in (Shape.PALM, Shape.POINT))
    m["reach"][0] = 1.6                                   # that is one that points
    assert classify(m, Shape.FIST) is Shape.POINT


@pytest.mark.parametrize("reach, holds", [
    ((1.4, 1.5, 1.0, 1.0), True), ((1.2, 1.0, 0.8, 0.9), True), ((1.5, 1.5, 1.4, 1.4), False),
    ((1.3, 1.4, 1.4, 1.3), False)])
def test_the_last_two_fingers_tell_whether_a_fist_opened(reach, holds):
    """Real ones. In a fist that is held up to the camera the first two looked half stretched
    for seconds. One that was flung and opened was taken for a fist for as long, half open."""
    m = measure(fake.hand(Shape.FIST))
    m["reach"][:] = np.array(reach) - 0.01
    assert (classify(m, Shape.FIST) is Shape.FIST) == holds


@pytest.mark.parametrize("reach, looks", [
    ((1.44, 1.05, 0.80, 0.88), Shape.FIST), ((1.29, 1.23, 1.01, 1.05), Shape.FIST),
    ((1.26, 1.39, 1.38, 1.42), Shape.PINCH)])
def test_thumb_and_finger_that_touch_in_a_fist(reach, looks):
    """That let go of a window just before it was flung. With the other fingers out it is a
    pinch, and with a finger that points it always was."""
    m = measure(fake.hand(Shape.PINCH))
    m["reach"][:] = reach
    assert classify(m, Shape.FIST) is looks
    assert classify(m, Shape.POINT) is Shape.PINCH


@pytest.mark.parametrize("before, score, pictures", [
    (Shape.PALM, .97, 3), (Shape.PALM, .70, 5), (Shape.POINT, .97, 5)])
def test_an_open_hand_that_closes_tightly_is_a_fist_at_once(before, score, pictures):
    steady, count = Steady(), 0
    for i in range(15):
        steady.update(fake.hand(before), i / 30)
    while steady.shape is not Shape.FIST and count < 9:
        hand = fake.hand(Shape.FIST)
        hand.score = score
        steady.update(hand, (15 + count) / 30)
        count += 1
    assert count == pictures and abs(steady.since - 0.5) < 0.01


def test_a_fist_with_the_thumb_beside_it_is_no_thumbs_up():
    """The thumb has to stick out upwards, above everything else."""
    hand = fake.hand(Shape.FIST)
    hand.world[4] += (0.05, 0.0, 0.0)                    # out to the side
    hand.px[4] += (0.05 * hand.px_per_m, 0.0)
    assert classify(measure(hand)) is not Shape.THUMB


def test_touching_counts_however_deep_it_looks():
    """The model often puts touching fingers centimetres apart in depth."""
    for shape in PINCHES:
        hand = fake.hand(shape)
        hand.world[4, 2] += 0.06
        assert classify(measure(hand)) is shape


def test_a_middle_finger_that_reads_as_the_first():
    """Else every right-click from 2 m would be a left-click."""
    looks_first = 0
    for really, hand in HANDS:
        m = measure(hand)
        looks_first += really is Shape.PINCH_MIDDLE and m["gap"][0] < m["gap"][1]
        assert classify(m) is really
        assert classify(m, really) is really                         # and stays so once held
    assert looks_first >= 5


def test_a_right_click_with_the_ring_finger_along():
    """That finger often touches the thumb too, even more than the middle one, and right-clicks
    became middle-clicks. In a real one of those the middle finger is well away."""
    along = [measure(hand)["gap"] for really, hand in HANDS if really is Shape.PINCH_MIDDLE]
    assert sum(gap[2] < gap[1] for gap in along) >= 8
    assert sum(really is Shape.PINCH_RING for really, _ in HANDS) >= 5


def test_a_held_pinch_does_not_slip_into_another():
    first, middle = (next(hand for really, hand in HANDS if really is shape)
                     for shape in (Shape.PINCH, Shape.PINCH_MIDDLE))
    steady, t = Steady(), 0.0
    for hand, pictures, shape in ((first, 6, Shape.PINCH), (middle, 4, Shape.PINCH),
                                  (first, 6, Shape.PINCH), (middle, 9, Shape.PINCH_MIDDLE)):
        for _ in range(pictures):
            t += 1 / 30
            steady.update(hand, t)
        assert steady.shape is shape
