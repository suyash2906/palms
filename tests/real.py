"""For the tests on real windows, with the real cursor: test_windows.py and test_real.py."""

import json
import subprocess
import sys
import threading
import time

import numpy as np
import pytest

from palms import system
from palms.screens import read_screens
from tests.own import OwnWindows, Pane

CURSOR = system.Cursor()


def screen(which):
    """The number of the "laptop", which has the camera, or of the "tv", which is another one."""
    found = [i for i, s in enumerate(read_screens()) if s.has_camera == (which == "laptop")]
    if not found:
        pytest.skip("this needs a second screen")
    return found[0]


class RealMouse(threading.Thread):
    """Notices when somebody uses the real mouse meanwhile: PALMS then makes way for it, and
    a test that fails says nothing about PALMS. Only on Windows: elsewhere nobody does."""

    def __init__(self):
        super().__init__(daemon=True)
        self.used, self.events, self.ended = [], int(sys.platform != "win32"), threading.Event()
        if not self.events:
            self.start()

    def run(self):
        import ctypes
        from ctypes import wintypes

        class Event(ctypes.Structure):
            _fields_ = [("at", wintypes.POINT), ("data", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]
        user32 = ctypes.WinDLL("user32")
        listener = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM,
                                      wintypes.LPARAM)
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, listener, ctypes.c_void_p, wintypes.DWORD]
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM,
                                          wintypes.LPARAM]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t

        def heard(code, what, where):
            event = ctypes.cast(where, ctypes.POINTER(Event)).contents
            self.events += 1
            if code >= 0 and not event.flags & 1:         # 1: a program sent it
                self.used.append((event.at.x, event.at.y))
            return user32.CallNextHookEx(None, code, what, where)

        heard, message = listener(heard), wintypes.MSG()
        hook = user32.SetWindowsHookExW(14, heard, None, 0)
        while not self.ended.wait(0.002):
            while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                pass
        user32.UnhookWindowsHookEx(hook)


def under_the_cursor():
    """The process that the window there belongs to."""
    at = CURSOR.where()
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        user32, process = ctypes.WinDLL("user32"), wintypes.DWORD()
        user32.WindowFromPoint.argtypes = [wintypes.POINT]
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.GetWindowThreadProcessId(wintypes.HWND(user32.WindowFromPoint(wintypes.POINT(*at))),
                                        ctypes.byref(process))
        return process.value
    return next((w.process for w in system.Desk().stack() if w.box[0] <= at[0] < w.box[2]
                 and w.box[1] <= at[1] < w.box[3]), None)


class Board:
    """tests/board.py, in a process of its own."""

    def __init__(self, folder, box):
        self.file = folder / f"board-{time.time_ns()}.txt"
        self.process = subprocess.Popen(
            [sys.executable, "-m", "tests.board", str(self.file), *map(str, box)])
        end = time.time() + 20
        while not (self.file.exists() and self.notes("ready")):
            assert time.time() < end and self.process.poll() is None
            time.sleep(0.05)
        self.ready = self.notes("ready")[0]

    def notes(self, *what):
        lines = self.file.read_text(encoding="utf-8").splitlines()
        return [n for n in map(json.loads, lines) if not what or n["what"] in what]

    def close(self):
        self.process.terminate()
        self.process.wait()


@pytest.fixture
def boards(monkeypatch, tmp_path):
    """Opens boards, and sees to it that nothing else is ever clicked or scrolled."""
    system.prepare()
    before, mine, astray, down = CURSOR.where(), [], [], set()
    CURSOR.place(*before)                                 # so that there is a mouse, if none is connected
    button, wheel, zoom = system.Cursor.button, system.Cursor.wheel, system.Cursor.zoom

    def ours():
        return under_the_cursor() in [b.ready["process"] for b in mine]

    def careful_button(self, name, pressed):
        if pressed and not ours():
            astray.append((name, self.where()))
        elif pressed or name in down:
            down.add(name) if pressed else down.discard(name)
            button(self, name, pressed)

    def careful_wheel(self, forwards, right):
        wheel(self, forwards, right) if ours() else astray.append(("wheel", self.where()))

    def careful_zoom(self, forwards):
        zoom(self, forwards) if ours() else astray.append(("zoom", self.where()))

    monkeypatch.setattr(system.Cursor, "button", careful_button)
    monkeypatch.setattr(system.Cursor, "wheel", careful_wheel)
    monkeypatch.setattr(system.Cursor, "zoom", careful_zoom)
    # Keys go to whatever window is in front, so no key is ever pressed here.
    monkeypatch.setattr(system.Cursor, "key", lambda self, name, pressed: astray.append((name, pressed)))
    monkeypatch.setattr(system.Cursor, "overview", lambda self: astray.append("overview"))
    monkeypatch.setattr("palms.config.DATA", tmp_path)
    real, end = RealMouse(), time.time() + 5
    while not real.events and time.time() < end:          # one pixel to and fro, until it hears that
        CURSOR.place(before[0] + 1, before[1])
        time.sleep(0.02)
        CURSOR.place(*before)
        time.sleep(0.02)

    def board(screen, width=900, height=640, kind=Board):
        left, top, right, bottom = read_screens()[screen].work
        width, height = min(width, right - left - 40), min(height, bottom - top - 60)
        mine.append(kind(tmp_path, ((left + right - width) // 2, (top + bottom - height) // 2,
                                    width, height)))
        return mine[-1]

    yield board
    real.ended.set()
    for b in mine:
        b.close()
    for name in list(down):
        button(CURSOR, name, False)
    CURSOR.place(*before)
    assert real.events, "nobody listened to the real mouse"
    assert not real.used, f"somebody used the real mouse, so this counts for nothing: {real.used[:3]}"
    assert not astray, f"something went for a window that is not ours: {astray[:3]}"


@pytest.fixture
def panes(boards, monkeypatch):
    """Opens windows to take hold of. PALMS finds no others: see tests/own.py."""
    monkeypatch.setattr("palms.windows.OpenWindows", OwnWindows)

    def pane(screen, kind="plain", width=700, height=420):
        def opened(folder, box):
            left, top, width, height = box
            return Pane(folder, (left, top, left + width, top + height), kind)
        return boards(screen, width, height, opened)

    return pane


def nudge(right, down):
    """Move the mouse as somebody would do it who holds it."""
    if sys.platform == "win32":
        CURSOR._send(CURSOR._mouse(0x0001, right, down))
    else:
        CURSOR.place(*np.add(CURSOR.where(), (right, down)).tolist())
