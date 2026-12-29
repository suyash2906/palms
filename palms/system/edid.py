"""What a screen reports about itself: a small table of numbers called EDID."""

from __future__ import annotations

from typing import Tuple

from palms.system.kinds import UNKNOWN_SIZE, believed


def size(edid: bytes) -> Tuple[float, float]:
    """Its width and height in millimetres, or a usual one if it does not say."""
    try:
        fine = edid[66] + ((edid[68] >> 4) << 8), edid[67] + ((edid[68] & 15) << 8)
        rough = edid[21] * 10, edid[22] * 10              # it says that in centimetres
    except (IndexError, TypeError):
        return UNKNOWN_SIZE
    found = believed(*fine)
    return found if found != UNKNOWN_SIZE else believed(*rough)


def name(edid: bytes) -> str:
    """What its maker calls it, or ""."""
    for start in (54, 72, 90, 108):
        part = bytes(edid[start:start + 18])
        if len(part) == 18 and part[:5] == b"\0\0\0\xfc\0":
            return " ".join(part[5:].split(b"\n")[0].decode("latin1").split())
    return ""


def turned(size_mm: Tuple[float, float], width: int, height: int) -> Tuple[float, float]:
    """The size of a screen that shows so many pixels. It may stand on its side."""
    return size_mm if (width > height) == (size_mm[0] > size_mm[1]) else (size_mm[1], size_mm[0])
