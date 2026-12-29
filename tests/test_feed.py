"""The tracker runs as a separate process and reports back, whatever happens to either."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from palms import tracker
from palms.camera import Frame
from palms.tracker import Feed
from tests import fake

ROOT = Path(__file__).resolve().parents[1]


class StubCamera:
    """No pictures, but it notes that it was put back."""

    def __init__(self, *_settings):
        pass

    def __enter__(self):
        return self

    def next(self, after=0, timeout=2.0):
        time.sleep(0.03)
        return Frame(after + 1, time.perf_counter(), None, None)

    def __exit__(self, *_exc):
        Path(os.environ["PALMS_TEST_NOTE"]).write_text("put back")

    def adapt(self, calm):
        pass


class StubTracker:
    awake = True

    def __init__(self, *_settings):
        time.sleep(float(os.environ.get("PALMS_TEST_LOADS", 0)))

    def process(self, frame):
        return fake.see(frame.t)


def without_camera(out, *settings):
    """The real :func:`palms.tracker.run`, with stubs for the camera and the models."""
    tracker.Camera, tracker.Tracker = StubCamera, StubTracker
    tracker.run(out, *settings)


def own_window():
    """The window that this program prints in: its handle, or 0."""
    if sys.platform != "win32":
        return 0
    import ctypes
    return ctypes.windll.kernel32.GetConsoleWindow() or 0


STAND_IN = """
import pathlib, time
if __name__ == "__main__":
    from palms import tracker
    from tests.test_feed import own_window, without_camera
    tracker.run = without_camera
    seen = []
    tracker.Feed(seen.append, print).start()
    while not seen:
        time.sleep(0.02)
    pathlib.Path("window.txt").write_text(str(own_window()))
    time.sleep(60)
"""


def stand_in(folder, *through, program=STAND_IN):
    """PALMS as a program of its own, without camera and models, started ``through``
    another one. Returns it once it runs, its window, and the note that its tracker
    writes when it puts the camera back."""
    note, window = folder / "note.txt", folder / "window.txt"
    (folder / "stand_in.py").write_text(program)
    env = {**os.environ, "PALMS_TEST_NOTE": str(note), "PYTHONPATH": str(ROOT)}
    palms = subprocess.Popen([*through, sys.executable, "stand_in.py"], cwd=folder, env=env)
    assert appears(window, 40) and not note.exists()
    return palms, int(window.read_text()), note


def appears(file, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        if file.exists() and file.read_text():
            return True
        time.sleep(0.05)
    return False


def crashes(out, *_settings):
    out.send(fake.see(float(os.getpid())))
    os._exit(3)


def goes_silent(out, *_settings):
    out.send(fake.see(float(os.getpid())))
    time.sleep(60)


def test_a_missing_camera_is_reported_not_fatal():
    """Camera number 99 does not exist, so this never opens the real one."""
    messages = []
    feed = Feed(lambda _seen: pytest.fail("there is no camera 99"), messages.append, index=99).start()
    end = time.time() + 40
    while not messages and time.time() < end:
        time.sleep(0.05)
    feed.stop()
    assert messages and "camera" in messages[0].lower()
    assert not feed._process.is_alive()


@pytest.mark.parametrize("how", [goes_silent, crashes])
def test_a_tracker_that_fails_is_started_again(how, monkeypatch):
    """And it could not leave the camera as other programs expect it, so the app does."""
    camera = []
    monkeypatch.setattr(tracker, "put_back", camera.append)
    monkeypatch.setattr(tracker, "run", how)
    monkeypatch.setattr(Feed, "_SILENT", 0.5)
    processes = []
    feed = Feed(lambda o: processes.append(o.t), pytest.fail, index=7).start()
    end = time.time() + 40
    while len(processes) < 2 and time.time() < end:
        time.sleep(0.05)
    assert camera and set(camera) == {7}
    feed._process.terminate()                             # it would sleep for a minute
    feed.stop()
    assert len(set(processes)) >= 2 and len(camera) >= 2


def test_paused_while_it_loads_the_camera_stays_off(monkeypatch, tmp_path):
    monkeypatch.setattr(tracker, "run", without_camera)
    monkeypatch.setattr(Feed, "_ENDING", 30.0)
    monkeypatch.setenv("PALMS_TEST_NOTE", str(tmp_path / "note.txt"))
    monkeypatch.setenv("PALMS_TEST_LOADS", "1.0")
    feed = Feed(lambda _seen: pytest.fail("it looked"), pytest.fail).start()
    while not (feed._process and feed._process.is_alive()):
        time.sleep(0.01)
    feed._stop.set()
    # The feed waits for its process itself. If the test did so too, Linux and macOS would tell
    # only one of the two how it ended, and not always the test.
    feed._thread.join(40)
    assert feed._process.exitcode == 0 and not (tmp_path / "note.txt").exists()


def test_the_camera_is_put_back_even_if_palms_is_killed(tmp_path):
    palms, _window, note = stand_in(tmp_path)
    palms.kill()
    assert appears(note), "the tracker did not notice, or did not tidy up"


@pytest.mark.skipif(sys.platform == "win32", reason="there it uses none")
def test_only_the_desktop_can_be_reached():
    """By way of a file on this computer. That is how programs talk to it on Linux."""
    code = ("from palms import offline; offline.enforce(); offline.enforce(); import socket, sys, tempfile\n"
            "place = tempfile.mkdtemp() + '/it'\n"
            "here = socket.socket(socket.AF_UNIX); here.bind(place); here.listen()\n"
            "there = socket.socket(socket.AF_UNIX); there.connect(place)\n"
            "for kind, send in ((socket.SOCK_STREAM, lambda s: s.connect(('127.0.0.1', 9))),\n"
            "                   (socket.SOCK_DGRAM, lambda s: s.sendto(b'x', ('127.0.0.1', 9))),\n"
            "                   (socket.SOCK_DGRAM, lambda s: s.sendmsg([b'x'], [], 0, ('127.0.0.1', 9)))):\n"
            "    try: send(socket.socket(socket.AF_INET, kind)); sys.exit(1)\n"
            "    except OSError as e: assert 'offline' in str(e)\n")
    assert subprocess.run([sys.executable, "-c", code], timeout=30).returncode == 0


def test_no_connection_can_be_opened():
    code = ("from palms import offline; offline.enforce(); import urllib.request, sys\n"
            "try: urllib.request.urlopen('https://example.com', timeout=3)\n"
            "except OSError as e: sys.exit(0 if 'offline' in str(e) else 2)\n"
            "sys.exit(1)")
    assert subprocess.run([sys.executable, "-c", code], timeout=30).returncode == 0
