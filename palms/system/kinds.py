"""What the parts for Windows, macOS and Linux talk about: places, screens and windows."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

Rect = Tuple[int, int, int, int]            # left, top, right, bottom
Place = Tuple[int, int]
UNKNOWN_SIZE = (531.0, 299.0)               # mm: a 24-inch screen, if one reports nothing
# Some tell their shape instead: 16 to 9, or 16 to 10.
_ONLY_SHAPES = (160, 90), (160, 100), (1600, 900), (1600, 1000)


def believed(width_mm: float, height_mm: float) -> Tuple[float, float]:
    """The size that a screen reports, or a usual one if that cannot be true."""
    size = float(width_mm), float(height_mm)
    sensible = 60 <= min(size) and max(size) < 10_000 and size not in _ONLY_SHAPES
    return size if sensible else UNKNOWN_SIZE


@dataclass(frozen=True)
class Screen:
    device: str               # what the system calls it, such as \\.\DISPLAY1 or eDP-1
    name: str                 # "Laptop screen", or what it says about itself
    rect: Rect                # in the system's own pixels: those of the cursor
    work: Rect                # without the taskbar, the dock and the like
    primary: bool
    builtin: bool             # the laptop's own panel
    size_mm: Tuple[float, float]
    centre_mm: Tuple[float, float] = (0.0, 0.0)   # from the camera: right, up

    @property
    def width(self) -> int:
        return self.rect[2] - self.rect[0]

    @property
    def height(self) -> int:
        return self.rect[3] - self.rect[1]

    @property
    def has_camera(self) -> bool:
        """Whether the camera sits at its upper edge, as far as anybody knows: see
        :func:`palms.screens.place`."""
        return self.centre_mm == (0.0, -self.size_mm[1] / 2)

    def contains(self, x: float, y: float) -> bool:
        return self.rect[0] <= x < self.rect[2] and self.rect[1] <= y < self.rect[3]

    def point_mm(self, x: float, y: float) -> Tuple[float, float]:
        """A pixel on this screen, in millimetres from the camera."""
        fx = (x - self.rect[0]) / self.width - 0.5
        fy = (y - self.rect[1]) / self.height - 0.5
        return (self.centre_mm[0] + fx * self.size_mm[0],
                self.centre_mm[1] - fy * self.size_mm[1])


@dataclass(frozen=True)
class Window:
    """A window of another program."""

    handle: int
    process: int
    title: str
    box: Rect = (0, 0, 0, 0)             # where its edges are seen
    floats: bool = False                 # it always lies on top of the others: a small video, say
    active: bool = False

    @property
    def name(self) -> str:
        return self.title if len(self.title) <= 40 else self.title[:39].rstrip() + "…"


class Refused(Exception):
    """This cannot be done, and why. "{}" in it stands for the name of the window."""


def middle(box: Rect) -> Tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def fills(box: Rect, screen: Screen) -> bool:
    """Whether it covers all of a screen, taskbar and all: a video, say."""
    return box[0] <= screen.rect[0] and box[1] <= screen.rect[1] and \
        box[2] >= screen.rect[2] and box[3] >= screen.rect[3]


def fitted(place: Rect, here: Rect, there: Rect) -> Rect:
    """Where something at ``place`` in the area ``here`` belongs in the area ``there``: in
    the same part of it, and never beyond its edges."""
    out = []
    for low, high, a, b, c, d in ((place[i], place[i + 2], here[i], here[i + 2],
                                   there[i], there[i + 2]) for i in (0, 1)):
        size = min(round((high - low) * (d - c) / (b - a)), d - c)
        start = min(max(round(c + (low - a) * (d - c) / (b - a)), c), d - size)
        out.append((start, start + size))
    (left, right), (top, bottom) = out
    return left, top, right, bottom
