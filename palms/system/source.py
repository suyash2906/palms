"""An open camera. Whatever it sends, PALMS gets its pictures as brightness and colour (NV12)."""

from __future__ import annotations

from typing import Optional, Tuple

import cv2
import numpy as np


class Source:
    def __init__(self, cap: cv2.VideoCapture, raw: bool = False) -> None:
        """``raw``: it sends NV12 by itself, and OpenCV leaves that as it is."""
        self._cap, self._raw = cap, raw
        self._size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                      int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))

    def read(self) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        """The next picture: (h, w) brightness and (h/2, w/2, 2) colour. None if there was none."""
        ok, picture = self._cap.read()
        if not ok or picture is None or not picture.size:
            return None
        if self._raw:
            return self._as_sent(picture)
        if picture.shape[0] == 1:                         # one long row: OpenCV left it as it came
            picture = picture.reshape(self._size[1], self._size[0], -1)
        return planes(picture)

    def _as_sent(self, picture: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        width, height = self._size
        if picture.size != width * height * 3 // 2:
            raise ValueError(f"Unexpected picture format from the camera: {picture.shape}")
        flat = picture.reshape(height * 3 // 2, width)
        return flat[:height], flat[height:].reshape(height // 2, width // 2, 2)

    def close(self) -> None:
        self._cap.release()


def planes(picture: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """A picture as most cameras come out of OpenCV, BGR or grey, taken apart."""
    if picture.ndim == 2 or picture.shape[2] == 1:
        picture = cv2.cvtColor(picture, cv2.COLOR_GRAY2BGR)
    high, wide = picture.shape[0] & ~1, picture.shape[1] & ~1
    whole = cv2.cvtColor(picture[:high, :wide], cv2.COLOR_BGR2YUV_I420)
    return whole[:high], cv2.merge(list(whole[high:].reshape(2, high // 2, wide // 2)))
