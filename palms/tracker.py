"""Find the user, their head and their hands in each camera frame.

Built for distance. Across the room a hand is a small patch of a big picture,
and the hand model looks at a 192-pixel version of whatever it is given. So it
is never given the whole picture: each hand gets its own close-up, moved along
with the hand from frame to frame, and new hands are looked for in a few areas
around the user's head. Up close or 4 m away, the model sees the same thing.

A hand is found once, then followed. Finding (:class:`HandEye`) looks for an open
palm and often misses a fist or a turned hand. Following (:class:`FingerEye`)
tells the model where the hand is and only asks what its fingers do, which works
for any shape. A hand moving faster than about a metre a second is a smear in
which no fingers can be read at all. It is then followed by its outline and
colour alone, until it slows down again.

Runs in its own process (:func:`run`) and sends one :class:`Observation` per
frame: numbers only, never pictures.

Viewer axes are used for everything real-world: x to the user's right, y up,
z from the screens towards the user, in millimetres, starting at the camera.
The picture is not mirrored, so the user's right is the picture's left.
"""

from __future__ import annotations

import itertools
import multiprocessing
import threading
import time
import zipfile
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from typing import Callable, List, Optional, Tuple

import cv2
import numpy as np

from palms import models, offline, system
from palms.camera import Box, Camera, CameraError, Frame, put_back

# Landmark numbers. Hand: wrist 0, then four per finger from the thumb.
WRIST, INDEX_BASE, MIDDLE_BASE, RING_BASE, PINKY_BASE = 0, 5, 9, 13, 17
KNUCKLES = (INDEX_BASE, MIDDLE_BASE, RING_BASE, PINKY_BASE)
# Face: corners of the user's right and left eye, and the two irises.
_RIGHT_EYE, _LEFT_EYE, _RIGHT_IRIS, _LEFT_IRIS = (33, 133), (263, 362), 468, 473

_HAND_PIXELS = 384       # looks at a hand bigger than this are shrunk
_SURE = 0.35             # how sure the finger model must be that it sees a hand
# A smear is read with little certainty, but a hand that is still is not: 99 of 100 times it is above
# 0.9 then. A fold of a shirt, or the hand that hangs down, gets 0.35 to 0.6.
_STILL = 0.6             # so sure it must be of one that is not quick
_HAND = 0.6              # and that it is one, where none was a moment ago
# A face passes for a hand now and then, for half a minute at a time. Then a hand that flies past
# it is lost to it. The model is less sure of the face: some 0.87 on average, and 0.98 of a hand
# in front of it.
_ON_FACE = np.array([0.10, 0.13])        # it reaches this far from its middle (metres)
_FACING = 0.97           # so sure it must be of a hand that is found there. Of the face: 1 in 100
_DOUBTED, _FOR_LONG = 0.90, 2.0          # and of one that stays, on average over so long (s)
_FACE_PIXELS = 320
_FINDER_WIDTH = 640      # the whole picture is shrunk to this to find faces
_KEEP_LOST = 0.5         # seconds a hand may vanish before it is given up
_KEEP_NEW = 0.2          # and one that was found, but could not be read even once since
# A smear is to be expected while a hand is quick. If it slows down and still
# cannot be read, it is not a hand any more: seconds allowed for either.
_QUICK, _GUESS_QUICK, _GUESS_SLOW = 0.5, 1.5, 0.5     # (the first in metres a second)
_TOO_QUICK = 1.6         # metres a second: a smear for certain, do not even try
# The finger model finds an open hand from 5 cm beside it, but a fist only from
# 2 or 3 cm. If it finds nothing, it is tried all round: this far off, in metres.
_ROUND = 0.045
# And one that got lost on the move is looked for this far on (metres), if it was quicker than
# this (metres a second).
_FURTHER, _GOING = 0.20, 0.2
# If it is nowhere there, it may have set off at once, and nobody knows where to: right, left
# or up (metres in the picture).
_ASIDE = ((0.3, 0.0), (-0.3, 0.0), (0.0, -0.3))
_AT_ONCE = 5             # so many of these places are looked at at the same time
_THERE = 0.08            # found again this near to where it was read last, it is the same hand
# Where new hands are looked for: metres sideways and down from the face, and how
# wide each look is. Wider ones miss hands: they get too small for the model.
_AREAS, _AREA = ((-0.42, 0.0), (0.42, 0.0), (0.0, 0.32), (-0.42, 0.32), (0.42, 0.32)), 0.6
_TOP_SPEED = 6.0         # metres a second: a hand found further off is another one
_FAR_OFF = 0.45          # metres: its looks are followed no further than this
_WIDE = 260              # pixels: the part of the small picture where it can be is shrunk to this
_LIKELY_SPEED = 2.0      # and this fast at most, if it was not seen going there
_AWAKE_FOR = 2.0         # seconds of full speed after the last hand was seen
_FACE_WIDTH_MM = 150.0
_EYEBALL_MM = 12.0       # radius: turns iris movement into an angle


@dataclass(eq=False)
class HandSeen:
    id: int              # stays the same while one hand is being followed
    right: bool          # the user's right hand
    px: np.ndarray       # (21, 2) picture pixels
    world: np.ndarray    # (21, 3) metres around the hand's centre
    score: float
    # Picture pixels per metre at the hand. Wobbles by a percent or so: smooth it
    # before dividing a position by it.
    px_per_m: float
    # Moving too fast to read: the place is right, the fingers are as last seen.
    guessed: bool = False


@dataclass(eq=False)
class FaceSeen:
    centre: Tuple[float, float]      # picture pixels
    px_per_m: float
    pos: np.ndarray                  # (3,) head position, viewer axes, mm
    # Where the nose points, degrees: right and up are positive. None when the
    # face was found but is too small or turned too far to read.
    head: Optional[Tuple[float, float]] = None
    # Eyes within the head, two independent readings of (right, up).
    iris: Tuple[float, float] = (0.0, 0.0)
    gaze: Tuple[float, float] = (0.0, 0.0)
    eyes_open: float = 1.0
    t: float = 0.0


@dataclass(eq=False)
class Observation:
    t: float                         # when the frame arrived (perf_counter)
    frame: int
    size: Tuple[int, int]
    hands: List[HandSeen] = field(default_factory=list)
    face: Optional[FaceSeen] = None
    light: float = 0.0
    blocked: bool = False            # the camera's privacy shutter is on
    fps: float = 0.0
    busy_ms: float = 0.0             # from frame arrival to this message


# -- the two MediaPipe models ----------------------------------------------
def _bytes(name: str) -> bytes:
    # As bytes: MediaPipe has trouble with some Windows paths.
    with open(models.path(name), "rb") as file:
        return file.read()


class HandEye:
    """Finds a hand somewhere in part of a picture. Not shared between threads."""

    def __init__(self, hands: int = 1, confidence: float = 0.5) -> None:
        import mediapipe as mp
        from mediapipe.tasks.python import vision
        from mediapipe.tasks.python.core.base_options import BaseOptions

        self._mp = mp
        self._model = vision.HandLandmarker.create_from_options(
            vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_buffer=_bytes("hand_landmarker.task")),
                running_mode=vision.RunningMode.IMAGE, num_hands=hands,
                min_hand_detection_confidence=confidence,
                min_hand_presence_confidence=confidence))

    def look(self, frame: Frame, box: Box) -> List[HandSeen]:
        found = self._model.detect(self._mp.Image(
            image_format=self._mp.ImageFormat.SRGB, data=frame.piece(box, _HAND_PIXELS)))
        return [_hand(marks, world, side[0].category_name, float(side[0].score), box)
                for marks, world, side in zip(found.hand_landmarks, found.hand_world_landmarks,
                                              found.handedness)]


class FingerEye:
    """Reads the fingers of a hand whose place is known already.

    This is the second half of MediaPipe's hand model, run on its own. Python has
    no ready-made way to do that, but the part is there to be asked for by name.
    Not shared between threads.
    """

    _PART = "mediapipe.tasks.vision.hand_landmarker.SingleHandLandmarksDetectorGraph"

    def __init__(self) -> None:
        import mediapipe as mp
        from mediapipe.framework.formats import rect_pb2
        from mediapipe.python import packet_creator, packet_getter
        from mediapipe.python._framework_bindings import task_runner
        from mediapipe.tasks.cc.core.proto import base_options_pb2, external_file_pb2
        from mediapipe.tasks.cc.vision.hand_landmarker.proto import (
            hand_landmarks_detector_graph_options_pb2 as part_options)
        from mediapipe.tasks.python.core import task_info

        with zipfile.ZipFile(models.path("hand_landmarker.task")) as bundle:
            model = external_file_pb2.ExternalFile(
                file_content=bundle.read("hand_landmarks_detector.tflite"))
        options = part_options.HandLandmarksDetectorGraphOptions(
            base_options=base_options_pb2.BaseOptions(model_asset=model),
            min_detection_confidence=_SURE)
        self._mp, self._put, self._get, self._rect = mp, packet_creator, packet_getter, rect_pb2
        self._part = task_runner.TaskRunner.create(task_info.TaskInfo(
            task_graph=self._PART, input_streams=["IMAGE:image", "HAND_RECT:place"],
            output_streams=["LANDMARKS:marks", "WORLD_LANDMARKS:world", "HANDEDNESS:side",
                            "PRESENCE_SCORE:sure"],
            task_options=type("Options", (), {"to_pb2": lambda _: options})(),
        ).generate_graph_config(False))

    def look(self, frame: Frame, px: np.ndarray) -> Optional[HandSeen]:
        """The hand near ``px``, its 21 landmarks as they were or are expected to be."""
        (x, y), size, turn = self._place(px)
        box = Box.around(x, y, 1.45 * size, frame.width, frame.height)      # room to turn it
        place = self._rect.NormalizedRect(
            x_center=(x - box.x) / box.side, y_center=(y - box.y) / box.side,
            width=size / box.side, height=size / box.side, rotation=turn)
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB,
                               data=frame.piece(box, _HAND_PIXELS))
        out = self._part.process({"image": self._put.create_image(image),
                                  "place": self._put.create_proto(place)})
        if out["marks"].is_empty():
            return None
        side = self._get.get_proto(out["side"]).classification[0]
        return _hand(self._get.get_proto(out["marks"]).landmark,
                     self._get.get_proto(out["world"]).landmark, side.label,
                     self._get.get_float(out["sure"]), box)

    @staticmethod
    def _place(px: np.ndarray) -> Tuple[np.ndarray, float, float]:
        """(middle, width, turn) of the square the model wants to see: along the
        hand, twice the size of its palm. The way MediaPipe itself works it out."""
        top = ((px[6] + px[14]) / 2 + px[10]) / 2
        turn = np.pi / 2 - np.arctan2(px[WRIST, 1] - top[1], top[0] - px[WRIST, 0])
        turn = (turn + np.pi) % (2 * np.pi) - np.pi
        upright = np.array([[np.cos(turn), np.sin(turn)], [-np.sin(turn), np.cos(turn)]])
        palm = px[[0, 1, 2, 3, 5, 6, 9, 10, 13, 14, 17, 18]] @ upright.T
        low, high = palm.min(0), palm.max(0)
        middle = (low + high) / 2 - (0, 0.1 * (high - low)[1])
        return upright.T @ middle, float(2 * (high - low).max()), float(turn)


def _hand(marks, world, side: str, score: float, box: Box) -> HandSeen:
    px = np.array([(m.x, m.y) for m in marks], np.float64) * box.side + (box.x, box.y)
    w = np.array([(m.x, m.y, m.z) for m in world], np.float64)
    # The model names hands as if the picture were mirrored; it is not.
    return HandSeen(0, side == "Left", px, w, score, _scale(px, w))


def _scale(px: np.ndarray, world: np.ndarray) -> float:
    """Pixels per metre at the hand, from how big its real shape appears."""
    a, b = px - px.mean(0), world[:, :2] - world[:, :2].mean(0)
    return float(np.sqrt((a ** 2).sum() / max((b ** 2).sum(), 1e-9)))


def hand_length(px: np.ndarray) -> float:
    """Wrist to fingertips of the open hand, in pixels, whatever its pose."""
    palm = np.linalg.norm(px[MIDDLE_BASE] - px[WRIST])
    across = np.linalg.norm(px[INDEX_BASE] - px[PINKY_BASE])
    return 2.0 * max(palm, 1.25 * across, 8.0)


class FaceEye:
    """The face model, plus the geometry that turns a face into a direction."""

    def __init__(self) -> None:
        import mediapipe as mp
        from mediapipe.tasks.cc.vision.face_geometry.proto import (
            geometry_pipeline_metadata_pb2 as meta)
        from mediapipe.tasks.python import vision
        from mediapipe.tasks.python.core.base_options import BaseOptions

        self._mp = mp
        self._model = vision.FaceLandmarker.create_from_options(
            vision.FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_buffer=_bytes("face_landmarker.task")),
                running_mode=vision.RunningMode.IMAGE, num_faces=1,
                min_face_detection_confidence=0.4, min_face_presence_confidence=0.4,
                output_face_blendshapes=True))
        # The model ships with an average head in centimetres, and the list of
        # points on it that hold still when the face moves.
        with zipfile.ZipFile(models.path("face_landmarker.task")) as bundle:
            head = meta.GeometryPipelineMetadata.FromString(
                bundle.read("geometry_pipeline_metadata_landmarks.binarypb"))
        shape = np.array(head.canonical_mesh.vertex_buffer, np.float64).reshape(-1, 5)[:, :3]
        self._points = np.array([p.landmark_id for p in head.procrustes_landmark_basis])
        self._weights = np.array([p.weight for p in head.procrustes_landmark_basis])
        self._weights /= self._weights.sum()
        self._head = shape[self._points] * 10.0          # millimetres

    def look(self, frame: Frame, box: Box, focal: float) -> Optional[FaceSeen]:
        rgb = frame.piece(box, _FACE_PIXELS)
        found = self._model.detect(
            self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb))
        if not found.face_landmarks:
            return None
        marks = found.face_landmarks[0]
        # x right in the picture, y up, z towards the camera, in pixels.
        q = np.array([(m.x, -m.y, -m.z) for m in marks], np.float64) * box.side
        rot, scale = _fit(self._head, q[self._points], self._weights)
        middle = q[self._points].T @ self._weights
        u, v = middle[0] + box.x, -middle[1] + box.y

        # The model sees the head as if the camera pointed straight at it; turn
        # that by the angle at which the head really sits in the picture.
        a, b = (u - frame.width / 2) / focal, -(v - frame.height / 2) / focal
        nose = _tilt_to(np.array([-a, -b, 1.0])) @ rot @ np.array([0.0, 0.0, 1.0])
        z = focal / scale
        seen = FaceSeen((float(u), float(v)), scale * 1000.0, np.array([-a * z, b * z, z]),
                        t=frame.t)
        if nose[2] > 0.2:                                # facing the camera side
            seen.head = (float(np.degrees(np.arctan(-nose[0] / nose[2]))),
                         float(np.degrees(np.arctan(nose[1] / nose[2]))))
        seen.iris = _iris(q, rot, scale)
        seen.gaze, seen.eyes_open = _expression(found.face_blendshapes)
        return seen


def _fit(shape: np.ndarray, seen: np.ndarray, weights: np.ndarray) -> Tuple[np.ndarray, float]:
    """The rotation and scale that best turn ``shape`` into ``seen``."""
    a = shape - weights @ shape
    b = seen - weights @ seen
    u, s, vt = np.linalg.svd((b * weights[:, None]).T @ a)
    flip = np.diag([1.0, 1.0, np.sign(np.linalg.det(u @ vt))])
    scale = float((s * np.diag(flip)).sum() / (weights @ (a ** 2).sum(1)))
    return u @ flip @ vt, max(scale, 1e-6)


def _tilt_to(direction: np.ndarray) -> np.ndarray:
    """The smallest rotation that takes straight-ahead (0, 0, 1) to ``direction``."""
    d = direction / np.linalg.norm(direction)
    axis = np.array([-d[1], d[0], 0.0])                  # (0,0,1) x d
    k = np.array([[0, 0, axis[1]], [0, 0, -axis[0]], [-axis[1], axis[0], 0]])
    return np.eye(3) + k + k @ k / (1.0 + d[2])


def _iris(q: np.ndarray, rot: np.ndarray, scale: float) -> Tuple[float, float]:
    """Eye direction within the head in degrees (right, up), from the irises."""
    if len(q) <= _LEFT_IRIS:
        return 0.0, 0.0
    offsets = [rot.T @ (q[iris] - (q[c0] + q[c1]) / 2) / scale
               for iris, (c0, c1) in ((_RIGHT_IRIS, _RIGHT_EYE), (_LEFT_IRIS, _LEFT_EYE))]
    x, y, _ = np.mean(offsets, axis=0)
    return (float(np.degrees(np.arctan(-x / _EYEBALL_MM))),
            float(np.degrees(np.arctan(y / _EYEBALL_MM))))


def _expression(shapes) -> Tuple[Tuple[float, float], float]:
    """A second reading of the eyes, from the model's own expression scores."""
    if not shapes:
        return (0.0, 0.0), 1.0
    s = {c.category_name: c.score for c in shapes[0]}
    right = (s.get("eyeLookOutRight", 0) + s.get("eyeLookInLeft", 0)
             - s.get("eyeLookInRight", 0) - s.get("eyeLookOutLeft", 0)) / 2
    up = (s.get("eyeLookUpRight", 0) + s.get("eyeLookUpLeft", 0)
          - s.get("eyeLookDownRight", 0) - s.get("eyeLookDownLeft", 0)) / 2
    shut = (s.get("eyeBlinkLeft", 0) + s.get("eyeBlinkRight", 0)) / 2
    return (30.0 * right, 30.0 * up), 1.0 - shut


# -- following across frames -----------------------------------------------
@dataclass(eq=False)
class _Track:
    seen: HandSeen
    t: float                 # when it was last known where the hand is
    eye: FingerEye
    read_at: float = 0.0     # when its fingers were last read, and how it was then
    read: Optional[HandSeen] = None
    going: np.ndarray = field(default_factory=lambda: np.zeros(2))      # its velocity then
    known: bool = False      # it was read again since it was found: it is a hand
    looks: int = 0           # how often it was looked for since then
    velocity: np.ndarray = field(default_factory=lambda: np.zeros(2))   # pixels/s
    misses: int = 0          # pictures since then
    slow: float = 0.0        # seconds of those in which it was not even quick
    tiny: Optional[np.ndarray] = None    # the last picture, small, to compare with
    votes: float = 0.0       # above 0: it is the right hand
    sure: float = 1.0        # how sure the model was of late that it is a hand
    path: List[Tuple[float, np.ndarray]] = field(default_factory=list)   # (time, centre)

    def __post_init__(self) -> None:
        self.read = self.read or self.seen

    @property
    def centre(self) -> np.ndarray:
        return _middle(self.seen.px)

    def put(self, seen: HandSeen, t: float) -> None:
        """This is how and where it is at ``t``."""
        self.seen, self.t = seen, t
        self.path = [p for p in self.path if 0 < t - p[0] < _KEEP_LOST] + [(t, self.centre)]

    def next_place(self) -> np.ndarray:
        """Where to look for it next. Something behind it may have been taken for it. Then it
        went on from there, or the way it went before, or it never moved and only looks
        different now. Or it was still, and off before anything could be seen of that."""
        metre, there = self.seen.px_per_m, _middle(self.read.px)
        way, pace = self.centre - there, float(np.linalg.norm(self.going))
        far = float(np.linalg.norm(way))
        ahead = [there + self.going * (_FURTHER * metre / pace)] if pace > _GOING * metre else []
        if far > 0.05 * metre:
            further = self.centre + way * (_FURTHER * metre / far)
            places = [further, there, *(ahead or [further]), self.centre]
        else:
            places = [self.centre, *ahead]
        places += [there + np.multiply(aside, metre) for aside in _ASIDE]
        self.looks += 1
        return places[(self.looks - 1) % len(places)]

    def was(self, t: float) -> np.ndarray:
        """Where its centre was thought to be at ``t``, a moment ago."""
        return min(self.path, key=lambda p: abs(p[0] - t))[1] if self.path else self.centre


def _middle(px: np.ndarray) -> np.ndarray:
    return (px.min(0) + px.max(0)) / 2


def _between(row: np.ndarray, i: int) -> float:
    """How far from ``i`` the lowest point of a valley lies, in parts of a pixel."""
    if not 0 < i < len(row) - 1:
        return 0.0
    left, low, right = (float(v) for v in row[i - 1:i + 2])
    return 0.5 * (left - right) / max(left - 2 * low + right, 1e-9)


class Tracker:
    """Turns frames into observations. One call to :meth:`process` per frame."""

    def __init__(self, lens_degrees: float = 72.0) -> None:
        self._lens = lens_degrees
        self._spare = [FingerEye(), FingerEye()]             # follow one hand each
        self._search = [HandEye(1, 0.55) for _ in range(_AT_ONCE)]
        self._feelers = [FingerEye() for _ in range(_AT_ONCE)]       # one for each of these searches
        self._searches: List[Optional[Tuple[Future, Frame]]] = [None] * _AT_ONCE
        self._face_eye = FaceEye()
        self._finder: Optional[cv2.FaceDetectorYN] = None
        self._pool = ThreadPoolExecutor(3 + _AT_ONCE, thread_name_prefix="see")
        self._tracks: List[_Track] = []
        self._ids = itertools.count(1)
        self._area = self._turn = 0      # which place, and which lost hand, is next
        self._face: Optional[FaceSeen] = None
        self._face_job: Optional[Future] = None
        self._face_frame = 0
        self._found_at = 0.0             # when the finder last scanned
        self._scans = 0
        self._searched_at = 0.0          # when a search for hands last began
        self._hand_at = float("-inf")    # when a hand was last seen
        self._times: List[float] = []

    @property
    def awake(self) -> bool:
        return time.perf_counter() - self._hand_at < _AWAKE_FOR

    def focal(self, frame: Frame) -> float:
        """The lens, as pixels: how far away the picture 'is' from the eye point."""
        return frame.width / 2 / np.tan(np.radians(self._lens / 2))

    # -- one frame --------------------------------------------------------
    def process(self, frame: Frame) -> Observation:
        # Only the hands already in use are waited for (18 ms). The face and the
        # search for new hands take longer and are picked up when they are done.
        self._read_face(frame)
        frame.tiny()                                      # made once, used by both
        follow = [self._pool.submit(self._follow, t, frame) for t in self._tracks]
        kept = [t for t, job in zip(self._tracks, follow) if job.result()]
        self._spare += [t.eye for t in self._tracks if t not in kept]
        self._tracks = self._without_doubles(kept)
        self._look_for_hands(frame)
        if self._tracks:
            self._hand_at = time.perf_counter()

        self._times = [t for t in self._times if frame.t - t < 1.0] + [frame.t]
        return Observation(
            t=frame.t, frame=frame.id, size=(frame.width, frame.height),
            hands=[t.seen for t in self._tracks if t.t == frame.t],
            face=self._face if self._face and frame.t - self._face.t < 0.6 else None,
            light=frame.light(), blocked=frame.blocked, fps=float(len(self._times)),
            busy_ms=(time.perf_counter() - frame.t) * 1000)

    # -- hands ------------------------------------------------------------
    def _follow(self, track: _Track, frame: Frame) -> bool:
        """Look where the hand should be now. False once it is lost for good."""
        dt = max(frame.t - track.t, 1e-3)
        moved = self._moved(track, frame, dt)
        guess = moved if moved is not None else track.velocity * min(dt, 0.12)
        if np.linalg.norm(guess) / dt < _TOO_QUICK * track.seen.px_per_m or moved is None:
            seen = track.eye.look(frame, track.seen.px + guess)
            quick = np.linalg.norm(guess) / dt > _QUICK * track.seen.px_per_m
            if seen is not None and (quick or seen.score > _STILL) and \
                    0.5 < hand_length(seen.px) / hand_length(track.seen.px) < 2.0 and \
                    not (track.misses and self._may_be_face(seen, track.read)):
                self._take(track, seen, frame.t)
                track.tiny = frame.tiny()[0]
                return track.sure > _DOUBTED or not self._on_face(seen)
        track.misses += 1
        if moved is not None and track.known:
            if np.linalg.norm(moved) / dt < _QUICK * track.seen.px_per_m:
                track.slow += dt
            if track.slow < _GUESS_SLOW and frame.t - track.read_at < _GUESS_QUICK:
                track.put(replace(track.seen, px=track.seen.px + moved, guessed=True), frame.t)
                track.velocity, track.tiny = moved / dt, frame.tiny()[0]
        return frame.t - track.t < (_KEEP_LOST if track.known else _KEEP_NEW)

    @staticmethod
    def _take(track: _Track, seen: HandSeen, t: float) -> None:
        """The fingers were read: move the track on to them."""
        before, dt = track.centre, t - track.t
        # Which hand it is can be misread in one picture, less so over many.
        track.votes = 0.95 * track.votes + (seen.score if seen.right else -seen.score)
        track.sure += (seen.score - track.sure) * min((t - track.read_at) / _FOR_LONG, 1.0)
        seen.id, seen.right = track.seen.id, track.votes > 0
        track.put(seen, t)
        track.read_at, track.read, track.known = t, seen, True
        track.misses = track.looks = 0
        track.slow = 0.0
        if dt > 0:                                        # else only its place was put right
            track.velocity = 0.5 * track.velocity + 0.5 * (track.centre - before) / dt
        track.going = track.velocity

    @staticmethod
    def _moved(track: _Track, frame: Frame, dt: float) -> Optional[np.ndarray]:
        """How far the hand moved since the last picture, in pixels, by its looks alone.

        Slides the hand's outline, as it looked a moment ago, over the new picture
        until brightness and colour fit. None if it fits nowhere in particular.
        """
        if track.tiny is None:
            return None
        now, k = frame.tiny()
        if track.tiny.shape != now.shape:
            return None
        hull = cv2.convexHull((track.seen.px * k).astype(np.float32))[:, 0]
        # A near hand is looked for in a coarser picture, and so is one that can be far off by
        # now. It is still as large there as one 2 to 3 m away. Otherwise this takes long, the
        # next picture is skipped, which makes it longer yet: 14 pictures a second, not 30.
        long = float(np.ptp(hull, axis=0).max())
        far = 2 * min(_TOP_SPEED * dt, _FAR_OFF) * track.seen.px_per_m * k
        step = max(1, int(long // 40), int(np.ceil((long + far) / _WIDE)))
        before, now, hull, k = track.tiny[::step, ::step], now[::step, ::step], hull / step, k / step
        size = np.array([now.shape[1], now.shape[0]])
        low = np.maximum(np.floor(hull.min(0)).astype(int) - 1, 0)
        high = np.minimum(np.ceil(hull.max(0)).astype(int) + 2, size)
        if (high - low).min() < 5:
            return None
        metre = track.seen.px_per_m * k
        reach = int(np.ceil(min(_TOP_SPEED * dt, _FAR_OFF) * metre)) + 1
        a, b = np.maximum(low - reach, 0), np.minimum(high + reach, size)
        shape = np.zeros((high - low)[::-1], np.float32)
        bones = np.round(track.seen.px * k - low).astype(np.int32)
        cv2.fillPoly(shape, [bones[[0, 1, 5, 9, 13, 17]]], 1.0)
        for finger in range(5):
            cv2.polylines(shape, [bones[1 + 4 * finger:5 + 4 * finger]], False, 1.0,
                          max(2, int(round(0.02 * metre))))
        fit = cv2.matchTemplate(now[a[1]:b[1], a[0]:b[0]].astype(np.float32),
                                before[low[1]:high[1], low[0]:high[0]].astype(np.float32),
                                cv2.TM_SQDIFF, mask=shape)
        fit /= max(float(np.median(fit)), 1e-6)           # 1 is how badly any odd place fits
        # Hands do not turn on the spot at full speed: prefer places near where it
        # was heading. Being 8 cm off that costs as much as fitting 0.15 worse.
        there = track.velocity * dt * k + (low - a)
        y, x = np.mgrid[:fit.shape[0], :fit.shape[1]]
        off = ((x - there[0]) ** 2 + (y - there[1]) ** 2) / metre ** 2
        cost = fit + 0.15 * off / 0.08 ** 2
        row, col = np.unravel_index(cost.argmin(), cost.shape)
        if fit[row, col] > 0.5:
            return None
        # Across the room one pixel here is a centimetre, and the errors add up
        # from picture to picture: read the place between the pixels too.
        spot = (col + _between(cost[row], col), row + _between(cost[:, col], row))
        return (np.array(spot) + a - low) / k

    def _without_doubles(self, tracks: List[_Track]) -> List[_Track]:
        """Two close-ups can drift onto one hand. Keep the older one."""
        out: List[_Track] = []
        for track in tracks:
            if any(self._same(track.seen, other.seen) for other in out):
                self._spare.append(track.eye)
            else:
                out.append(track)
        return out

    def _on_face(self, seen: HandSeen) -> bool:
        """Whether it lies on the user's face, so that it may be nothing but that."""
        if self._face is None:
            return False
        off = (_middle(seen.px) - self._face.centre) / self._face.px_per_m / _ON_FACE
        return float(off @ off) < 1.0

    def _may_be_face(self, seen: HandSeen, before: Optional[HandSeen] = None) -> bool:
        """Whether what was found there is nothing but the face. ``before``: the hand it could
        be, as it was last read. If that was in front of the face already, it still is."""
        return seen.score < _FACING and self._on_face(seen) and \
            not (before is not None and self._on_face(before))

    @staticmethod
    def _same(a: HandSeen, b: HandSeen) -> bool:
        apart = np.linalg.norm(a.px[list(KNUCKLES)].mean(0) - b.px[list(KNUCKLES)].mean(0))
        return apart < 0.35 * max(hand_length(a.px), hand_length(b.px))

    def _look_for_hands(self, frame: Frame) -> None:
        """Take in finished searches and start the next ones, without waiting."""
        for i, running in enumerate(self._searches):
            if running is not None and running[0].done():
                self._searches[i] = None
                for seen in running[0].result():
                    self._welcome(seen, running[1])
        steady = [t for t in self._tracks if not t.misses]
        if not self._face or len(steady) == 2:
            return
        # With one hand in use, looking for a second is not urgent: a glance now
        # and then leaves the processor to the hand that is moving the cursor.
        if steady and frame.t - self._searched_at < 0.09:
            return
        self._searched_at = frame.t
        lost = [t for t in self._tracks if t.misses > 1]
        for i in range(_AT_ONCE if lost else 1 if steady else 2):
            if self._searches[i] is not None:
                continue
            if lost and i == 0:
                self._turn += 1
                hand = lost[self._turn % len(lost)]
                job = self._pool.submit(self._feel, hand.seen, hand.read, frame)
            else:
                box = self._next_area(frame, self._face, steady)
                if lost:                                  # an open hand is found further off
                    hand = lost[self._turn % len(lost)]
                    box = Box.around(*hand.next_place(), 3 * hand_length(hand.seen.px),
                                     frame.width, frame.height)
                job = self._pool.submit(self._find, i, frame, box)
            self._searches[i] = (job, frame)

    def _find(self, i: int, frame: Frame, box: Box) -> List[HandSeen]:
        """Look for a hand in ``box``. At first sight the folds of a shirt can look like one,
        but not when its fingers are read once more. That also tells how sure it is: the search
        itself only says how sure it is of which hand."""
        return [replace(seen, score=again.score) for seen in self._search[i].look(frame, box)
                if (again := self._feelers[i].look(frame, seen.px)) and again.score > _HAND]

    def _feel(self, hand: HandSeen, read: HandSeen, frame: Frame) -> List[HandSeen]:
        """Look for the fingers where they were last read, and all round the place where the
        hand seems to be."""
        seen = self._feelers[0].look(frame, read.px)
        if seen is not None and seen.score > 0.9:
            return [seen]
        best: List[HandSeen] = []
        for angle in np.radians((0, 180, 90, 270, 45, 225, 135, 315)):
            aside = _ROUND * hand.px_per_m * np.array([np.cos(angle), np.sin(angle)])
            seen = self._feelers[0].look(frame, hand.px + aside)
            if seen is not None and seen.score > (best[0].score if best else _HAND):
                best = [seen]
                if seen.score > 0.9:
                    break
        return best

    def _next_area(self, frame: Frame, face: FaceSeen, steady: List[_Track]) -> Box:
        """Where to look for new hands: beside and below the head, turn by turn."""
        (x, y), m = face.centre, face.px_per_m
        spots = [(x + across * m, y + down * m) for across, down in _AREAS]
        if steady:                                        # not where the first hand is
            spots.sort(key=lambda s: np.hypot(*(steady[0].centre - s)))
            spots = spots[2:]
        self._area = (self._area + 1) % len(spots)
        return Box.around(*spots[self._area], _AREA * m, frame.width, frame.height)

    def _welcome(self, seen: HandSeen, frame: Frame) -> None:
        """Start following a newly found hand, if it is new and believable."""
        # It was found in a picture a moment old. A hand that could be read then, or since, is
        # no new one, even if it is somewhere else by now, or a smear.
        if any(not t.misses and self._same(seen, t.seen) or frame.t < t.read_at + 0.01 and
               np.linalg.norm(_middle(seen.px) - t.was(frame.t)) < 0.35 * hand_length(seen.px)
               for t in self._tracks):
            return
        for track in self._tracks:
            # Followed by its looks alone, a hand's place slips, or it outran its
            # close-up. This is where it really was, in a picture a moment old.
            then = track.was(frame.t)
            slipped, moved = (float(np.linalg.norm(_middle(seen.px) - place)) / seen.px_per_m
                              for place in (then, _middle(track.read.px)))
            near = slipped < 0.15 + _TOP_SPEED * max(frame.t - track.t, 0.0) or \
                moved < _THERE or seen.right == (track.votes > 0) and \
                moved < 0.10 + _LIKELY_SPEED * max(frame.t - track.read_at, 0.0)
            if track.misses and frame.t > track.read_at + 0.01 and near and \
                    0.5 < hand_length(seen.px) / hand_length(track.seen.px) < 2.0 and \
                    not self._may_be_face(seen, track.read):
                # Whatever was taken for it since it was last read: it was here.
                track.path = [p for p in track.path if p[0] < track.read_at + 0.01] + \
                    [(frame.t, _middle(seen.px))]
                # Add what it moved since then. Unless it is still where its fingers were
                # last read: then it never moved, and something behind it was followed.
                if frame.t < track.t and slipped < moved:
                    seen.px = seen.px + track.centre - then
                else:
                    track.tiny = frame.tiny()[0]
                self._take(track, seen, max(frame.t, track.t))
                return
        if not self._spare or self._may_be_face(seen):
            return
        if self._face:
            # A real hand is about 19 cm long. Allow for reaching towards the
            # camera, but not for a poster or a pattern on a cushion.
            ratio = hand_length(seen.px) / (0.19 * self._face.px_per_m)
            if not 0.45 < ratio < 3.0:
                return
        seen.id = next(self._ids)
        track = _Track(seen, frame.t, self._spare.pop(), frame.t, tiny=frame.tiny()[0],
                       votes=seen.score if seen.right else -seen.score)
        track.put(seen, frame.t)
        self._tracks.append(track)

    # -- the face ---------------------------------------------------------
    def _read_face(self, frame: Frame) -> None:
        """Take in a finished face reading and start the next, without waiting."""
        if self._face_job is not None:
            if not self._face_job.done():
                return
            seen = self._face_job.result()
            self._face_job = None
            if seen is not None:
                self._face = seen
            elif self._face and frame.t - self._face.t > 0.8:
                self._face = None
        if frame.id - self._face_frame >= 2:
            self._face_frame = frame.id
            self._face_job = self._pool.submit(self._see_face, frame, self._face)

    def _see_face(self, frame: Frame, last: Optional[FaceSeen]) -> Optional[FaceSeen]:
        focal = self.focal(frame)
        if last is not None and frame.t - last.t < 0.4:
            side = 0.27 * last.px_per_m
            seen = self._face_eye.look(
                frame, Box.around(*last.centre, side, frame.width, frame.height), focal)
            if seen is not None:
                return seen
        if frame.t - self._found_at < 0.15:              # not on every frame
            return None
        self._found_at = frame.t
        spot = self._find_face(frame, last)
        if spot is None:
            return None
        x, y, width = spot
        seen = self._face_eye.look(
            frame, Box.around(x, y, 1.8 * width, frame.width, frame.height), focal)
        if seen is not None:
            return seen
        # Found, but too far or too turned to read: still says where to look for hands.
        m = width / (_FACE_WIDTH_MM / 1000)
        z = focal / m * 1000
        return FaceSeen((x, y), m, np.array([-(x - frame.width / 2) / focal * z,
                                             -(y - frame.height / 2) / focal * z, z]), t=frame.t)

    def _find_face(self, frame: Frame, last: Optional[FaceSeen]
                   ) -> Optional[Tuple[float, float, float]]:
        """(x, y, width) of the user's face: the one followed so far, or the nearest."""
        # Far away in a dim room a face can be too small for the quick scan. So
        # when that finds nobody, look closer, but not every time: it takes longer.
        self._scans += 1
        for size in (_FINDER_WIDTH, 2 * _FINDER_WIDTH) if self._scans % 3 == 0 else (_FINDER_WIDTH,):
            small = frame.small(size)
            height, width = small.shape[:2]
            if self._finder is None:
                self._finder = cv2.FaceDetectorYN.create(
                    models.path("face_detection_yunet_2023mar.onnx"), "", (width, height), 0.6)
            self._finder.setInputSize((width, height))
            faces = self._finder.detect(small)[1]
            if faces is not None:
                break
        else:
            return None
        k = frame.width / width
        spots = [((f[0] + f[2] / 2) * k, (f[1] + f[3] / 2) * k, f[2] * k) for f in faces]
        if last is not None:
            return min(spots, key=lambda s: np.hypot(s[0] - last.centre[0],
                                                     s[1] - last.centre[1]))
        return max(spots, key=lambda s: s[2])

    def close(self) -> None:
        self._pool.shutdown(wait=True)


# -- its own process -------------------------------------------------------
def run(out, index: int, width: int, height: int, fps: int, lens_degrees: float,
        eager: bool = False) -> None:
    """Send observations down the pipe ``out`` until the other end goes away.

    ``eager`` never slows down for want of a hand.
    """
    offline.enforce()
    cv2.setNumThreads(4)
    system.full_speed()
    system.apart()
    try:
        tracker = Tracker(lens_degrees)
        out.send(None)                                    # still wanted? If not, no camera
        with Camera(index, width, height, fps) as camera:
            last = 0
            while True:
                frame = camera.next(after=last)
                # At rest every third frame is enough to notice a raised hand.
                if not (eager or tracker.awake) and frame.id - last < 3 and last:
                    camera.next(after=frame.id)
                    continue
                last = frame.id
                out.send(tracker.process(frame))
                camera.adapt(calm=not tracker.awake)
    except (BrokenPipeError, EOFError, KeyboardInterrupt):
        pass
    except (CameraError, FileNotFoundError) as exc:
        try:
            out.send(str(exc))
        except (BrokenPipeError, OSError):
            pass


class Feed:
    """The app's end: starts the tracker process and hands on what it sees.

    A crash in the tracking library then costs a few seconds of tracking, not the
    app: the process is simply started again. Likewise if it goes silent.
    """

    # Seconds to wait for the first news, for more of them, and until the process has ended.
    _LOADING, _SILENT, _ENDING = 40.0, 5.0, 3.0

    def __init__(self, seen: Callable[[Observation], None], problem: Callable[[str], None],
                 index: int = 0, width: int = 1920, height: int = 1080, fps: int = 30,
                 lens_degrees: float = 72.0, eager: bool = False) -> None:
        self._seen, self._problem = seen, problem
        self._camera = (index, width, height, fps, lens_degrees, eager)
        self._stop = threading.Event()
        self._process = None
        self._thread = threading.Thread(target=self._listen, name="feed", daemon=True)

    def start(self) -> "Feed":
        self._thread.start()
        return self

    def _listen(self) -> None:
        spawn = multiprocessing.get_context("spawn")
        system.shelter()
        while not self._stop.is_set():
            here, there = spawn.Pipe(duplex=False)
            self._process = spawn.Process(target=run, args=(there, *self._camera),
                                          name="palms-tracker", daemon=True)
            self._process.start()
            there.close()
            patience = time.monotonic() + self._LOADING
            try:
                while not self._stop.is_set():
                    if time.monotonic() > patience:
                        self._process.terminate()
                        break
                    if here.poll(0.25):
                        message = here.recv()
                        patience = time.monotonic() + self._SILENT
                        if isinstance(message, str):
                            self._problem(message)
                        elif message is None:
                            patience = time.monotonic() + self._LOADING    # now the camera
                        else:
                            self._seen(message)
            except (EOFError, OSError):
                pass                                      # it ended; start it again
            here.close()
            self._ended()
            self._stop.wait(1.0)

    def _ended(self) -> None:
        """The camera process is about to end, or did. By itself it leaves the camera in order."""
        self._process.join(timeout=self._ENDING)
        if self._process.is_alive():
            self._process.terminate()
            self._process.join(timeout=1.0)
        if self._process.exitcode != 0:
            put_back(self._camera[0])

    def stop(self) -> None:
        """Ends the tracker. Closing the pipe lets it put the camera back first."""
        self._stop.set()
        self._thread.join(timeout=6.0)
