"""What is remembered of a hand from one picture to the next."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Optional, Tuple

import numpy as np

from palms.shapes import Steady
from palms.strokes import Path
from palms.tracker import KNUCKLES, HandSeen


@dataclass(eq=False)
class Hand:
    seen: HandSeen                       # in the last picture
    place: np.ndarray                    # of its knuckles, in picture pixels
    scale: float                         # pixels per metre there
    t: float
    sure: np.ndarray = field(default_factory=lambda: np.zeros(2))       # where it was read last
    read: int = 0                        # pictures in which its fingers could be read
    steady: Steady = field(default_factory=Steady)
    path: Path = field(default_factory=Path)
    held: Optional[Tuple[float, np.ndarray]] = None      # held up like this since, and where
    low: Optional[float] = None                          # down since
    # (time, metres above the face) over the last second and a bit.
    heights: Deque[Tuple[float, float]] = field(default_factory=lambda: deque(maxlen=60))

    @classmethod
    def first(cls, seen: HandSeen, t: float) -> "Hand":
        return cls(seen, seen.px[list(KNUCKLES)].mean(0), seen.px_per_m, t)

    def move_to(self, seen: HandSeen, t: float) -> np.ndarray:
        """Take in where it is now. Returns how far it went: metres right, up."""
        place = seen.px[list(KNUCKLES)].mean(0)
        # The size of a hand is misread by up to a third in single pictures.
        self.scale += (1 - math.exp(-max(t - self.t, 0.0) / 0.7)) * (seen.px_per_m - self.scale)
        # The picture is not mirrored: the user's right is its left, and it counts down.
        step = (self.place - place) / self.scale
        self.seen, self.place, self.t = seen, place, t
        if not seen.guessed:
            self.sure, self.read = place, self.read + 1
        self.steady.update(seen, t)
        self.path.add(step, t, not seen.guessed)
        return step
