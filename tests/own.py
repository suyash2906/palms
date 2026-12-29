"""The real windows on the screens, but only those that a test opened itself."""

import json
import subprocess
import sys
import time

from palms import system
from palms.windows import OpenWindows


class OwnDesk(system.Desk):
    """Finds no others."""

    mine = set()                                          # the processes they belong to

    def stack(self):
        return [window for window in super().stack() if window.process in self.mine]


class OwnWindows(OpenWindows):
    """PALMS does nothing to any other window with this."""

    found = []

    def __init__(self, say=lambda _text: None):
        super().__init__(say, OwnDesk())

    def top(self, screen):
        window = super().top(screen)
        self.found.append((screen.name, window))
        return window

    def _work(self):
        put = self._jobs.put

        def careful(job):
            if job[0] is not None:
                assert job[0].process in OwnDesk.mine, "that is not one of ours"
            put(job)

        self._jobs.put = careful
        super()._work()


class Pane:
    """tests/pane.py, in a process of its own."""

    def __init__(self, folder, box, kind="plain"):
        self.file = folder / f"pane-{time.time_ns()}.txt"
        self.process = subprocess.Popen(
            [sys.executable, "-m", "tests.pane", str(self.file), kind, *map(str, box)])
        end = time.time() + 20
        while not (self.file.exists() and self.notes("is")):
            assert time.time() < end and self.process.poll() is None
            time.sleep(0.05)
        self.ready = self.notes("ready")[0]
        OwnDesk.mine.add(self.ready["process"])
        time.sleep(0.4)
        if not self.now["active"]:                        # not every system lets a new one get in front
            desk = OwnDesk()
            for window in desk.stack():
                if window.process == self.ready["process"]:
                    desk.to_front(window.handle)
            time.sleep(0.4)

    def notes(self, *what):
        lines = self.file.read_text(encoding="utf-8").splitlines()
        return [n for n in map(json.loads, lines) if not what or n["what"] in what]

    @property
    def now(self):
        return self.notes("is")[-1]

    def close(self):
        self.process.terminate()
        self.process.wait()
        OwnDesk.mine.discard(self.ready["process"])
