"""Drawn hands: what every gesture looks like. The practice shows them, and the gesture sheet
is made of them. And the logo. After a change:

    python -m palms.pictures      draws gestures.png, palms.ico and palms.png again
"""

from __future__ import annotations

import math
import struct
from typing import Dict, Optional, Sequence, Tuple

import numpy as np
from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPolygonF, QRadialGradient)

from palms import system

SKIN, BRIGHT, LINE, ARROW = (QColor(c) for c in ("#8fa9b5", "#35d6ff", "#0a1116", "#ffb347"))
# The 21 points of a hand: x y from 0 to 99, as its owner sees it in a mirror. A made-up one.
_HANDS = {
    "open": "52 99 41 86 30 73 20 62 11 53 43 54 40 33 38 20 36 10 54 52 54 28 55 12 55 "
            "0 64 55 68 33 71 18 73 7 73 62 80 46 84 36 88 26",
    "point": "56 99 41 85 25 70 27 46 46 41 36 49 31 26 27 12 25 0 49 45 46 24 47 42 49 "
             "55 62 47 60 29 61 45 62 58 74 54 74 40 74 52 74 63",
    "two": "55 99 42 86 29 72 35 52 55 50 39 54 33 34 29 21 26 11 50 51 49 27 48 12 47 "
           "0 62 53 61 37 61 51 62 63 72 60 73 47 72 58 72 68",
    "pinch": "61 99 49 88 36 77 22 59 20 41 48 55 37 37 30 35 25 38 57 51 52 26 46 11 41 "
             "0 67 53 66 29 63 14 59 2 77 58 79 39 79 28 78 17",
    "middle": "60 99 47 88 34 76 21 56 23 34 46 54 42 32 38 19 34 9 55 49 44 28 34 26 28 "
              "30 66 51 63 26 58 11 53 0 76 56 78 36 77 25 75 14",
    "ring": "56 99 44 88 32 77 27 61 37 45 43 56 39 35 35 23 32 13 52 52 48 27 44 11 39 "
            "0 62 53 54 35 47 35 42 41 72 58 72 40 70 31 67 24",
    "thumb": "90 78 75 61 59 45 53 24 50 0 30 53 16 52 33 54 44 56 25 69 9 67 29 68 42 "
             "70 28 84 14 82 32 82 45 84 36 99 24 96 38 96 49 97",
    "fist": "56 99 36 79 17 59 21 28 50 22 31 34 28 8 29 26 31 42 48 29 47 0 48 22 49 "
            "40 66 33 65 7 66 28 66 45 81 42 82 22 82 37 82 52",
}
# The fingers that matter, from the thumb, 0, to the little one, 4.
_FINGERS: Dict[str, Tuple[int, ...]] = {
    "open": (0, 1, 2, 3, 4), "point": (1,), "two": (1, 2), "pinch": (0, 1), "middle": (0, 2),
    "ring": (0, 3), "thumb": (0,), "fist": (0, 1, 2, 3, 4)}
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10),
         (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (0, 17),
         (17, 18), (18, 19), (19, 20)]


def points(shape: str) -> np.ndarray:
    """The joints of a drawn hand: (21, 2), from 0 to 99."""
    return np.array(_HANDS[shape].split(), float).reshape(-1, 2)


def hand(p: QPainter, shape: str, x: float, y: float, size: float, left: bool = False,
         turn: float = 0.0, share: float = 1.0, lit: Optional[Tuple[int, ...]] = None) -> None:
    """A hand of this height, its middle at (x, y). The right one, or the ``left`` one.
    ``turn``: so many degrees clockwise. ``share``: how clearly it is seen. ``lit``: the fingers
    that matter, if they are not those of :data:`_FINGERS`."""
    lit = _FINGERS[shape] if lit is None else lit
    at = points(shape) - 49.5
    away = at[0] - at[[5, 9, 13, 17]].mean(0)             # where the arm goes
    arm = at[0] + 26 * away / np.linalg.norm(away)
    p.save()
    p.setOpacity(p.opacity() * share)
    p.translate(x, y)
    p.rotate(turn)
    p.scale(-size / 99 if left else size / 99, size / 99)
    middle = (at[0] + at[1] + at[5] + at[17]) / 4
    wrist = QPainterPath(QPointF(*(0.6 * at[0] + 0.4 * middle)))
    wrist.lineTo(QPointF(*arm))
    palm = QPainterPath()
    palm.addPolygon(QPolygonF([QPointF(*at[i]) for i in (0, 1, 5, 9, 13, 17, 0)]))
    fingers = []
    # The fingers that matter lie on top, the thumb above all.
    for finger in sorted((4, 3, 2, 1, 0), key=lambda f: (f == 0, f in lit, -f)):
        way = QPainterPath(QPointF(*at[4 * finger + 1]))
        for i in range(4 * finger + 2, 4 * finger + 5):
            way.lineTo(QPointF(*at[i]))
        fingers.append((way, 12.5 if finger else 14.0, finger in lit))
    for way, wide, bright in [(wrist, 25, False), (palm, 13, False), *fingers]:
        for colour, more in ((LINE, 4.0), (BRIGHT if bright else SKIN, 0.0)):
            p.setPen(QPen(colour, wide + more, Qt.SolidLine,
                          Qt.FlatCap if way is wrist else Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(colour if way is palm else Qt.NoBrush)
            p.drawPath(way)
    p.restore()


def arrow(p: QPainter, *way: Tuple[float, float], wide: float = 5.0, both: bool = False) -> None:
    """Along these points: two, or three for a bent one. ``both``: a tip at either end."""
    points = [QPointF(*at) for at in way]
    path = QPainterPath(points[0])
    path.quadTo(points[1], points[2]) if len(points) > 2 else path.lineTo(points[1])
    p.save()
    p.setBrush(Qt.NoBrush)
    ends = [(points[-1], points[-2])] + ([(points[0], points[1])] if both else [])
    for colour, more in ((LINE, 0.8 * wide), (ARROW, 0.0)):
        p.setPen(QPen(colour, wide + more, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        for tip, before in ends:
            back = math.atan2(before.y() - tip.y(), before.x() - tip.x())
            p.drawPolyline(QPolygonF([QPointF(tip.x() + 3.2 * wide * math.cos(back + side),
                                              tip.y() + 3.2 * wide * math.sin(back + side))
                                      if side else tip for side in (-0.7, 0, 0.7)]))
    p.restore()


def _words(p: QPainter, text: str, x: float, y: float, size: float) -> None:
    font = QFont(system.FONT)
    font.setPixelSize(max(int(size), 1))
    font.setWeight(QFont.Bold)
    p.setFont(font)
    p.setPen(ARROW)
    p.drawText(QRectF(x - 60, y - size, 120, 2 * size), Qt.AlignCenter, text)


def gesture(p: QPainter, name: str, box: QRectF) -> None:
    """One of :data:`GESTURES`, drawn as large as fits into ``box``."""
    p.save()
    side = min(box.width() / 160, box.height() / 100)     # the drawings are 160 x 100
    p.translate(box.center().x() - 80 * side, box.center().y() - 50 * side)
    p.scale(side, side)
    p.setRenderHint(QPainter.Antialiasing)
    _DRAWN[name](p)
    p.restore()


def _all(*parts):
    def draw(p: QPainter) -> None:
        for part, *how in parts:
            more = how.pop() if how and isinstance(how[-1], dict) else {}
            part(p, *how, **more)
    return draw


# People do what they see here, not what the words next to it say. So all of a gesture has to be
# in its picture: hands opened and closed for a catch, as long as this one showed no throw.
_THEN = arrow, (78, 60), (94, 60), {"wide": 4.0}
_DRAWN = {
    "wake": _all((hand, "open", 80, 50, 78)),
    "point": _all((hand, "point", 56, 54, 76), (arrow, (104, 34), (146, 34), {"both": True})),
    "click": _all((hand, "pinch", 80, 50, 76)),
    "double": _all((hand, "pinch", 66, 50, 76), (_words, "2 x", 128, 50, 26)),
    # Which finger it is can only be seen while the hand is open.
    "right": _all((hand, "open", 38, 52, 66, {"lit": (0, 2)}), _THEN, (hand, "middle", 128, 52, 66)),
    "middle": _all((hand, "open", 38, 52, 66, {"lit": (0, 3)}), _THEN, (hand, "ring", 128, 52, 66)),
    "drag": _all((hand, "pinch", 42, 50, 62, {"share": 0.45}), (hand, "pinch", 122, 50, 62),
                 (arrow, (68, 80), (96, 80))),
    "scroll": _all((hand, "two", 62, 54, 72), (arrow, (124, 20), (124, 80), {"both": True})),
    "carry": _all((hand, "fist", 34, 66, 44), (arrow, (60, 56), (74, 28), (92, 30)),
                  (hand, "open", 124, 40, 56)),
    "throw": _all((hand, "fist", 32, 54, 44), (arrow, (56, 42), (80, 20), (104, 36)),
                  (hand, "open", 132, 56, 54, {"turn": 24})),
    "catch": _all((hand, "fist", 16, 62, 32), (arrow, (29, 45), (42, 24), (56, 30), {"wide": 3.6}),
                  (hand, "open", 74, 56, 42, {"turn": 18}),
                  (arrow, (104, 62), (121, 62), {"wide": 3.6}), (hand, "fist", 143, 62, 32)),
    "larger": _all((hand, "fist", 52, 54, 40, {"left": True}), (hand, "fist", 108, 54, 40),
                   (arrow, (26, 54), (6, 54)), (arrow, (134, 54), (154, 54))),
    "away": _all((hand, "fist", 28, 54, 40, {"left": True}), (hand, "fist", 132, 54, 40),
                 (arrow, (52, 54), (72, 54)), (arrow, (108, 54), (88, 54))),
    "swipe": _all((hand, "open", 34, 54, 62, {"share": 0.45}), (hand, "open", 124, 54, 62),
                  (arrow, (62, 24), (80, 12), (98, 24))),
    "all windows": _all((hand, "open", 62, 60, 70), (arrow, (124, 80), (124, 20))),
    "bigger": _all((hand, "pinch", 54, 52, 50, {"left": True}), (hand, "pinch", 106, 52, 50),
                   (arrow, (24, 52), (6, 52)), (arrow, (136, 52), (154, 52))),
    "smaller": _all((hand, "pinch", 28, 52, 50, {"left": True}), (hand, "pinch", 132, 52, 50),
                    (arrow, (60, 52), (74, 52)), (arrow, (100, 52), (86, 52))),
    "play": _all((hand, "thumb", 42, 52, 66), _THEN, (hand, "open", 128, 52, 62)),
    "quieter": _all((hand, "thumb", 80, 56, 66, {"turn": -38}),
                    (arrow, (90, 12), (56, 4), (34, 30))),
    "volume": _all((hand, "thumb", 80, 56, 66, {"turn": 38}),
                   (arrow, (70, 12), (104, 4), (126, 30))),
    "track": _all((hand, "thumb", 50, 54, 64), (arrow, (92, 40), (120, 26), (148, 40)),
                  (_words, "quick", 120, 68, 15)),
    "previous": _all((hand, "thumb", 110, 54, 64), (arrow, (68, 40), (40, 26), (12, 40)),
                     (_words, "quick", 40, 68, 15)),
    "back": _all((hand, "open", 124, 40, 52, {"share": 0.5}), (arrow, (92, 58), (76, 74), (62, 78)),
                 (hand, "open", 32, 60, 52)),
    "lower": _all((hand, "open", 62, 38, 62, {"share": 0.6}), (arrow, (122, 20), (122, 82))),
}
GESTURES: Sequence[str] = tuple(_DRAWN)


# -- the gesture sheet ------------------------------------------------------
_SHEET = [
    ("Start and stop", "#e7f6fb", [
        ("wake", "Start", "Hold up an open hand and face a screen"),
        ("back", "Bring your arm back", "With an open hand the cursor stays"),
        ("lower", "Stop", "Lower your hand")]),
    ("Zoom, music and volume", "#fdf3e3", [
        ("bigger", "Zoom", "Pinch with both hands, pull apart or push together"),
        ("play", "Play or pause", "Thumbs-up, then open your hand"),
        ("volume", "Volume", "Thumbs-up, lean it right or left and hold it"),
        ("track", "Next or previous", "Thumbs-up, flick it aside and back")]),
    ("Mouse", "#eef3f5", [
        ("point", "Cursor", "One finger up. It is on the screen you look at"),
        ("click", "Click", "Thumb and first finger touch briefly"),
        ("double", "Double-click", "The same twice, quickly"),
        ("drag", "Drag", "Keep them together and move"),
        ("right", "Right-click", "From an open hand: thumb and middle finger, briefly"),
        ("middle", "Middle-click", "From an open hand: thumb and ring finger, briefly"),
        ("scroll", "Scroll", "Two fingers up, move up or down")]),
    ("Windows", "#e9f5ec", [
        ("throw", "Close it", "Open hand, fist. Throw it aside and open on the way"),
        ("catch", "Keep it after all", "A fist at once, before your hand comes back"),
        ("carry", "To the other screen", "Open hand, fist, look over there, open"),
        ("larger", "Make it large", "Open hands, two fists, pull them apart"),
        ("away", "Put it away", "Open hands wide apart, two fists, push together"),
        ("swipe", "The app before", "Sweep an open hand aside"),
        ("all windows", "All windows", "Sweep an open hand up. Again: back")]),
]


def sheet() -> QImage:
    """All gestures on one page. It lies in the project as gestures.png."""
    wide, high, room = 300, 372, 26                       # of a card, and around it
    rows = [_SHEET[:2], _SHEET[2:3], _SHEET[3:]]
    picture = QImage(7 * wide + 2 * room, len(rows) * (high + 78) + 190, QImage.Format_RGB32)
    picture.fill(QColor("white"))
    p = QPainter(picture)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)

    def say(box: QRectF, text: str, size: int, colour: str, bold=False, flags=Qt.AlignHCenter) -> None:
        font = QFont(system.FONT)
        font.setPixelSize(size)
        font.setWeight(QFont.DemiBold if bold else QFont.Normal)
        p.setFont(font)
        p.setPen(QColor(colour))
        p.drawText(box, int(flags | Qt.AlignTop) | Qt.TextWordWrap, text)

    say(QRectF(room, 22, 700, 90), "PALMS", 64, "#0c2733", True, Qt.AlignLeft)
    say(QRectF(room + 270, 30, picture.width() - 2 * room - 270, 90),
        "Either hand works. Hold it up beside your chest or face, with the fingers up, and face a "
        "screen.\nPause, with the camera off: Ctrl + Alt + P (Mac: Control + Option + P), or a click "
        "on the icon by the clock. The same again goes on.", 29, "#3c5059", False, Qt.AlignLeft)
    y = 138
    for row in rows:
        x = room
        for title, colour, cards in row:
            area = QRectF(x + 5, y, len(cards) * wide - 10, high + 56)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(colour))
            p.drawRoundedRect(area, 18, 18)
            say(QRectF(x + 26, y + 10, area.width(), 44), title, 29, "#51707d", True, Qt.AlignLeft)
            for name, does, how in cards:
                gesture(p, name, QRectF(x + 16, y + 56, wide - 32, 186))
                say(QRectF(x + 8, y + 252, wide - 16, 44), does, 30, "#0c2733", True)
                say(QRectF(x + 20, y + 294, wide - 40, 130), how, 25, "#3c5059")
                x += wide
        y += high + 78
    p.end()
    return picture


# -- the logo ---------------------------------------------------------------
SIZES = 16, 20, 24, 32, 40, 48, 64, 128, 256              # that Windows asks for, in pixels


def logo(size: int) -> QImage:
    """An open hand with a light in its palm, on a dark tile."""
    picture = QImage(size, size, QImage.Format_ARGB32)
    picture.fill(Qt.transparent)
    p, small = QPainter(picture), size < 40
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 100, size / 100)                       # it is drawn on 100 x 100
    p.setPen(Qt.NoPen)
    p.setBrush(_from_to((0, "#12303d"), (100, "#050b10")))
    p.drawRoundedRect(QRectF(0, 0, 100, 100), 22, 22)
    at, one = QPointF(54.5, 66.5), 1.0                    # the light, and how much a hundredth is
    if small:                                             # a larger hand, and the light sharp
        p.translate(-6, -6)
        p.scale(1.12, 1.12)
        at, one = QPointF(round(0.55 * size), round(0.685 * size)), size / 100
    skin = QBrush(_from_to((14, "#a6f0ff"), (55, "#35d6ff"), (88, "#12a3d6")))
    p.setPen(QPen(skin, 10.5, Qt.SolidLine, Qt.RoundCap))
    for a, b in (((40.4, 61), (33, 26)), ((50.8, 60), (49.5, 18.5)), ((61.2, 60), (66.5, 23.5)),
                 ((69.2, 66.5), (81.5, 35.5)), ((45.5, 78.5), (19.5, 55.5))):
        p.drawLine(QPointF(*a), QPointF(*b))
    p.setBrush(skin)
    p.setPen(QPen(skin, 8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPolygon(QPolygonF([QPointF(*c) for c in (
        (40.5, 56), (50, 53.5), (61, 55), (70.5, 62), (68, 74), (61, 82), (48, 82), (40.5, 73))]))
    if small:
        p.resetTransform()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#06222e"))
    round_ = max(10.6 * one, 1.9) if small else 13.6
    p.drawEllipse(at, round_, round_)
    if small:
        p.setBrush(QColor("white"))
        p.drawEllipse(at, max(5.6 * one, 1.05), max(5.6 * one, 1.05))
    else:
        shine = QRadialGradient(at, 8.6)
        for where, colour in ((0.55, "#ffffff"), (0.80, "#96ecff"), (1.0, "#5a35d6ff")):
            shine.setColorAt(where, QColor(colour))
        p.setBrush(shine)
        p.drawEllipse(at, 8.6, 8.6)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#8feaff"), 1.4))
        p.drawEllipse(at, 11.0, 11.0)
    p.end()
    return picture


def _from_to(*colours: Tuple[float, str]) -> QLinearGradient:
    """From the top down: (how far down, which colour)."""
    first, last = colours[0][0], colours[-1][0]
    out = QLinearGradient(0, first, 0, last)
    for y, colour in colours:
        out.setColorAt((y - first) / (last - first), QColor(colour))
    return out


def icon() -> bytes:
    """The logo in all :data:`SIZES`, as a file for Windows: palms.ico."""
    files = []
    for size in SIZES:
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        logo(size).save(buffer, "PNG")
        files.append(bytes(buffer.data()))
    head, at = struct.pack("<3H", 0, 1, len(files)), 6 + 16 * len(files)
    for size, data in zip(SIZES, files):                  # 256 is written as 0
        head += struct.pack("<4B2H2I", size % 256, size % 256, 0, 0, 1, 32, len(data), at)
        at += len(data)
    return head + b"".join(files)


if __name__ == "__main__":
    from pathlib import Path

    from PySide6.QtGui import QGuiApplication

    app, folder = QGuiApplication([]), Path(__file__).resolve().parents[1]
    sheet().save(str(folder / "gestures.png"))
    (folder / "palms.ico").write_bytes(icon())
    logo(512).save(str(folder / "palms.png"))
