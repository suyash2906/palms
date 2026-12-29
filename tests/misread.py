"""Pinches as the hand model misreads them from 2 m away. Made up, like all hands here, but its
mistakes are the usual ones: it puts the first fingertip at the thumb though the middle finger is
there, or sees the ring finger come along."""

import numpy as np

from palms.shapes import Shape
from tests import fake

THUMB, FIRST, MIDDLE, RING = 4, 8, 12, 16


def _hand(shape, rng):
    hand = fake.hand(shape, metres=2.0, noise=1.0, rng=rng)
    palm = float(np.linalg.norm(hand.world[9] - hand.world[0]))

    def put(tip, away, side, deeper):
        """This fingertip lies so far (in palm lengths) from the thumb in the picture, to that
        side (degrees, 0 is up), and so much deeper in the room, as far as the model knows."""
        way = np.array([np.sin(np.radians(side)), -np.cos(np.radians(side))]) * away * palm
        hand.px[tip] = hand.px[THUMB] + way * hand.px_per_m
        hand.world[tip] = hand.world[THUMB] + (*way, deeper * palm)
    return hand, put


def _reads_as_the_first(rng):
    hand, put = _hand(Shape.PINCH_MIDDLE, rng)
    put(FIRST, rng.uniform(0.05, 0.15), rng.uniform(-40, 40), rng.uniform(0.45, 0.60))
    put(MIDDLE, rng.uniform(0.28, 0.42), rng.uniform(-60, -20), rng.uniform(0.40, 0.55))
    return hand


def _ring_along(rng):
    hand, put = _hand(Shape.PINCH_MIDDLE, rng)
    put(MIDDLE, rng.uniform(0.22, 0.30), rng.uniform(-30, 10), rng.uniform(-0.3, -0.1))
    put(RING, rng.uniform(0.08, 0.18), rng.uniform(-60, -20), rng.uniform(-0.3, -0.1))
    return hand


def _plain(shape):
    return lambda rng: _hand(shape, rng)[0]


HANDS = [(shape, make(np.random.default_rng(100 * k + n)))
         for k, (shape, make) in enumerate((
             (Shape.PINCH, _plain(Shape.PINCH)), (Shape.PINCH_MIDDLE, _plain(Shape.PINCH_MIDDLE)),
             (Shape.PINCH_MIDDLE, _reads_as_the_first), (Shape.PINCH_MIDDLE, _ring_along),
             (Shape.PINCH_RING, _plain(Shape.PINCH_RING))))
         for n in range(8)]
