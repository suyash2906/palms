"""Start PALMS, or one of its helpers.

    palms                 run PALMS
    palms practice        learn the gestures, on windows made for that (15 minutes)
    palms range-check     measure how well it sees you, 1 and 2 m
    palms delay           measure how late the camera is (30 seconds)
    palms setup           fetch the tracking models, and put PALMS in the menu (once, online)
    palms remove          take it out of the menu again, before you delete its folder

"palms" is palms.bat on Windows, and ./palms.sh elsewhere.
"""

from __future__ import annotations

import argparse
import queue
import signal
import sys
import threading
import time
import traceback
from typing import Any, Callable, Optional, Tuple

from palms import system
from palms.view import Note

HELLO = f"""PALMS is on. Hold up an open hand to wake it, lower your hand to stop.

    point              moves the cursor, on the screen you look at
    thumb + index      click. Twice: double-click. Hold, or move: drag
    thumb + middle     briefly, with the other fingers up: right-click
    thumb + ring       briefly, with the little finger up: middle-click
    two fingers up     scroll
    open hand          does nothing, so you can bring your arm back. Swiped sideways: to
                       the app before this one. Swiped up: all windows

    open hand, then    hold the top window of the screen you look at. Then
    make a fist          throw it aside, open on the way: close it. A fist at once: keep it
                         look at the other screen and open your hand: put it there
                         a second fist too, pull apart or push together: large or away
    both hands pinch   zoom: pull apart or push together
    thumbs-up          show it and take it away: play or pause. Lean it over: volume.
                       Flick it sideways: next track, or the one before

{system.PAUSE} pauses PALMS and turns the camera off. Again: it goes on. A click on the icon of
PALMS by the clock does the same. Closing this window, or Ctrl+C in it, ends PALMS.
"""


NAME = "PALMS"                                            # a running PALMS is known by it


def main() -> int:
    parser = argparse.ArgumentParser(prog="palms", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", default="run",
                        choices=("run", "practice", "range-check", "delay", "setup", "remove"))
    parser.add_argument("--at", type=int, nargs="+", metavar="M",
                        help="range-check: only these distances, in metres; practice: from there")
    parser.add_argument("--only", nargs="+", metavar="GESTURE", default=(),
                        help="practice: only these, such as click, throw or swipe")
    args = parser.parse_args()

    if args.command == "setup":
        from palms import config, models
        failed = models.fetch()
        if not failed:
            print(system.put_in_menu(config.ROOT))
        return failed
    if args.command == "remove":
        from palms import config
        system.take_out_of_menu()
        print(f"PALMS is not in the menu any more. All the rest of it is in {config.ROOT}: "
              "delete that folder, and nothing is left.")
        return 0

    system.prepare()
    try:
        missing = system.missing()
    except KeyboardInterrupt:
        return 1
    if missing:
        print(missing)
        return 1
    if args.command == "practice":
        from palms import practice
        return practice.main(args.only, args.at and args.at[0])
    if args.command == "range-check":
        from palms import rangecheck
        return rangecheck.main(args.at or rangecheck.DISTANCES)
    if args.command == "delay":
        from palms import rangecheck
        return rangecheck.delay()
    return run()


def run(feed=None, ended: Optional[threading.Event] = None, kind=None) -> int:
    """PALMS itself, until ``ended`` is set, by Ctrl+C, from its icon or by closing its window.
    A test gives it another ``feed`` than the camera, and the practice another ``kind`` of
    :class:`Palms`."""
    from palms import config, offline

    system.prepare()
    offline.enforce()
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    over = system.alone(NAME)                             # two of these would fight over the cursor
    if over is None:
        print("PALMS is running already.")
        return 1
    ended, tidy = ended or threading.Event(), threading.Event()
    undo = system.when_closed(ended, tidy)
    interrupted = signal.signal(signal.SIGINT, lambda *_: ended.set())             # Ctrl+C
    qt = QApplication.instance() or QApplication(["PALMS"])
    qt.setQuitOnLastWindowClosed(False)
    system.introduce(qt)
    qt.setWindowIcon(QIcon(str(config.ROOT / "palms.ico")))
    palms = (kind or Palms)(feed, ended)

    def tick() -> None:
        if ended.is_set():
            qt.quit()
        else:
            palms.tick()

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(100)
    try:
        qt.exec()
    finally:
        timer.stop()
        palms.close()
        over()
        tidy.set()
        undo()
        signal.signal(signal.SIGINT, interrupted)
    return 0


class Palms:
    """All the parts of PALMS, and what holds them together."""

    HELLO = HELLO

    def __init__(self, feed, ended: threading.Event, mouse=None, windows=None) -> None:
        """``mouse``, ``windows``: what it uses instead of the real ones."""
        from palms import config
        from palms.gestures import Control
        from palms.hud import Hud
        from palms.mouse import Mouse
        from palms.pointer import Pointer
        from palms.screens import Look, layout, read_screens
        from palms.tracker import Feed
        from palms.tray import Tray
        from palms.windows import OpenWindows

        system.full_speed()
        settings, screens = config.read(), read_screens()
        self._layout, self._read_screens = layout, read_screens
        self.voice = _Voice()
        self.paused = False
        self._heard = False                              # the camera has sent something
        self._mouse = Mouse(Pointer(screens, settings.speed), mouse,
                            scroll=settings.scroll).start()
        self._windows = windows or OpenWindows(self.say)
        self.control = Control(Look(screens, config.DATA / "look.json"), self._mouse.pointer,
                               self._mouse, self._windows, self.say)
        self._hud = Hud(screens, self.control.view, self._mouse.real.where,
                        self._windows.where, self.say).start()
        self.voice.show = self._hud.tell
        self._key = system.PauseKey(self.pause).start()
        self._tray = Tray(self.pause, ended.set, self._key.NAME if self._key.works else "")
        self._camera = _Camera(lambda: (feed or Feed)(self._see, self._trouble, **settings.feed),
                               self._off)
        self.say(self.HELLO)
        if not self._key.works:
            self.say(Note(f"Another program uses {self._key.NAME} already. "
                          "Pause PALMS from its icon by the clock."))
        self._camera.turn(True)
        self._shown = self._changed = layout()
        self._asked = time.monotonic()

    def say(self, text: str) -> None:
        self.voice.say(text)

    # -- what the camera sends, from a thread of its own ----------------------
    def _see(self, observation) -> None:
        if self.paused:
            return
        try:
            self.control.see(observation)
        except Exception:                                 # whatever it is: let go, and go on
            self.voice.trouble(traceback.format_exc(), "Something went wrong. PALMS goes on.")
            try:
                self.control.sleep("something went wrong")
            finally:
                self._mouse.rest()
        else:
            self.voice.fine()
            if not self._heard:
                self._heard = True
                self.say(Note("PALMS is ready. Hold up an open hand.", "hand"))

    def _trouble(self, text: str) -> None:
        if not self.paused:
            self._heard = False                          # so it says when it is ready again
            self.voice.trouble(text, text)

    # -- ten times a second ---------------------------------------------------
    def tick(self) -> None:
        self.control.check(time.perf_counter())
        self._tray.show(*self._state())
        if time.monotonic() - self._asked < 1.0:
            return
        # A screen that goes on or off takes the system a moment to settle.
        self._asked, before, self._changed = time.monotonic(), self._changed, self._layout()
        if self._changed != self._shown and self._changed == before and self._changed:
            self._shown, screens = self._changed, self._read_screens()
            self.control.set_screens(screens)
            self._hud.set_screens(screens)

    def _state(self) -> Tuple[str, str]:
        """For the icon: see :attr:`palms.tray.Tray.SAYS`."""
        trouble = self.voice.wrong or self.control.trouble
        if self.paused:
            return "paused", "" if self._camera.on else _OFF
        return ("trouble", trouble) if trouble else ("in use", "") if self.control.awake else \
            ("ready" if self._heard else "starting", "")

    # -- pausing and ending ---------------------------------------------------
    def pause(self) -> None:
        """Pause, with the camera off, or go on. From any thread."""
        self.paused = not self.paused
        if self.paused:
            self.control.stop("PALMS is paused")
            self.voice.fine()
            self.say(Note("Paused", "pause"))
        else:
            self._heard = False
            self.say(Note("PALMS starts again", "hand"))
        self._camera.turn(not self.paused)

    def _off(self) -> None:
        """The camera is off now."""
        if self.paused:
            self.say(Note(_OFF, "pause"))

    def close(self) -> None:
        self.control.stop("PALMS is closing")
        self._key.stop()
        self._tray.close()
        self._hud.close()
        self._mouse.stop()
        self._windows.finish()
        self._camera.finish()
        self.voice.finish()


_OFF = "Paused. The camera is off"


class _Camera:
    """The tracker with its camera, which can be switched off and on again. To put a camera
    back takes a moment, so a thread does that. It tells ``off`` when that is done."""

    def __init__(self, feed: Callable[[], Any], off: Callable[[], None]) -> None:
        self._new, self._off = feed, off
        self.on = False
        self._wanted: Optional[bool] = False              # None: for good
        self._news = threading.Event()
        self._thread = threading.Thread(target=self._work, name="camera", daemon=True)
        self._thread.start()

    def turn(self, on: Optional[bool]) -> None:
        self._wanted = on
        self._news.set()

    def finish(self) -> None:
        self.turn(None)
        self._thread.join(timeout=6.0)

    def _work(self) -> None:
        feed, wanted = None, False
        while wanted is not None:
            self._news.wait()
            self._news.clear()
            wanted = self._wanted
            if wanted and feed is None:
                feed, self.on = self._new().start(), True
            elif not wanted and feed is not None:
                feed.stop()
                feed, self.on = None, False
                self._off()


class _Voice:
    """Prints what PALMS has to say, from a thread of its own. Windows, say, holds up whoever
    prints while something in the window is selected, and that must not be the mouse.
    A :class:`palms.view.Note` is shown on the screen as well."""

    def __init__(self) -> None:
        self._lines: queue.Queue = queue.Queue(maxsize=200)
        self._trouble = self.wrong = ""                   # in full, and in a few words
        self.show: Callable[[Note], None] = lambda _note: None
        threading.Thread(target=self._print, name="voice", daemon=True).start()

    def say(self, text: str) -> None:
        if isinstance(text, Note):
            self.show(text)
        try:
            self._lines.put_nowait(f"{time.strftime('%H:%M:%S')} {text}")
        except queue.Full:
            pass

    def trouble(self, text: str, brief: str) -> None:
        """Something that may be reported over and over. Once is enough, while it lasts."""
        if text != self._trouble:
            self._trouble, self.wrong = text, brief
            self.show(Note(brief))
            self.say(text)

    def fine(self) -> None:
        self._trouble = self.wrong = ""

    def _print(self) -> None:
        while True:
            line = self._lines.get()
            try:
                print(line, flush=True)
            except (OSError, ValueError):
                pass                                      # the window is gone
            self._lines.task_done()

    def finish(self, seconds: float = 1.0) -> None:
        """Wait until everything is printed, but not for long."""
        end = time.monotonic() + seconds
        while self._lines.unfinished_tasks and time.monotonic() < end:
            time.sleep(0.01)


if __name__ == "__main__":
    sys.exit(main())
