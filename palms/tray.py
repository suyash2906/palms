"""The icon by the clock. It shows how PALMS is doing. A click on it pauses PALMS, and its
menu, a right click, ends it.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from palms import system
from palms.hud import GLOW, WARN, draw


class Tray:
    # What it says in each state.
    SAYS = {"starting": "Starting the camera", "ready": "Ready. Hold up an open hand",
            "in use": "In use", "paused": "Paused", "trouble": ""}

    def __init__(self, pause: Callable[[], None], quit_: Callable[[], None], key: str = "") -> None:
        """``key``: the one that pauses as well, if there is one."""
        self._menu = QMenu()
        self._line = self._menu.addAction("")
        self._line.setEnabled(False)
        self._menu.addSeparator()
        self._pause = self._menu.addAction("", pause)
        if key:
            self._pause.setShortcut(QKeySequence(key))
            self._pause.setShortcutVisibleInContextMenu(True)
        self._menu.addAction("Quit PALMS", quit_)
        self._icon = QSystemTrayIcon()
        self._icon.setContextMenu(self._menu)
        self._icon.activated.connect(self._clicked)
        self._now = ("", "")
        self.show("starting")
        self._icon.show()

    def show(self, state: str, why: str = "") -> None:
        """One of :attr:`SAYS`. ``why``: what to say instead, such as what the trouble is."""
        if (state, why) == self._now:
            return
        self._now = state, why
        line = why or self.SAYS[state]
        self._line.setText(line)
        self._pause.setText("Go on" if state == "paused" else "Pause")
        self._icon.setToolTip(f"PALMS: {line[:90]}\nClick: {self._pause.text().lower()}")
        self._icon.setIcon(picture(state))

    def _clicked(self, how: QSystemTrayIcon.ActivationReason) -> None:
        if how == QSystemTrayIcon.ActivationReason.Trigger:                 # the left button
            self._pause.trigger()

    def close(self) -> None:
        self._icon.hide()
        self._menu.close()


def picture(state: str) -> QIcon:
    """An open hand: bright while it is in use, amber if something is wrong."""
    light = system.light_panel()
    grey = QColor("#9aa3a7" if light else "#7d8587")
    colour = {"in use": QColor("#0b86ab") if light else GLOW, "starting": grey, "paused": grey,
              "trouble": QColor("#c77700") if light else WARN}.get(
        state, QColor("#33434b" if light else "#dfe9ed"))
    icon = QIcon()
    for size in (16, 20, 24, 32, 48):
        pixels = QPixmap(size, size)
        pixels.fill(Qt.transparent)
        p = QPainter(pixels)
        p.setRenderHint(QPainter.Antialiasing)
        draw(p, "hand", size, colour)
        p.scale(size / 24, size / 24)
        p.setPen(Qt.NoPen)
        if state == "paused":                             # two bars over it
            p.setBrush(QColor("#c8321e" if light else "#ff8a70"))
            for x in (13.5, 19.0):
                p.drawRoundedRect(QRectF(x, 12.5, 4.0, 11.0), 1.2, 1.2)
        elif state == "in use":
            p.setBrush(QColor("#1faa59"))
            p.drawEllipse(QPointF(19.6, 19.6), 4.0, 4.0)
        p.end()
        icon.addPixmap(pixels)
    return icon
