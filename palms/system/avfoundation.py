"""The camera on a Mac: pictures by way of OpenCV. macOS lets no program say how long a picture
is exposed, so PALMS takes them as they come."""

from __future__ import annotations

import os
from typing import Optional

import cv2

from palms.system.source import Source


def open_camera(index: int, width: int, height: int, fps: int) -> Optional[Source]:
    """The pictures of this camera, or None if it would not open."""
    os.environ["OPENCV_AVFOUNDATION_SKIP_AUTH"] = "1"     # palms.system.macos asked for that already
    cap = cv2.VideoCapture(index, cv2.CAP_AVFOUNDATION)
    if not cap.isOpened():
        cap.release()
        return None
    for what, value in ((cv2.CAP_PROP_FRAME_WIDTH, width), (cv2.CAP_PROP_FRAME_HEIGHT, height),
                        (cv2.CAP_PROP_FPS, fps)):
        cap.set(what, value)
    return Source(cap)


class Controls:
    """There is nothing to switch here."""

    def __init__(self, _index: int) -> None:
        pass

    def keep_speed(self) -> bool:
        return False

    def expose(self, _at: Optional[int]) -> bool:
        return False

    def restore(self) -> None:
        pass
