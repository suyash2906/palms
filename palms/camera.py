"""The camera: only ever the newest frame, as brightness and colour.

A 5-megapixel frame is 7.5 MB that way (NV12: a brightness plane and a half-size
colour plane) and 15 MB as RGB. Nothing here needs the whole picture in colour, so
only the piece around a face or a hand is converted.

Frames live in memory and are dropped. Nothing in PALMS writes one to disk.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Optional, Tuple

import cv2
import numpy as np

from palms import system


class CameraError(RuntimeError):
    """The camera could not be opened, or stopped sending pictures."""


_BLACK = 16                  # as the camera writes it


@dataclass
class Frame:
    id: int
    t: float                 # time.perf_counter() when it arrived
    y: np.ndarray            # (h, w) brightness
    uv: np.ndarray           # (h/2, w/2, 2) colour
    blocked: bool = False    # the privacy shutter is on: a still, blank picture
    darker: float = 1.0      # so much darker than the camera would have made it by itself
    _tiny: Optional[np.ndarray] = None

    @property
    def width(self) -> int:
        return self.y.shape[1]

    @property
    def height(self) -> int:
        return self.y.shape[0]

    def piece(self, box: "Box", largest: int) -> np.ndarray:
        """The square ``box`` as RGB, shrunk to ``largest`` pixels if bigger."""
        x, y, s = box.x, box.y, box.side
        lum, col = self.y[y:y + s, x:x + s], self.uv[y // 2:(y + s) // 2, x // 2:(x + s) // 2]
        if s > largest:
            out = largest & ~1
            lum = cv2.resize(lum, (out, out), interpolation=cv2.INTER_AREA)
            col = cv2.resize(col, (out // 2, out // 2), interpolation=cv2.INTER_AREA)
        bright, col = _brighten(lum, col)
        if bright is not lum and s < largest:
            # Far away in dim light the grain is brightened along with the hand,
            # and there is no shrinking to average it out.
            bright = cv2.GaussianBlur(bright, (0, 0), 0.9)
        return cv2.cvtColorTwoPlane(bright, col, cv2.COLOR_YUV2RGB_NV12)

    def small(self, width: int) -> np.ndarray:
        """The whole picture as BGR, shrunk to ``width``. For finding faces."""
        width &= ~1
        height = round(self.height * width / self.width) & ~1
        lum = cv2.resize(self.y, (width, height), interpolation=cv2.INTER_LINEAR)
        col = cv2.resize(self.uv, (width // 2, height // 2), interpolation=cv2.INTER_LINEAR)
        return cv2.cvtColorTwoPlane(*_brighten(lum, col), cv2.COLOR_YUV2BGR_NV12)

    def tiny(self) -> Tuple[np.ndarray, float]:
        """(the whole picture about 640 wide as brightness and colour, its scale)."""
        k = max(1, round(self.width / 640))
        if self._tiny is None:
            size = (self.width // k, self.height // k)
            col = cv2.resize(self.uv, size, interpolation=cv2.INTER_AREA)
            self._tiny = cv2.merge([cv2.resize(self.y, size, interpolation=cv2.INTER_AREA),
                                    *cv2.split(col)])
        return self._tiny, 1.0 / k

    def brightness(self) -> float:
        """Of the whole picture on average, 0 to 255. Black is 16."""
        return float(self.y[::32, ::32].mean())

    def light(self) -> float:
        """How light it is in the room: the brightness that the camera would have chosen."""
        return min(_BLACK + (self.brightness() - _BLACK) * self.darker, 255.0)


def _brighten(lum: np.ndarray, col: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Lift a dark piece to normal brightness, as the models are used to.

    Short pictures are dark ones (see :class:`Exposure`), as are those of a dim room. The
    detail is still there, just squeezed into the bottom of the range.
    """
    mean = float(lum[::4, ::4].mean()) / 255
    gain = round(min(max(0.42 * (1 - mean) / max(mean * (1 - 0.42), 1e-3), 1.0), 12.0), 1)
    if gain < 1.3:
        return lum, col
    x = np.arange(256) / 255
    curve = (255 * gain * x / (1 + (gain - 1) * x)).astype(np.uint8)
    # Colour is dim too, but it is also the noisiest part: lift it less.
    tint = np.clip(128 + (np.arange(256) - 128.0) * min(gain, 3.0), 0, 255).astype(np.uint8)
    return cv2.LUT(lum, curve), cv2.LUT(col, tint)


@dataclass(frozen=True)
class Box:
    """A square inside the frame. Even numbers, because colour is half size."""

    x: int
    y: int
    side: int

    @staticmethod
    def around(cx: float, cy: float, side: float, width: int, height: int) -> "Box":
        """A square centred on a point, slid inwards where it leaves the frame."""
        s = int(max(64, min(side, width, height))) & ~1
        x = int(min(max(cx - s / 2, 0), width - s)) & ~1
        y = int(min(max(cy - s / 2, 0), height - s)) & ~1
        return Box(x, y, s)


# -- how long each picture is exposed --------------------------------------
class Exposure:
    """Short pictures, as long as they do not get too dark.

    By itself a webcam in a lit room takes all the time there is between two pictures, 1/30
    of a second. A hand that is thrown is a smear of 8 cm then, and cannot be read. In 1/64 of
    a second it can. Such a picture is dark, but nothing is missing from it: see :func:`_brighten`.
    These are only the numbers. The camera is told by :class:`palms.system.Controls`, where
    that is possible.
    """

    LONGEST, SHORTEST = -6, -11          # 1/64 to 1/2048 of a second: drivers count in powers of 2
    # Brightness, 0 to 255: too dark to read a hand, light enough for the next shorter ones, too
    # bright. And what the camera's own pictures have if it did not run out of light.
    DARK, DIM, BRIGHT, ENOUGH = 32.0, 45.0, 150.0, 100.0
    SETTLED = 0.6                        # seconds until a change can be seen
    AGAIN, RARELY = 20.0, 600.0          # and until short ones are tried again, at first and at last
    # Measured on a laptop's camera: 1/64 of a second is so much darker than what it makes of the
    # same light by itself, and each shorter step so much more.
    DARKER, STEP = 4.7, 1.6

    def __init__(self) -> None:
        self.at: Optional[int] = self.LONGEST             # None: as the camera sees fit
        self._changed: Optional[float] = None
        self._wait = self.AGAIN

    @property
    def darker(self) -> float:
        return 1.0 if self.at is None else self.DARKER * self.STEP ** (self.LONGEST - self.at)

    def see(self, bright: float, t: float, calm: bool) -> bool:
        """``bright``: the newest picture. ``calm``: no hand is in use, so one may well be lost.
        True if ``at`` is another one now."""
        if self._changed is None:
            self._changed = t
        was, since = self.at, t - self._changed
        if since < self.SETTLED:
            return False
        if self.at is None:
            # The camera makes every room look the same. Only a short picture tells more.
            if calm and bright > self.ENOUGH and since > self._wait:
                self.at, self._wait = self.LONGEST, min(2 * self._wait, self.RARELY)
        elif bright > self.BRIGHT:
            self.at = max(self.at - 1, self.SHORTEST)
        elif self.at < self.LONGEST:
            self.at += int(bright < self.DIM)
        elif bright < self.DARK:
            self.at = None
        elif since > self.AGAIN:
            self._wait = self.AGAIN                       # these are fine here
        if self.at == was:
            return False
        self._changed = t
        return True


def put_back(index: int) -> None:
    """Leaves the camera as other programs expect it, after its process was ended by force."""
    system.Controls(index).restore()


class Camera:
    """Reads on its own thread and keeps the newest frame only.

    A tracker that is briefly slow then skips frames instead of falling behind,
    which is what keeps the cursor close to the hand.
    """

    def __init__(self, index: int = 0, width: int = 1920, height: int = 1080,
                 fps: int = 30) -> None:
        self.wanted = (index, width, height, fps)
        self._source = None
        self._frame: Optional[Frame] = None
        self._news = threading.Condition()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._error = ""
        self._controls: Optional[system.Controls] = None
        self._exposure: Optional[Exposure] = None

    def open(self) -> "Camera":
        index, width, height, fps = self.wanted
        self._source = system.open_camera(index, width, height, fps)
        if self._source is None:
            raise CameraError(f"The camera would not open. {system.NO_CAMERA}")
        self._controls = system.Controls(index)
        self._controls.keep_speed()
        self._exposure = Exposure()
        if not self._controls.expose(self._exposure.at):
            self._exposure = None                         # this camera only does it by itself
        self._thread = threading.Thread(target=self._read, name="camera", daemon=True)
        self._thread.start()
        return self

    def _read(self) -> None:
        n, misses, last_look, same = 0, 0, b"", 0
        while not self._stop.is_set():
            try:
                picture = self._source.read()
            except (ValueError, cv2.error) as problem:
                self._fail(f"PALMS cannot read what the camera sends. {problem}")
                return
            t = time.perf_counter()
            if picture is None:
                misses += 1
                if misses > 30:
                    self._fail("The camera stopped sending pictures.")
                    return
                time.sleep(0.01)
                continue
            misses = 0
            n, (y, uv) = n + 1, picture
            # A real picture is never twice the same, if only for the grain.
            # Behind a laptop's privacy shutter it always is.
            look = y[::31, ::17].tobytes()
            same = same + 1 if look == last_look else 0
            last_look = look
            exposure = self._exposure
            frame = Frame(n, t, y, uv, same >= 10, exposure.darker if exposure else 1.0)
            with self._news:
                self._frame = frame
                self._news.notify_all()

    def _fail(self, message: str) -> None:
        with self._news:
            self._error = message
            self._news.notify_all()

    def next(self, after: int = 0, timeout: float = 2.0) -> Frame:
        """The newest frame, waiting if it is not newer than number ``after``."""
        with self._news:
            self._news.wait_for(
                lambda: self._error or (self._frame and self._frame.id > after), timeout)
            if self._frame and self._frame.id > after:
                return self._frame
            raise CameraError(self._error or "No picture from the camera.")

    def adapt(self, calm: bool) -> None:
        """Expose the pictures for as long as the light asks for. Ask this after each of them.
        ``calm``: no hand is in use."""
        frame, exposure = self._frame, self._exposure
        if exposure and frame and exposure.see(frame.brightness(), frame.t, calm):
            self._controls.expose(exposure.at)

    def close(self) -> None:
        if self._controls:
            self._controls.restore()
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        if self._source:
            self._source.close()

    def __enter__(self) -> "Camera":
        return self.open()

    def __exit__(self, *_exc) -> None:
        self.close()
