"""The display: what PALMS sees and does, drawn over everything else on the screens.

A ring marks the cursor, and shows what the fingers do. The screen that its owner looks at
glows at its edges. A window in the hand becomes a small live picture that goes along with
the hand, and flies off when it is thrown. A panel shows messages and the volume. All of it
is as large as it has to be from where its owner stands, and gone when nobody uses PALMS.

These windows only show something: clicks go through them, they are never the active one,
and :mod:`palms.windows` does not take them for something to grab.
"""

from __future__ import annotations

import math
import time
import traceback
from functools import lru_cache
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF)
from PySide6.QtWidgets import QWidget

from palms import system
from palms.system.kinds import Place, Rect, Screen, middle
from palms.view import InHand, Note, View

INK, SOFT, GLOW, WARN, DARK = (QColor(c) for c in
                               ("#e8f6fb", "#7f9aa6", "#35d6ff", "#ffb347", "#05090d"))


def unit(screen: Screen, metres: float) -> float:
    """Everything is drawn in these: pixels that look equally large from everywhere, a
    thousandth of the distance. Print is easy to read from 6 of them on."""
    return min(max(metres, 0.6), 2.5) * screen.width / max(screen.size_mm[0], 1.0)


def _clear(colour: QColor, share: float) -> QColor:
    """The same colour, seen through."""
    out = QColor(colour)
    out.setAlphaF(min(max(share, 0.0), 1.0))
    return out


def _near(value: float, goal: float, seconds: float, dt: float) -> float:
    """``value``, on its way to ``goal``. After so many seconds two thirds are done."""
    return value + (goal - value) * (1 - math.exp(-dt / seconds))


def draw(p: QPainter, name: str, size: float, colour: QColor) -> None:
    """One of the signs of :class:`palms.view.Note`, in a square of this size at the origin."""
    p.save()
    p.scale(size / 24, size / 24)
    p.setPen(Qt.NoPen)
    p.setBrush(colour)
    if name == "previous":                                # the other way round
        p.translate(24, 0)
        p.scale(-1, 1)
        name = "next"
    if name == "play":
        _shape(p, (2, 4), (2, 20), (13, 12))
        p.drawRect(QRectF(15, 5, 2.6, 14))
        p.drawRect(QRectF(19.6, 5, 2.6, 14))
    elif name == "pause":
        p.drawRect(QRectF(6, 4, 4, 16))
        p.drawRect(QRectF(14, 4, 4, 16))
    elif name == "next":
        _shape(p, (2, 5), (2, 19), (11, 12))
        _shape(p, (11, 5), (11, 19), (20, 12))
        p.drawRect(QRectF(20, 5, 2.4, 14))
    elif name == "hand":
        _shape(p, (7.6, 12.2), (18.2, 12.2), (17.6, 18.4), (14.8, 21.4), (10.4, 21.4), (7.0, 17.2))
        p.setPen(QPen(colour, 2.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for a, b in (((8.9, 13), (8.1, 4.8)), ((12.1, 12), (12.1, 3.2)), ((15.2, 12), (16.0, 4.4)),
                     ((17.7, 14), (19.5, 7.6)), ((8.2, 18), (3.6, 12.6))):
            p.drawLine(QPointF(*a), QPointF(*b))
    else:
        p.drawEllipse(QRectF(1, 1, 22, 22))
        p.setBrush(DARK)
        p.drawRoundedRect(QRectF(10.6, 5.4, 2.8, 8.4), 1.4, 1.4)
        p.drawEllipse(QRectF(10.4, 15.8, 3.2, 3.2))
    p.restore()


def _shape(p: QPainter, *corners: Tuple[float, float]) -> None:
    p.drawPolygon(QPolygonF([QPointF(*c) for c in corners]))


class _Layer(QWidget):
    """A window that only shows something, and fades in and out."""

    def __init__(self) -> None:
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                         Qt.NoDropShadowWindowHint | Qt.WindowDoesNotAcceptFocus |
                         Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("PALMS display")
        self.seen, self.u = 0.0, 5.0                      # how visible it is; its unit
        self.box: Optional[QRect] = None                  # where it lies, if that is always there
        self.risen = False                                # it just got on top of the others
        system.float_above(self)
        self.winId()                                      # so that the system has it ready

    def fade(self, goal: float, seconds: float, dt: float) -> None:
        """Get nearer to being ``goal`` visible, between 0 and 1."""
        seen = _near(self.seen, goal, seconds, dt)
        if abs(seen - goal) < 0.02:
            seen = goal
        if seen != self.seen:
            self.seen = seen
            self.setWindowOpacity(seen)
        if seen and not self.isVisible():
            if self.box:                                  # a Mac forgets that before it is shown
                self.setGeometry(self.box)
            self.show()
            self.raise_()
            self.risen = True
        elif not seen and self.isVisible():
            self.hide()

    def begin(self) -> QPainter:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing |
                         QPainter.SmoothPixmapTransform)
        return p

    def lines(self, p: QPainter, *lines: Tuple[float, QPainterPath],
              colour: QColor = GLOW, share: float = 1.0) -> None:
        """Bright lines (each its width, and the way it goes) within dark ones, so that they
        show on anything."""
        for ink, more in ((_clear(DARK, 0.5 * share), 0.8), (_clear(colour, share), 0.0)):
            whole = QPainterPath()                        # see-through ink: nothing gets it twice
            for wide, way in lines:
                pen = QPen(ink, (wide + more) * self.u, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
                whole = whole.united(QPainterPathStroker(pen).createStroke(way))
            p.fillPath(whole, ink)

    def font_of(self, size: float) -> QFont:
        font = QFont(system.FONT)
        font.setPixelSize(max(round(size * self.u), 9))
        font.setWeight(QFont.DemiBold)
        return font


@lru_cache(maxsize=4)
def _lit_edges(wide: int, high: int, u: float) -> QImage:
    """A picture that is bright at its edges and see-through in the middle."""
    y, x = np.ogrid[:high, :wide]
    edge = np.minimum(np.minimum(x, wide - 1 - x), np.minimum(y, high - 1 - y)).astype(np.float32) / u
    share = 0.42 * np.exp(-edge / 3) + 0.55 * np.exp(-(edge / 0.7) ** 2)
    # A little noise: without it, such faint light shows steps.
    share += (np.random.default_rng(0).random(share.shape, np.float32) - 0.5) / 255
    share = np.where(edge > 18, 0, share.clip(0, 1))
    dots = np.empty((high, wide, 4), np.uint8)
    for i, part in enumerate((GLOW.blue(), GLOW.green(), GLOW.red(), 255)):
        dots[..., i] = np.round(share * part)
    return QImage(dots.data, wide, high, 4 * wide, QImage.Format_ARGB32_Premultiplied).copy()


class _Glow(_Layer):
    """The edges of a screen."""

    def __init__(self, screen: Screen) -> None:
        super().__init__()
        left, top, right, bottom = screen.rect
        # One pixel less than the screen: the system can take a window as large as that for a
        # film or a game, and hold back its messages.
        self.box = QRect(left, top, right - left - 1, bottom - top)
        self.setGeometry(self.box)
        self._picture = _lit_edges(self.width(), self.height(), round(unit(screen, 2.0), 1))

    def paintEvent(self, _event) -> None:
        self.begin().drawImage(0, 0, self._picture)


class _Ring(_Layer):
    """Marks the cursor. What the fingers do shows on it like on the buttons of a mouse."""

    AROUND, ROOM = 5.0, 2.4                               # its radius, and space around it in those
    PULSE = 0.35                                          # seconds that a click shows

    def __init__(self) -> None:
        super().__init__()
        self._shows = ("", "", 0.0)
        self._clicked = float("-inf")

    def follow(self, place: Place, ring: str, button: str, clicked: float, now: float) -> None:
        if clicked > self._clicked:
            self._clicked = clicked
        pulse = min(max((now - self._clicked) / self.PULSE, 0.0), 1.0)
        shows = ring, button, pulse
        side = 2 * round(self.AROUND * self.ROOM * self.u)
        if side != self.width():
            self.resize(side, side)
        if shows != self._shows:
            self._shows = shows
            self.update()
        self.move(place[0] - side // 2, place[1] - side // 2)

    def paintEvent(self, _event) -> None:
        (ring, button, pulse), p = self._shows, self.begin()
        p.translate(self.width() / 2, self.height() / 2)
        r = self.AROUND * self.u * (0.72 if button else 1.0)
        box = QRectF(-r, -r, 2 * r, 2 * r)
        if ring == "hold":
            p.setPen(Qt.NoPen)
            p.setBrush(_clear(GLOW, 0.3))
            p.drawEllipse(box)
            p.setBrush(Qt.NoBrush)
        marks = [(0.7, self._circle(r))]
        if button:                                        # the left half, the right one, or the top
            start, length = {"left": (100, 160), "right": (-80, 160), "middle": (65, 50)}[button]
            half = QPainterPath()
            half.arcMoveTo(box, start)
            half.arcTo(box, start, length)
            marks.append((1.9, half))
        if ring in ("scroll", "zoom"):
            for way in ((0, 1), (0, -1)) if ring == "scroll" else ((1, 0), (-1, 0)):
                marks.append((0.9, self._arrow(r, *way)))
        self.lines(p, *marks, share=0.5 if ring == "rest" else 1.0)
        if pulse < 1:
            self.lines(p, (1.2 * (1 - pulse) + 0.2, self._circle(r * (1 + 1.3 * pulse))),
                       share=(1 - pulse) ** 0.7)

    @staticmethod
    def _circle(r: float) -> QPainterPath:
        way = QPainterPath()
        way.addEllipse(QPointF(0, 0), r, r)
        return way

    @staticmethod
    def _arrow(r: float, x: int, y: int) -> QPainterPath:
        """Just outside a circle of this radius, pointing that way."""
        way = QPainterPath()
        way.addPolygon(QPolygonF([
            QPointF(1.35 * r * x + a * y - b * x, 1.35 * r * y + a * x - b * y)
            for a, b in ((-0.42 * r, 0), (0, -0.34 * r), (0.42 * r, 0))]))
        return way


class _Frame(_Layer):
    """Lies around the window that is in the hand, so that it is clear which one that is. One
    that was thrown away is dark until it closes: else it looks as if nothing had happened."""

    def __init__(self) -> None:
        super().__init__()
        self._colour = GLOW

    def surround(self, place: Rect, screen: Screen, thrown: bool) -> None:
        box = QRect(place[0], place[1], place[2] - place[0], place[3] - place[1]).intersected(
            _box(screen.rect)).adjusted(0, 0, -1, 0)
        colour = WARN if thrown else GLOW
        if box != self.geometry() or colour is not self._colour:
            self._colour = colour
            self.setGeometry(box)
            self.repaint()

    def paintEvent(self, _event) -> None:
        p, d, round_ = self.begin(), 0.9 * self.u, 1.6 * self.u
        box = QRectF(self.rect()).adjusted(d, d, -d, -d)
        p.setPen(Qt.NoPen)
        p.setBrush(_clear(DARK, 0.8) if self._colour is WARN else _clear(GLOW, 0.07))
        p.drawRoundedRect(box, round_, round_)
        around = QPainterPath()
        around.addRoundedRect(box, round_, round_)
        self.lines(p, (1.0, around), colour=self._colour)


class _Card(_Layer):
    """A window in the hand: a small live picture of it, with its name."""

    WIDE, HIGH = 0.30, 0.34                               # at most, of the screen
    SHINE = 2.4                                           # units around it
    REACH = 1.7                                           # of its width, for each metre of the hand

    def __init__(self) -> None:
        super().__init__()
        self.handle, self._name = 0, ""
        self._picture = None                              # not every system has one
        self._shape = 1.6                                 # its width for its height
        self._x = self._y = 0.0                           # the middle
        self._size = 1.0
        self._colour = GLOW

    def take(self, held: InHand, at: Optional[Rect], u: float) -> None:
        """It was just taken off the screen, from there."""
        self.forget()
        self.handle, self._name, self.u, self._size = held.handle, held.name, u, 1.5
        self._picture = system.picture(held.handle, int(self.winId()))
        self._shape = self._picture.shape if self._picture else 1.6
        if at:
            self._x, self._y = middle(at)
            if not self._picture:
                self._shape = min(max((at[2] - at[0]) / max(at[3] - at[1], 1), 0.8), 2.4)

    def forget(self) -> None:
        if self._picture:
            self._picture.close()
        self.handle, self._picture, self.seen = 0, None, 0.0
        self.hide()

    def follow(self, held: InHand, screen: Screen, dt: float) -> None:
        """Go along with the hand."""
        wide, high = self._goal(screen)
        left, top, right, bottom = screen.rect
        x = (left + right) / 2 + held.way[0] * self.REACH * screen.width
        y = (top + bottom) / 2 - held.way[1] * self.REACH * screen.width
        x = min(max(x, left + wide / 2), right - wide / 2)
        y = min(max(y, top + high / 2), bottom - high / 2)
        size = 1 + 0.5 * held.pull if held.pull > 0 else 1 + 0.4 * held.pull
        self._go(x, y, size, screen, 0.05, dt)
        self.fade(1.0, 0.07, dt)

    def fly(self, side: int, screen: Screen, dt: float) -> None:
        """Off to that side."""
        wide, _ = self._goal(screen)
        x = screen.rect[2] + wide if side > 0 else screen.rect[0] - wide
        self._go(x, self._y, 0.8, screen, 0.12, dt, WARN)
        self.fade(0.0, 0.16, dt)

    def land(self, place: Optional[Rect], screen: Screen, dt: float) -> None:
        """Back to where the window is, or down if it is put away."""
        left, top, right, bottom = place or (screen.rect[0], screen.rect[3], screen.rect[2],
                                             screen.rect[3])
        self._go((left + right) / 2, (top + bottom) / 2, 1.5 if place else 0.4, screen, 0.07, dt)
        self.fade(0.0, 0.07, dt)

    def _goal(self, screen: Screen) -> Tuple[float, float]:
        """How large it is on this screen, usually."""
        wide = min(self.WIDE * screen.width, self.HIGH * screen.height * self._shape)
        return wide, wide / self._shape + 9 * self.u

    def _go(self, x: float, y: float, size: float, screen: Screen, seconds: float, dt: float,
            colour: QColor = GLOW) -> None:
        self._x, self._y = _near(self._x, x, seconds, dt), _near(self._y, y, seconds, dt)
        self._size = _near(self._size, size, 0.06, dt)
        wide, high = (round(n * self._size) for n in self._goal(screen))
        room = round(self.SHINE * self.u)
        whole = wide + 2 * room, high + 2 * room
        if whole != (self.width(), self.height()) or colour is not self._colour:
            self._colour = colour
            self.resize(*whole)
            if self._picture:
                d, under = room + round(1.2 * self.u), room + round(8 * self.u)
                self._picture.show((d, d, whole[0] - d, whole[1] - under))
            self.repaint()                                # now, or its border lags behind
        self.move(round(self._x) - whole[0] // 2, round(self._y) - whole[1] // 2)

    def paintEvent(self, _event) -> None:
        p, u, room = self.begin(), self.u, round(self.SHINE * self.u)
        box = QRectF(self.rect()).adjusted(room, room, -room, -room)
        for wide in (4.4, 3.4, 2.4, 1.5):
            p.setPen(QPen(_clear(self._colour, 0.13), wide * u))
            p.drawRoundedRect(box, 1.4 * u, 1.4 * u)
        p.setPen(QPen(self._colour, 0.6 * u))
        p.setBrush(_clear(DARK, 0.9))
        p.drawRoundedRect(box, 1.4 * u, 1.4 * u)
        font = self.font_of(4.6)
        p.setFont(font)
        p.setPen(INK)
        name = QRectF(box.left() + 3 * u, box.bottom() - 8 * u, box.width() - 6 * u, 7.6 * u)
        p.drawText(name, Qt.AlignCenter, QFontMetrics(font).elidedText(
            self._name, Qt.ElideRight, int(name.width())))
        if not self._picture:
            self._draw(p, box.adjusted(1.2 * u, 1.2 * u, -1.2 * u, -8 * u))

    def _draw(self, p: QPainter, box: QRectF) -> None:
        """Some window, where there is no live picture of this one."""
        u = self.u
        p.setClipRect(box)
        p.setPen(Qt.NoPen)
        p.fillRect(box, _clear(self._colour, 0.10))
        p.fillRect(QRectF(box.x(), box.y(), box.width(), 5 * u), _clear(self._colour, 0.30))
        p.setBrush(_clear(INK, 0.7))
        for i in range(3):
            p.drawEllipse(QPointF(box.right() - (3 + 3.2 * i) * u, box.y() + 2.5 * u), 0.9 * u, 0.9 * u)
        p.setBrush(_clear(INK, 0.16))
        for i, share in enumerate((0.55, 0.80, 0.70, 0.35)):
            p.drawRoundedRect(QRectF(box.x() + 5 * u, box.y() + (10 + 5 * i) * u,
                                     share * (box.width() - 10 * u), 2 * u), u, u)


class _Panel(_Layer):
    """A message or the volume, low in the middle of a screen."""

    LOW = 0.86                                            # of the screen: the system shows its own
    #                                                       volume below that

    def __init__(self, screen: Screen) -> None:
        super().__init__()
        self._screen = screen
        self._note: Optional[Note] = None
        self._loud = -1.0

    def tell(self, note: Note, u: float) -> None:
        if note == self._note and note.icon == self._note.icon and u == self.u:
            return
        self._note, self._loud, self.u = note, -1.0, u
        self._font = self.font_of(6)
        room = 0.86 * self._screen.width - 19 * u
        self._text = QFontMetrics(self._font).boundingRect(
            0, 0, int(room), 2000, Qt.AlignLeft | Qt.TextWordWrap, note)
        self._put(self._text.width() + 19 * u, max(self._text.height() + 7 * u, 16 * u))

    def turn(self, loud: float, u: float) -> None:
        """Show the volume."""
        if abs(loud - self._loud) > 0.004 or u != self.u:
            self._note, self._loud, self.u = None, loud, u
            self._put(34 * u, 34 * u)

    def _put(self, wide: float, high: float) -> None:
        left, top, right, bottom = self._screen.rect
        low = top + self.LOW * (bottom - top)
        self.setGeometry(round((left + right - wide) / 2), round(low - high),
                         round(wide), round(high))
        self.repaint()

    def paintEvent(self, _event) -> None:
        p, u = self.begin(), self.u
        warns = self._note is not None and self._note.icon == "!"
        box = QRectF(self.rect()).adjusted(0.4 * u, 0.4 * u, -0.4 * u, -0.4 * u)
        p.setPen(QPen(_clear(WARN if warns else GLOW, 0.75), 0.4 * u))
        p.setBrush(_clear(DARK, 0.88))
        p.drawRoundedRect(box, 3 * u, 3 * u)
        if self._note is not None:
            p.save()
            p.translate(4 * u, self.height() / 2 - 4 * u)
            draw(p, self._note.icon, 8 * u, WARN if warns else GLOW)
            p.restore()
            p.setFont(self._font)
            p.setPen(INK)
            p.drawText(QRectF(15 * u, 0, self.width() - 15 * u, self.height()),
                       Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap, self._note)
            return
        arc = QRectF(5 * u, 5 * u, 24 * u, 24 * u)        # like a knob: open at the bottom
        for share, colour in ((1.0, _clear(SOFT, 0.35)), (self._loud, GLOW)):
            if share > 0:
                p.setPen(QPen(colour, 2.2 * u, Qt.SolidLine, Qt.RoundCap))
                p.drawArc(arc, 16 * 225, round(-16 * 270 * share))
        p.setPen(INK)
        p.setFont(self.font_of(10))
        p.drawText(QRectF(self.rect()), Qt.AlignCenter, str(round(100 * self._loud)))


class Hud(QObject):
    """All of it. It asks ``view`` what there is to see, many times a second.

    ``where``: the place of the cursor, or None while the lock screen is shown, say.
    ``place``: that of a window, by its handle, or None if it is not to be seen.
    ``failed``: told once if the display breaks. PALMS works without it as well."""

    QUICK, SLOW = 8, 50                  # milliseconds between two looks: in use, and at rest.
    #                                      At 16 the ring trails the cursor by 20 pixels
    BRIGHT, DIM = 0.7, 0.35              # seconds that a screen lights up, and how it glows then
    READ = 1.4, 0.05                     # seconds to read a message: that, and more per letter

    def __init__(self, screens: Sequence[Screen], view: Callable[[], View],
                 where: Callable[[], Optional[Place]], place: Callable[[int], Optional[Rect]],
                 failed: Callable[[str], None] = print,
                 loud: Callable[[], Optional[float]] = system.volume,
                 clock: Callable[[], float] = time.perf_counter) -> None:
        super().__init__()
        self._view, self._where, self._place, self._loud = view, where, place, loud
        self._failed, self._clock = failed, clock
        self._news: Optional[Note] = None                 # not shown yet
        self._note, self._until = None, 0.0               # the one shown now, and until then
        self._level: Optional[float] = None               # the volume,
        self._asked = float("-inf")                       # and when that was asked last
        self._seen = View()                               # the last one
        self._lit = 0.0                                   # when the glow last went to a screen
        self._last = clock()
        self._ring, self._frame, self._card = _Ring(), _Frame(), _Card()
        self._screens: List[Screen] = []
        self._glows: List[_Glow] = []
        self._panels: List[_Panel] = []
        self._metres = 0.0
        self.set_screens(screens)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._look)

    def start(self) -> "Hud":
        if system.sees_through():
            self._timer.start(self.SLOW)
        else:
            self._failed("This desktop cannot show anything that is seen through, so PALMS goes on "
                         "without its display.")
        return self

    def tell(self, note: Note) -> None:
        """Show a message, instead of the one before. From any thread."""
        self._news = note

    def rise(self) -> None:
        """Get above windows that came to lie on it."""
        for layer in self._layers():
            if layer.isVisible():
                layer.raise_()

    def set_screens(self, screens: Sequence[Screen]) -> None:
        for layer in (*self._glows, *self._panels):
            layer.close()
            layer.deleteLater()
        self._card.forget()
        self._screens = list(screens)
        self._panels = [_Panel(screen) for screen in screens]
        self._glows = [_Glow(screen) for screen in screens]

    def close(self) -> None:
        self._timer.stop()
        self._card.forget()
        for layer in self._layers():
            layer.close()
            layer.deleteLater()

    def _layers(self) -> List[_Layer]:
        return [self._ring, self._frame, self._card, *self._glows, *self._panels]

    # -- many times a second ------------------------------------------------
    def _look(self) -> None:
        try:
            self.tick()
        except Exception:
            self._timer.stop()
            for layer in self._layers():
                layer.hide()
            self._failed("The display broke, so PALMS goes on without it.\n" +
                         traceback.format_exc())

    def tick(self) -> None:
        now, view, before = self._clock(), self._view(), self._seen
        dt, self._last, self._seen = min(max(now - self._last, 1e-3), 0.1), now, view
        if view.screen >= len(self._screens) or view.held and view.held.screen >= len(self._screens):
            return                                        # they are just being rearranged
        # Nobody stands perfectly still. Small steps are no reason to draw everything anew.
        if abs(view.metres - self._metres) > 0.12 * self._metres:
            self._metres = view.metres
        self._show_glow(view, before, now, dt)
        self._show_ring(view, now, dt)
        self._show_window(view.held, now, dt)
        self._show_panel(view, now, dt)
        if any(layer.risen for layer in self._layers()):          # a message stays above all else
            for panel in self._panels:
                if panel.isVisible():
                    panel.raise_()
            for layer in self._layers():
                layer.risen = False
        busy = view.awake or view.held or self._note or any(x.seen for x in self._layers())
        pace = self.QUICK if busy else self.SLOW
        if self._timer.isActive() and self._timer.interval() != pace:
            self._timer.setInterval(pace)

    def _unit(self, screen: int) -> float:
        return unit(self._screens[screen], self._metres)

    def _show_glow(self, view: View, before: View, now: float, dt: float) -> None:
        """Bright on the screen that a window goes to, or that its owner began to look at."""
        lit = view.held.screen if view.held and not view.held.thrown else view.screen
        if view.awake and (not before.awake or view.screen != before.screen):
            self._lit = now
        carries = view.held is not None and not view.held.thrown
        bright = 1.0 if carries or now - self._lit < self.BRIGHT else self.DIM
        for i, glow in enumerate(self._glows):
            goal = bright if view.awake and i == lit else 0.0
            glow.fade(goal, 0.12 if i == lit else 0.08, dt)

    def _show_ring(self, view: View, now: float, dt: float) -> None:
        here = self._where()
        if here is not None and view.ring:
            on = next((i for i, s in enumerate(self._screens) if s.contains(*here)), view.screen)
            self._ring.u = self._unit(on)
            self._ring.follow(here, view.ring, view.button, view.clicked, now)
        self._ring.fade(1.0 if here is not None and view.ring else 0.0, 0.05, dt)

    def _show_window(self, held: Optional[InHand], now: float, dt: float) -> None:
        card, frame = self._card, self._frame
        if held and held.handle != card.handle:
            card.take(held, self._place(held.handle), self._unit(held.screen))
        place = self._place(card.handle) if card.handle else None
        here = next((s for s in self._screens if place and s.contains(*middle(place))), None)
        if held and here:
            frame.u = self._unit(self._screens.index(here))
            frame.surround(place, here, bool(held.thrown))
        frame.fade(1.0 if held and here else 0.0, 0.05, dt)
        if held:
            screen = self._screens[held.screen]
            if held.thrown:
                card.fly(held.thrown, screen, dt)
            else:
                card.u = self._unit(held.screen)
                card.follow(held, screen, dt)
        elif card.handle:
            card.land(place, here or self._screens[self._seen.screen], dt)
            if not card.seen:
                card.forget()

    def _show_panel(self, view: View, now: float, dt: float) -> None:
        news, self._news = self._news, None
        if news:
            self._note = news
            self._until = now + min(self.READ[0] + self.READ[1] * len(news), 6.0)
        if self._note and (now > self._until or view.thumb == "leans"):
            self._note = None
        note = self._note
        if view.awake and view.held and view.held.thrown:         # for as long as that is possible
            note = Note(f"Closing {view.held.name}. A fist keeps it.", "hand")
        loud = None
        if view.thumb == "leans" or view.thumb and not note:
            if now - self._asked > 0.05:                  # it takes 2 ms
                self._asked, self._level = now, self._loud()
            loud = self._level
        for i, panel in enumerate(self._panels):
            # Asleep, nobody knows where its owner looks.
            here = i == view.screen or not view.awake
            if here and loud is not None:
                panel.turn(loud, self._unit(i))
            elif here and note:
                panel.tell(note, self._unit(i))
            panel.fade(1.0 if here and (loud is not None or note) else 0.0,
                       0.05 if here else 0.12, dt)


def _box(rect: Rect) -> QRect:
    return QRect(rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1])
