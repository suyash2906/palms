"""No test may get at the windows that are open on this PC. The few that try PALMS out on
real ones open their own, and see to it that PALMS finds no others: see test_windows.py.
Nor does a test show anything on the screens, or take a key, unless it is one of those. All
others take place on two screens that are only made up: a laptop and a TV above it."""

import os

import pytest

from palms import app, system, windows
from palms.system.kinds import Screen
from tests.shelf import Shelf

REAL = bool(os.environ.get("PALMS_REAL"))
if not REAL:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"


SCREENS = [Screen("eDP-1", "Laptop screen", (0, 0, 1920, 1080), (0, 0, 1920, 1032), True, True,
                  (344.0, 193.0)),
           Screen("HDMI-1", "Big TV", (0, -1080, 1920, 0), (0, -1080, 1920, -48), False, False,
                  (698.0, 392.0))]


class NoKey:
    NAME, works = "Ctrl+Alt+P", True
    pressed = None                                        # call this to press it

    def __init__(self, pressed):
        NoKey.pressed = staticmethod(pressed)

    def start(self):
        return self

    def stop(self):
        NoKey.pressed = None


@pytest.fixture(autouse=True)
def other_windows(monkeypatch):
    monkeypatch.setattr(windows, "OpenWindows", lambda _say: Shelf())
    monkeypatch.setattr(system, "PauseKey", NoKey)
    if not REAL:                                          # these do not get into anyone's way
        monkeypatch.setattr(app, "NAME", f"PALMS test {os.getpid()}")
        monkeypatch.setattr(system, "screens", lambda: list(SCREENS))
        monkeypatch.setattr(system, "layout", lambda: [s.rect for s in SCREENS])
        monkeypatch.setattr(system, "sees_through", lambda: True)
        monkeypatch.setattr(system, "cover", lambda widget: widget.show())
        monkeypatch.setattr(system, "missing", lambda: "")
