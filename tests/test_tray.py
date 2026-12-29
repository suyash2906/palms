"""The icon by the clock, and the volume reader."""

import pytest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from palms import system, tray


@pytest.fixture(scope="module", autouse=True)
def qt():
    return QApplication.instance() or QApplication(["PALMS"])


def test_the_menu():
    done = []
    icon = tray.Tray(lambda: done.append("pause"), lambda: done.append("quit"), "Ctrl+Alt+P")
    line, _, pause, quit_ = icon._menu.actions()
    assert "Starting" in line.text() and not line.isEnabled()
    assert pause.text() == "Pause" and pause.shortcut().toString() == "Ctrl+Alt+P"
    icon.show("paused")
    assert pause.text() == "Go on" and icon._icon.toolTip() == "PALMS: Paused\nClick: go on"
    icon.show("trouble", "The camera's shutter is closed.")
    assert line.text() == "The camera's shutter is closed." and pause.text() == "Pause"
    pause.trigger()
    quit_.trigger()
    assert done == ["pause", "quit"]
    for how in ("Context", "DoubleClick", "Trigger"):     # the right button, twice, and once
        icon._icon.activated.emit(getattr(QSystemTrayIcon.ActivationReason, how))
    assert done == ["pause", "quit", "pause"]
    icon.close()


@pytest.mark.parametrize("light", [True, False])
def test_every_state_looks_different(light, monkeypatch):
    monkeypatch.setattr(system, "light_panel", lambda: light)
    for size in (16, 24):
        pictures = [tray.picture(state).pixmap(size, size).toImage() for state in tray.Tray.SAYS]
        assert all(a != b for i, a in enumerate(pictures) for b in pictures[:i])


def test_the_volume_can_be_read():
    level = system.volume()
    assert level is None or 0 <= level <= 1
