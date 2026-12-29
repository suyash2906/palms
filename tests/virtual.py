"""A solid, shaded hand in a room, as camera frames: tests the tracker with no camera.

This wraps round flesh about a skeleton and paints it into pictures in the
camera's own format, smeared when it moves. The skeletons are made up, but with
more care than those of :mod:`tests.fake`: these fold like a real fist.
"""

from __future__ import annotations

from typing import Dict, Sequence, Tuple

import cv2
import numpy as np

from palms.camera import Frame
from palms.tracker import FaceSeen
from tests import fake

# (from, to, radius at each end) in millimetres.
_FLESH = [(1, 2, 13, 11), (2, 3, 11, 10), (3, 4, 10, 8), (0, 1, 17, 14), (1, 5, 13, 9),
          (0, 5, 16, 11), (0, 9, 16, 11), (0, 13, 16, 11), (0, 17, 16, 10),
          (5, 9, 11, 11), (9, 13, 11, 11), (13, 17, 11, 10)]
_FLESH += [(b + i, b + i + 1, 10 - i - thin, 9 - i - thin)
           for b, thin in ((5, 0), (9, 0), (13, .5), (17, 1.5)) for i in range(3)]
_SMEAR = 0.022                           # seconds of exposure
# Joint positions of a made-up hand in mm: 21 times x y z.
_JOINTS = {
    "PALM": "7 114 -20 26 88 -24 46 60 -25 66 37 -22 85 19 -15 24 24 2 29 -19 10 32 -45 11 34 "
            "-66 11 2 21 1 -1 -27 9 -3 -58 11 -5 -81 11 -19 29 0 -29 -14 7 -36 -42 9 -41 -65 "
            "8 -36 44 0 -52 13 6 -61 -6 6 -69 -25 5",
    "FIST": "-16 73 -1 5 53 14 24 31 30 43 2 6 30 -3 -29 -4 -10 42 26 -30 17 29 -6 8 17 10 16 "
            "-18 -18 27 15 -39 -2 18 -10 -11 5 6 -2 -33 -15 11 -3 -34 -16 0 -6 -24 -12 10 -13 "
            "-48 -5 -2 -25 -21 -23 -22 0 -29 -33 14 -20",
}
PALM, FIST = (np.array(_JOINTS[k].split(), float).reshape(21, 3) / 1000 for k in ("PALM", "FIST"))


def _paint(world: np.ndarray, k: float) -> Tuple[np.ndarray, np.ndarray]:
    """(brightness, two colours and cover of a hand ``k`` pixels per mm, landmark pixels)."""
    w = world * 1000
    balls = [(w[a] * (1 - f) + w[b] * f, r * (1 - f) + s * f)
             for a, b, r, s in _FLESH for f in np.linspace(0, 1, 14)]
    balls += [(w[0] * (1 - v) + (w[a] * (1 - u) + w[b] * u) * v, 14 - 3 * v)
              for a, b in ((5, 9), (9, 13), (13, 17), (1, 5))
              for u in np.linspace(0, 1, 6) for v in np.linspace(.1, .95, 8)]
    down = w[0] - w[9]
    down /= np.linalg.norm(down)
    side = np.cross(down, [0, 0, 1.0])
    balls += [(w[0] + down * f * 200 + side * s * (17 + 14 * f), 18 + 11 * f)
              for f in np.linspace(0, 1, 40) for s in (-.6, 0, .6)]
    centres, radii = np.array([b[0] for b in balls]), np.array([b[1] for b in balls])
    low = centres[:, :2].min(0) - 40
    width, height = ((centres[:, :2].max(0) + 40 - low) * k).astype(int)
    depth = np.full((height, width), 1e4, np.float32)
    for (x, y, z), r in zip((centres - (*low, 0)) * k, radii * k):
        x0, y0, x1, y1 = max(int(x - r), 0), max(int(y - r), 0), int(x + r) + 2, int(y + r) + 2
        patch = depth[y0:y1, x0:x1]
        yy, xx = np.mgrid[y0:y0 + patch.shape[0], x0:x0 + patch.shape[1]]
        inside = r * r - (xx - x) ** 2 - (yy - y) ** 2
        np.minimum(patch, np.where(inside > 0, z - np.sqrt(np.maximum(inside, 0)), 1e4), out=patch)
    solid = (depth < 1e3).astype(np.float32)
    flat = np.minimum(depth, 900)
    gx, gy = cv2.Sobel(flat, cv2.CV_32F, 1, 0, scale=1 / 8), cv2.Sobel(flat, cv2.CV_32F, 0, 1, scale=1 / 8)
    facing = 1 / np.sqrt(gx ** 2 + gy ** 2 + 1)
    tone = (.38 + .72 * np.clip((.62 - .19 * gx - .41 * gy) * facing, 0, 1)) * solid
    hand = np.dstack([152 * tone, -17 * tone, 23 * tone, solid])
    return cv2.GaussianBlur(hand, (0, 0), 1.1), (w[:, :2] - low) * k


class Room:
    """Someone ``metres`` away with a hand up. Call :meth:`frame` for each picture."""

    def __init__(self, metres: float, size: Tuple[int, int] = fake.SIZE) -> None:
        rng = np.random.default_rng(0)
        (w, h), self.metres = size, metres
        self.scale = fake.FOCAL / metres                  # pixels per metre
        self.y = cv2.resize(rng.integers(50, 160, (9, 12), np.uint8), size,
                            interpolation=cv2.INTER_CUBIC)
        self.uv = np.full((h // 2, w // 2, 2), 128, np.uint8)
        self.grain = rng.normal(0, 3, (h, w)).astype(np.float32)
        self.head, self.count = (w / 2, h / 2 - 0.05 * self.scale), 0
        self.painted: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}

    def face(self, t: float) -> FaceSeen:
        return FaceSeen(self.head, self.scale, np.array([0, 0, self.metres * 1000]), (0, 0), t=t)

    def frame(self, t: float, world: np.ndarray, at: Sequence[float],
              speed: Sequence[float] = (0, 0)) -> Tuple[Frame, np.ndarray]:
        """(picture, true landmark pixels). ``at``: metres across and down from the head."""
        key = hash(world.tobytes())
        if key not in self.painted:
            self.painted[key] = _paint(world, self.scale / 1000)
        hand, px = self.painted[key]
        smear = np.asarray(speed) * self.scale * _SMEAR
        n = int(np.abs(smear).max()) | 1
        if n > 2:
            line, c = np.zeros((n, n), np.float32), n // 2
            ends = [tuple(int(round(v)) for v in c + sign * smear / 2) for sign in (-1, 1)]
            cv2.line(line, *ends, 1.0)
            hand = cv2.copyMakeBorder(hand, c, c, c, c, cv2.BORDER_CONSTANT)
            hand, px = cv2.filter2D(hand, -1, line / line.sum()), px + c
        corner = np.round((self.head + np.asarray(at) * self.scale - px.mean(0)) / 2).astype(int) * 2
        x, y = corner
        hand = hand[:hand.shape[0] & ~1, :hand.shape[1] & ~1]
        h, w = hand.shape[:2]
        lum, col = self.y.copy(), self.uv.copy()
        cover, area = hand[..., 3], (slice(y, y + h), slice(x, x + w))
        lum[area] = np.clip(lum[area] * (1 - cover) + hand[..., 0] + 16 * cover + self.grain[area], 0, 255)
        half = (slice(y // 2, (y + h) // 2), slice(x // 2, (x + w) // 2))
        col[half] = col[half] + hand[::2, ::2, 1:3]
        self.count += 1
        return Frame(self.count, t, lum, col), px + corner
