"""What only Windows has. Most of it can be tried without a screen, a camera or a key. The rest
needs PALMS_REAL=1, and takes over the mouse and the keys for a while: see test_windows.py."""

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

if sys.platform != "win32":
    pytest.skip("this is about Windows", allow_module_level=True)

import ctypes
from ctypes import wintypes

from palms.keys import Keys
from palms.screens import read_screens
from palms.shapes import Shape
from palms.system import windows
from tests.own import OwnDesk, Pane
from tests.person import use
from tests.real import CURSOR, boards, panes, screen                          # noqa: F401
from tests.test_feed import appears, stand_in
from tests.test_real import watch

REAL_KEY = windows.PauseKey                               # (conftest.py puts another one there)
KEY = windows.Cursor.key                                  # (and so does tests/real.py)
OVERVIEW = windows.Cursor.overview
real = pytest.mark.skipif(not os.environ.get("PALMS_REAL"), reason="takes over the mouse")
user32 = ctypes.WinDLL("user32")


class Desktop:
    """One window is active, and one lies under the cursor."""

    def __init__(self, active, under):
        self.active, self.under = active, under

    def GetForegroundWindow(self):
        return self.active

    def WindowFromPoint(self, _point):
        return self.under

    def GetAncestor(self, window, _which):
        return window


@pytest.mark.parametrize("active, under, admins, out", [
    ("a", "b", "", None), ("a", "b", "b", "b"), ("a", "b", "a", "a"), (None, None, "a", None),
    ("a", "a", "a!", None)])                              # "!" is PALMS itself
def test_windows_that_palms_is_kept_out_of(active, under, admins, out, monkeypatch):
    monkeypatch.setattr(windows, "_user32", Desktop(active, under))
    monkeypatch.setattr(windows, "_process", lambda window: window)
    monkeypatch.setattr(windows, "_title", lambda window: window)
    monkeypatch.setattr(windows, "_is_admin",
                        lambda process: ("!" if process == os.getpid() else process) in admins)
    found = windows.Desk().barred((5, 5))
    assert (found and found.name) == out
    assert found is None or windows.BARRED.format(found.name).startswith(f"{out} runs as")


def test_who_runs_as_administrator():
    assert windows._is_admin(os.getpid()) == bool(ctypes.windll.shell32.IsUserAnAdmin())


class Keyboard:
    """Windows, but it only pretends to hand out the key."""

    def __init__(self, real, free):
        self._real, self._free, self.taken = real, free, []

    def __getattr__(self, name):
        return getattr(self._real, name)

    def RegisterHotKey(self, _window, number, _with, key):
        self.taken.append(key)
        return self._free

    def UnregisterHotKey(self, _window, _number):
        self.taken.pop()


def test_the_pause_key(monkeypatch):
    keyboard = Keyboard(windows._user32, True)
    monkeypatch.setattr(windows, "_user32", keyboard)
    pressed = threading.Semaphore(0)
    key = REAL_KEY(pressed.release).start()
    assert key.works and keyboard.taken == [ord("P")]
    for _ in range(3):
        keyboard.PostThreadMessageW(key._id, 0x0312, 1, 0)                 # what Windows sends
        assert pressed.acquire(timeout=1.0)
    key.stop()
    assert not key._thread.is_alive() and not keyboard.taken


def test_another_program_has_the_pause_key(monkeypatch):
    monkeypatch.setattr(windows, "_user32", Keyboard(windows._user32, False))
    key = REAL_KEY(lambda: None).start()
    assert not key.works
    key.stop()


@pytest.mark.parametrize("edid, size", [
    ({54 + 12: 0xBA, 54 + 13: 0x88, 54 + 14: 0x21}, (698.0, 392.0)),       # in millimetres
    ({54 + 12: 16, 54 + 13: 9, 21: 70, 22: 39}, (700.0, 390.0)),           # only in centimetres
    ({54 + 12: 160, 54 + 13: 90, 21: 71, 22: 40}, (710.0, 400.0)),         # its shape, not its size
    ({54 + 12: 160, 54 + 13: 90, 21: 16, 22: 9}, windows.UNKNOWN_SIZE),    # and nothing else
    ({}, windows.UNKNOWN_SIZE)])
def test_how_large_a_screen_says_it_is(edid, size, monkeypatch):
    raw = bytes(edid.get(i, 0) for i in range(128))

    class Registry:
        def OpenKey(self, _root, _key):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            pass

        def QueryValueEx(self, _key, _name):
            return raw, 3
    registry = Registry()
    registry.HKEY_LOCAL_MACHINE = None
    monkeypatch.setattr(windows, "winreg", registry)
    assert windows._reported_size(r"\\?\DISPLAY#ABC1234#5&12345678&0&UID256#{0}") == size
    assert windows._reported_size("nonsense") == windows.UNKNOWN_SIZE


# -- in a browser ----------------------------------------------------------
EDGE = Path(os.environ.get("ProgramFiles(x86)", "C:/")) / "Microsoft/Edge/Application/msedge.exe"


class Page:
    """tests/page.html in an Edge window of its own, with a profile that knows nothing."""

    def __init__(self, folder, box):
        self.profile = folder / "edge"
        self.process = subprocess.Popen(
            [str(EDGE), f"--user-data-dir={self.profile}", "--no-first-run", "--disable-sync",
             "--no-default-browser-check", "--disable-background-networking",
             f"--app={(Path(__file__).parent / 'page.html').as_uri()}"])
        self.window, end = None, time.time() + 30
        while not self.window:
            assert time.time() < end, "Edge did not open"
            time.sleep(0.1)
            self.window = self._find()
        process = wintypes.DWORD()
        user32.GetWindowThreadProcessId(self.window, ctypes.byref(process))
        self.ready = {"process": process.value}
        user32.SetWindowPos(self.window, wintypes.HWND(-1), *box, 0x0040)
        time.sleep(1.0)
        self.origin = None

    @staticmethod
    def _title(window):
        text = ctypes.create_unicode_buffer(4096)
        user32.GetWindowTextW(window, text, 4096)
        return text.value

    def _find(self):
        found = []

        def each(window, _more):
            if self._title(window).startswith("PALMS {"):
                found.append(wintypes.HWND(window))
            return True

        user32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.LPARAM)(each), 0)
        return found[0] if found else None

    @property
    def seen(self):
        title = self._title(self.window)
        return json.loads(title[title.index("{"):title.rindex("}") + 1])

    def place(self, name, part=None):
        """Where something on the page is on the desktop. The cursor has to be over it once."""
        seen = self.seen
        if self.origin is None:
            self.origin = np.subtract(CURSOR.where(), np.multiply(seen["at"], seen["scale"]))
        spot = seen["places"][name] if part is None else seen["places"][name][part]
        return tuple(int(round(v)) for v in self.origin + np.multiply(spot, seen["scale"]))

    def close(self):
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.process.pid)], capture_output=True)
        self.process.wait()
        shutil.rmtree(self.profile, ignore_errors=True)


@real
@pytest.mark.skipif(not EDGE.exists(), reason="Edge is not there")
def test_in_a_browser(boards):                                    # noqa: F811
    tv = screen("tv")
    page = boards(tv, 1000, 700, Page)
    left, top, right, bottom = read_screens()[tv].rect
    after = {}

    def act(me):
        me.look(tv, 1.2)
        me.aim((left + right) // 2, (top + bottom) // 2 + 60)
        me.aim(*page.place("button"))
        me.pinch()
        me.go(0.4)
        after["click"] = page.seen
        me.rest()
        me.aim(*page.place("charlie", 1))
        me.pinch()
        me.go(0.07)
        me.pinch()
        me.go(0.5)
        after["double"] = page.seen
        me.rest()
        me.aim(*page.place("bravo", 0))
        me.drag(*page.place("echo", 2))
        me.go(0.3)
        after["drag"] = page.seen
        me.rest()
        me.aim(*page.place("golf", 1))
        me.pinch(shape=Shape.PINCH_MIDDLE)
        me.go(0.5)
        after["right"] = page.seen
        for up in (0.12, -0.06):
            me.rest()
            me.go(0.13, shape=Shape.TWO)
            me.go(0.4)
            me.go(0.45, up=up)
            me.go(0.8)
            after[f"scroll {up}"] = page.seen
        me.rest()
        me.go(0.3, shape=Shape.POINT)
        me.pinch(shape=Shape.PINCH_RING)
        me.go(0.4)
        after["middle"] = page.seen

    use(act)
    for step, seen in after.items():
        print(step, {k: v for k, v in seen.items() if k not in ("places", "scale", "at")})
    assert after["click"]["click"] == 1 and after["click"]["double"] == 0
    assert after["double"]["double"] == 1 and after["double"]["chosen"].strip() == "charlie"
    assert after["drag"]["chosen"].startswith(("bravo charlie", "ravo charlie"))
    assert after["drag"]["chosen"].count("alpha") == 2 and "delta ech" in after["drag"]["chosen"][-10:]
    assert after["right"]["menu"] == 1 and after["right"]["click"] == 1
    far = [after[k]["scrolled"][1] for k in after if k.startswith("scroll")]
    natural = CURSOR.follows()
    assert (400 < far[0] < 1500 and 100 < far[1] < far[0] - 100) if natural else far[0] == 0
    assert after["middle"]["middle"] == 1


@real
@pytest.mark.skipif(not EDGE.exists(), reason="Edge is not there")
def test_zooming_in_a_browser(boards):                               # noqa: F811
    tv = screen("tv")
    page = boards(tv, 1000, 700, Page)
    left, top, right, bottom = read_screens()[tv].rect
    after = []

    def act(me):
        me.look(tv, 1.2)
        me.aim((left + right) // 2, (top + bottom) // 2 + 60)
        me.rest()                                         # how far apart the hands are counts here
        after.append(page.seen)
        for apart in (0.22, -0.30):
            me.go(0.8, shape=Shape.PALM, left=Shape.PALM)
            me.go(0.2, shape=Shape.PINCH, left=Shape.PINCH)
            me.go(0.8, apart=apart)
            me.go(0.3)
            me.go(0.9, shape=Shape.PALM, left=Shape.PALM)
            after.append(page.seen)

    use(act)
    sizes = [seen["scale"] for seen in after]
    print("\nhow large the page is shown:", sizes, "turns of the wheel:", [s["zoomed"] for s in after])
    assert sizes[1] > 1.15 * sizes[0] and sizes[2] < sizes[1] / 1.15
    assert after[-1]["click"] == 0 and after[-1]["scrolled"] == after[0]["scrolled"]


# -- the keys ----------------------------------------------------------------
class _Key(ctypes.Structure):
    _fields_ = [("key", wintypes.DWORD), ("scan", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class Swallowed(threading.Thread):
    """Hears the keys that programs press, and keeps them from everybody else. So a test can
    press them without changing the volume, or anything that is open on this PC."""

    def __init__(self):
        super().__init__(daemon=True)
        self.keys, self.ready, self.ended = [], threading.Event(), threading.Event()
        self.start()
        assert self.ready.wait(5) and self.hook

    def run(self):
        listener = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM,
                                      wintypes.LPARAM)
        own = ctypes.WinDLL("user32")
        own.SetWindowsHookExW.argtypes = [ctypes.c_int, listener, ctypes.c_void_p, wintypes.DWORD]
        own.SetWindowsHookExW.restype = ctypes.c_void_p
        own.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        own.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM,
                                       wintypes.LPARAM]
        own.CallNextHookEx.restype = ctypes.c_ssize_t

        def heard(code, what, where):
            event = ctypes.cast(where, ctypes.POINTER(_Key)).contents
            if code >= 0 and event.flags & 0x10:          # a program pressed it
                self.keys.append((event.key, not event.flags & 0x80, bool(event.flags & 0x01)))
                return 1
            return own.CallNextHookEx(None, code, what, where)

        heard, message = listener(heard), wintypes.MSG()
        self.hook = own.SetWindowsHookExW(13, heard, None, 0)
        self.ready.set()
        while not self.ended.wait(0.001):
            while own.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                pass
        own.UnhookWindowsHookEx(self.hook)


@real
def test_windows_gets_the_right_keys():
    swallowed = Swallowed()
    try:
        keys = Keys(CURSOR)
        for press in (lambda: keys.switch(1.0), lambda: keys.tick(9.0), keys.overview,
                      *(lambda what=what: keys.media(what)
                        for what in ("play", "next", "previous", "louder", "quieter"))):
            press()
            time.sleep(0.05)
    finally:
        time.sleep(0.2)
        swallowed.ended.set()
        swallowed.join()
    alt, tab, win = 0xA4, 0x09, 0x5B                      # (this Alt is the left one)
    print("\n", [(hex(k), d, e) for k, d, e in swallowed.keys])
    assert [(key, down) for key, down, _ in swallowed.keys] == [
        (alt, True), (tab, True), (tab, False), (alt, False),
        (win, True), (tab, True), (tab, False), (win, False),
        *[(key, down) for key in (0xB3, 0xB0, 0xB1, 0xAF, 0xAE) for down in (True, False)]]


@real
def test_all_windows_at_a_glance(panes, monkeypatch):              # noqa: F811
    monkeypatch.setattr(windows.Cursor, "overview", OVERVIEW)
    laptop, after = screen("laptop"), []
    pane = panes(laptop)

    def front():
        kind = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(wintypes.HWND(user32.GetForegroundWindow()), kind, 64)
        return kind.value

    def act(me):
        me.look(laptop, 1.2)
        for _ in range(2):                                # there, and back
            me.swipe(up=0.28)
            me.go(1.4)
            after.append((front(), pane.now["active"]))

    try:
        use(act)
    finally:
        if after and front() == after[0][0] and not pane.now["active"]:
            OVERVIEW(CURSOR)                              # never leave it open
    print("\nin front:", after)
    assert not after[0][1] and after[0][0] in ("XamlExplorerHostIslandWindow", "MultitaskingViewFrame")
    assert after[1][1]


# -- the display -----------------------------------------------------------
def shown():
    """The windows of the display that are there now, by their handles, and where they are."""
    found = {}

    def each(window, _more):
        text, box, process = ctypes.create_unicode_buffer(40), wintypes.RECT(), wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(process))
        if process.value == os.getpid() and user32.IsWindowVisible(wintypes.HWND(window)):
            user32.GetWindowTextW(wintypes.HWND(window), text, 40)
            user32.GetWindowRect(wintypes.HWND(window), ctypes.byref(box))
            if text.value == "PALMS display":
                found[window] = box.left, box.top, box.right, box.bottom
        return True

    visit = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(visit(each), 0)
    return found


@real
def test_the_display_is_in_nobodys_way(monkeypatch, tmp_path):
    """What is active stays active, clicks go through, PALMS does not take it for a window to
    grab, and Windows does not take it for a film, which would hold back its messages."""
    screens = read_screens()
    user32.GetForegroundWindow.restype = user32.WindowFromPoint.restype = wintypes.HWND
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    laptop, tv = screen("laptop"), screen("tv")
    left, top, right, bottom = screens[laptop].rect
    CURSOR.place((left + right) // 2, (top + bottom) // 2)
    monkeypatch.setattr("palms.config.DATA", tmp_path)

    def state():
        messages = ctypes.c_int()
        ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(messages))
        return user32.GetForegroundWindow(), messages.value

    before, looks = state(), []

    def look(t):
        if t > len(looks) * 0.1:
            layers, at = shown(), CURSOR.where()
            assert state() == before
            assert at is None or user32.WindowFromPoint(wintypes.POINT(*at)) not in layers
            assert not [window for window in layers if windows.Desk._counts(window)]
            looks.append((at, set(layers.values())))

    watch(7.0, [(1.5, Shape.PALM, 0, 0, laptop), (0.4, Shape.POINT, 0, 0, laptop),
                (0.8, Shape.POINT, 0.06, 0, laptop), (1.5, Shape.POINT, 0, 0, tv),
                (0.4, Shape.POINT, 0, -0.65, tv), (9.0, Shape.POINT, 0, 0, tv)], look)
    for which in (laptop, tv):
        left, top, right, bottom = screens[which].rect
        glow = left, top, right - 1, bottom               # it is where it belongs, and the ring too
        seen = [(at, boxes - {glow}) for at, boxes in looks if glow in boxes and
                screens[which].contains(*at)]
        assert len(seen) > 5
        assert any(abs((box[0] + box[2]) / 2 - at[0]) < 20 and abs((box[1] + box[3]) / 2 - at[1]) < 20
                   for at, boxes in seen for box in boxes)
    assert not looks[-1][1]                               # all of it is gone again


# -- the window that PALMS runs in -----------------------------------------
@real
def test_the_real_pause_key(tmp_path, monkeypatch):
    """Pressed over a window of our own. The letter does not get there."""
    monkeypatch.setitem(windows._KEYS, "p", ord("P"))
    pressed, times = threading.Semaphore(0), 3
    key = REAL_KEY(pressed.release).start()
    left, top, *_ = read_screens()[0].work
    pane = Pane(tmp_path, (left + 500, top + 300, left + 1200, top + 720))
    try:
        assert key.works, "another program has taken Ctrl+Alt+P"
        for _ in range(times):
            assert pane.now["active"], "no keys, if they go to somebody else"
            for name, down in (("ctrl", 1), ("apps", 1), ("p", 1), ("p", 1), ("p", 0), ("apps", 0),
                               ("ctrl", 0)):
                CURSOR.key(name, bool(down))
            assert pressed.acquire(timeout=1.0)
            time.sleep(0.1)
        assert not pressed.acquire(blocking=False)        # once each, also if it is held down
    finally:
        pane.close()
        key.stop()
    again = REAL_KEY(pressed.release).start()             # and it is given back
    assert again.works
    again.stop()
    assert not OwnDesk.mine


@real
def test_closing_the_window_puts_the_camera_back(tmp_path):
    """The way PALMS usually ends. Its tracker has to outlive that for a moment."""
    palms, window, note = stand_in(tmp_path, "conhost.exe")
    user32.PostMessageW(ctypes.c_void_p(window), 0x0010, 0, 0)   # its X button
    assert appears(note), "the tracker went down with the window"
    palms.wait(10)


HOLDING = """
import ctypes, os, pathlib
if __name__ == "__main__":
    from palms import app, config, system
    from palms.shapes import Shape
    from tests.test_app import person
    from tests.test_mouse import Desktop

    class Noted(Desktop):
        def button(self, name, down):
            note = "down.txt" if down else os.environ["PALMS_TEST_NOTE"]
            pathlib.Path(note).write_text(name)

    system.Cursor, config.DATA = Noted, pathlib.Path("data")
    pathlib.Path("window.txt").write_text(str(ctypes.windll.kernel32.GetConsoleWindow()))
    app.run(person((0.8, Shape.PALM), (0.3, Shape.POINT), (60, Shape.PINCH)))
"""


@real
def test_closing_the_window_lets_go_of_a_button(tmp_path):
    palms, window, note = stand_in(tmp_path, "conhost.exe", program=HOLDING)
    assert appears(tmp_path / "down.txt") and not note.exists()
    time.sleep(0.5)
    user32.PostMessageW(ctypes.c_void_p(window), 0x0010, 0, 0)
    assert appears(note), "the button stayed down"
    palms.wait(10)
