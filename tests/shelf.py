"""Stands in for the windows of other programs."""

from palms.system.kinds import Window


class Shelf:
    def __init__(self, on=None):
        self.on = on or {}                                # the top window of each screen, by name
        self.did = []                                     # (what, title), and where to
        self.locked = None                                # one that runs as administrator

    def top(self, screen):
        title = self.on.get(screen.name)
        return Window(sum(map(ord, title)), 1, title) if title else None

    def close(self, window):
        self.did.append(("closed", window.title))

    def carry(self, window, _screens, to):
        self.did.append(("carried", window.title, to.name))

    def maximise(self, window):
        self.did.append(("maximised", window.title))

    def minimise(self, window):
        self.did.append(("minimised", window.title))

    def where(self, _handle):
        return 100, 100, 900, 700

    def barred(self, _at):
        return self.locked

    def finish(self, seconds=1.0):
        pass
