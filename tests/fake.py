"""A made-up person to test with: a jointed hand and a head, at any distance.

Same conventions as the tracker: the picture is not mirrored, so the user's
right is the picture's left, and picture y runs down.
"""

from __future__ import annotations

import math
from typing import Optional, Sequence, Tuple

import numpy as np

from palms.shapes import Shape
from palms.tracker import FaceSeen, HandSeen, Observation

SIZE = (2592, 1944)
FOCAL = SIZE[0] / 2 / math.tan(math.radians(36))

# The user's right hand, palm to the camera, fingers up, in metres: x right in
# the picture, y down, z away from the camera. Thumb side is picture right.
_BASES = np.array([[0.028, -0.090, 0], [0.005, -0.095, 0], [-0.016, -0.088, 0], [-0.036, -0.078, 0]])
_BONES = np.array([[.043, .025, .021], [.048, .030, .023], [.044, .028, .022], [.034, .020, .019]])
_SPREAD = np.radians([7, 1, -5, -12])
_OPEN, _CURLED, _BENT = (6, 8, 5), (80, 100, 60), (48, 42, 18)


def _finger(i: int, bends: Sequence[float]) -> np.ndarray:
    at, points, bend = _BASES[i].copy(), [_BASES[i]], 0.0
    for length, more in zip(_BONES[i], bends):
        bend += math.radians(more)
        # Straight up is (0, -1, 0); bending turns towards the palm (-z).
        step = np.array([math.sin(_SPREAD[i]) * math.cos(bend), -math.cos(bend), -math.sin(bend)])
        at = at + length * step
        points.append(at)
    return np.array(points)


def world(shape: Shape, tilt: float = 0.0) -> np.ndarray:
    """21 landmarks of a hand making ``shape``. ``tilt`` turns a thumbs-up, in
    degrees towards the user's right."""
    bends = {
        Shape.PALM: [_OPEN] * 4, Shape.FIST: [_CURLED] * 4, Shape.THUMB: [_CURLED] * 4,
        Shape.POINT: [_OPEN, _CURLED, _CURLED, _CURLED],
        Shape.TWO: [_OPEN, _OPEN, _CURLED, _CURLED],
        Shape.PINCH: [_BENT, (20, 25, 12), (20, 25, 12), (22, 25, 12)],
        Shape.PINCH_MIDDLE: [(8, 12, 6), (50, 44, 18), (24, 28, 12), (22, 25, 12)],
        Shape.PINCH_RING: [(8, 12, 6), (14, 18, 8), (55, 46, 18), (30, 30, 12)],
    }[shape]
    fingers = [_finger(i, b) for i, b in enumerate(bends)]
    root, knuckle = np.array([0.024, -0.020, -0.008]), np.array([0.046, -0.044, -0.016])
    if shape in (Shape.PINCH, Shape.PINCH_MIDDLE, Shape.PINCH_RING):
        tip = fingers[(Shape.PINCH, Shape.PINCH_MIDDLE, Shape.PINCH_RING).index(shape)][3] \
            + np.array([0.004, 0.006, -0.008])
        joint = (knuckle + tip) / 2 + np.array([0.008, 0, -0.004])
    elif shape is Shape.FIST:
        joint, tip = np.array([0.036, -0.068, -0.040]), np.array([0.012, -0.070, -0.052])
    elif shape is Shape.THUMB:
        joint, tip = np.array([0.078, -0.052, -0.016]), np.array([0.108, -0.058, -0.014])
    elif shape in (Shape.POINT, Shape.TWO):
        joint, tip = np.array([0.044, -0.070, -0.036]), np.array([0.022, -0.080, -0.048])
    else:
        joint, tip = np.array([0.070, -0.066, -0.014]), np.array([0.088, -0.088, -0.010])
    hand = np.vstack([[0, 0, 0], root, knuckle, joint, tip, *fingers])
    if shape is Shape.THUMB:                              # turned so the thumb points up
        turn = math.radians(90 - 11) + math.radians(tilt)
        c, s = math.cos(turn), math.sin(turn)
        hand = hand @ np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    return hand - hand.mean(0)


def hand(shape: Shape = Shape.POINT, at: Tuple[float, float] = (0.3, 0.0), metres: float = 2.0,
         noise: float = 0.0, right: bool = True, id: int = 1, tilt: float = 0.0,
         rng: Optional[np.random.Generator] = None, head: Tuple[float, float] = (0.0, 0.0)) -> HandSeen:
    """A hand ``at`` metres (to the user's right, up) from their head.

    ``noise`` is how far each landmark is misread, in picture pixels.
    """
    shape3 = world(shape, tilt)
    if not right:
        shape3 = shape3 * (-1, 1, 1)
    scale = FOCAL / metres
    cx, cy = SIZE[0] / 2 - (head[0] + at[0]) * scale, SIZE[1] / 2 - (head[1] + at[1]) * scale
    if noise:
        rng = rng or np.random.default_rng(0)
        shape3 = shape3 + rng.normal(0, noise / scale, shape3.shape) * (1, 1, 1.6)
    return HandSeen(id, right, shape3[:, :2] * scale + (cx, cy), shape3, 0.97, scale)


def turned(hand: HandSeen, degrees: float) -> HandSeen:
    """The same hand, turned in the picture: by 180 it hangs down."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    turn, middle = np.array([[c, s], [-s, c]]), hand.px.mean(0)
    hand.px = (hand.px - middle) @ turn + middle
    hand.world = np.column_stack([hand.world[:, :2] @ turn, hand.world[:, 2]])
    return hand


def face(metres: float = 2.0, look_at: Tuple[float, float] = (0.0, -96.5), head_share: float = 0.9,
         wrong: Tuple[float, float] = (0.0, 5.0), noise: float = 0.0, t: float = 0.0,
         at: Tuple[float, float] = (0.0, 0.0),
         rng: Optional[np.random.Generator] = None) -> FaceSeen:
    """A head looking at a point (mm from the camera: right, up).

    The head does ``head_share`` of the turning and the eyes the rest.
    ``wrong`` is a steady misreading in degrees, as every face has. The eyes are
    read as badly as by a webcam from across the room: up and down, a tilted head
    shows in them more than the eyes themselves, and the second reading hardly
    changes at all.
    """
    z = metres * 1000
    right = math.degrees(math.atan((look_at[0] - at[0] * 1000) / z))
    up = math.degrees(math.atan((look_at[1] - at[1] * 1000) / z))
    rng = rng or np.random.default_rng(0)
    a, b = rng.normal(0, noise, 2) if noise else (0.0, 0.0)
    eye = ((1 - head_share) * right, (1 - head_share) * up)
    c, d = rng.normal(0, 2 * noise, 2) if noise else (0.0, 0.0)
    iris = (eye[0] + c, eye[1] - 1.2 * head_share * up + 5 + d)
    gaze = (eye[0] - c, 0.3 * eye[1] - 12)
    scale = FOCAL / metres
    return FaceSeen((SIZE[0] / 2 - at[0] * scale, SIZE[1] / 2 - at[1] * scale), scale,
                    np.array([at[0] * 1000, at[1] * 1000, z]),
                    (head_share * right + wrong[0] + a, head_share * up + wrong[1] + b),
                    iris, gaze, 1.0, t)


def see(t: float, *hands: HandSeen, face: Optional[FaceSeen] = None,
        light: float = 110.0) -> Observation:
    return Observation(t=t, frame=int(t * 30), size=SIZE, hands=list(hands), face=face,
                       light=light, fps=30.0, busy_ms=24.0)
