"""The camera on Linux: pictures by way of OpenCV, and the switches of its driver (V4L2)."""

from __future__ import annotations

import os
import struct
from pathlib import Path
from typing import List, Optional

import cv2

from palms.system.source import Source


def cameras() -> List[str]:
    """Those that send pictures. One camera can have several files: the others say how it is."""
    found = []
    for folder in Path("/sys/class/video4linux").glob("video*"):
        try:
            if int((folder / "index").read_text()) == 0:
                found.append((int(folder.name[5:]), f"/dev/{folder.name}"))
        except (OSError, ValueError):
            continue
    return [file for _, file in sorted(found)]


def open_camera(index: int, width: int, height: int, fps: int) -> Optional[Source]:
    """The pictures of this camera, or None if it would not open."""
    known = cameras()
    if index >= len(known):
        return None
    cap = cv2.VideoCapture(known[index], cv2.CAP_V4L2)
    if not cap.isOpened():
        cap.release()
        return None
    # One by one, and in this order: only compressed ones are quick enough when they are large.
    for what, value in ((cv2.CAP_PROP_FOURCC, cv2.VideoWriter.fourcc(*"MJPG")),
                        (cv2.CAP_PROP_FRAME_WIDTH, width), (cv2.CAP_PROP_FRAME_HEIGHT, height),
                        (cv2.CAP_PROP_FPS, fps)):
        cap.set(what, value)
    return Source(cap)


_ASK, _SET = 0xC0445624, 0xC008561C       # VIDIOC_QUERYCTRL, VIDIOC_S_CTRL
_WHO, _EXPOSURE, _SLOWER = 0x009A0901, 0x009A0902, 0x009A0903
_BY_HAND, _AUTO = 1, (3, 0)               # who decides about the exposure; cameras have one of two
_OFF = 0x1                                # this switch does nothing here


class Controls:
    """What the camera's driver can be told, while PALMS runs.

    Besides the time for each picture that is one more switch: in a dim room a webcam takes
    10 pictures a second instead of 30, to make them brighter for a video call.
    """

    def __init__(self, index: int) -> None:
        known = cameras()
        try:
            self._file = os.open(known[index], os.O_RDWR | os.O_NONBLOCK)
        except (OSError, IndexError):
            self._file = -1                               # no such camera: leave it be
        # The driver's defaults, not what was set: after a crash that would be PALMS' own setting.
        self._usual = {what: self._range(what) for what in (_WHO, _EXPOSURE, _SLOWER)}

    def _range(self, what: int) -> Optional[tuple]:
        """The least it can be, the most, and what it usually is. None if it has no such switch."""
        import fcntl

        try:
            told = fcntl.ioctl(self._file, _ASK, struct.pack("II32siiiiI2I", what, 0, b"",
                                                             0, 0, 0, 0, 0, 0, 0))
        except (OSError, ValueError):
            return None
        _, _, _, low, high, _, usual, flags, *_ = struct.unpack("II32siiiiI2I", told)
        return None if flags & _OFF else (low, high, usual)

    def _set(self, what: int, value: int) -> bool:
        import fcntl

        if self._usual[what] is None:
            return False
        try:
            fcntl.ioctl(self._file, _SET, struct.pack("Ii", what, value))
            return True
        except OSError:
            return False

    def keep_speed(self) -> bool:
        return self._set(_SLOWER, 0)

    def expose(self, at: Optional[int]) -> bool:
        """For 2 to the power of ``at`` seconds, or as the camera sees fit. False if it cannot."""
        if at is None:
            return any(self._set(_WHO, how) for how in _AUTO)
        if self._usual[_EXPOSURE] is None or not self._set(_WHO, _BY_HAND):
            return False
        low, high, _ = self._usual[_EXPOSURE]             # it counts in 10000ths of a second
        return self._set(_EXPOSURE, min(max(round(2.0 ** at * 10000), low), high))

    def restore(self) -> None:
        """As every other program expects it to be."""
        self.expose(None)
        if self._usual[_SLOWER]:
            self._set(_SLOWER, self._usual[_SLOWER][2])
