"""The few keys a hand can press: to change between apps, for music and for the volume.

PALMS never types. These keys belong to the system itself, and it shows what they do.
"""

from __future__ import annotations

from typing import Optional

from palms.system import Cursor


class Keys:
    SHOWN = 0.8                          # seconds that the row of apps stays open for one more

    def __init__(self, real: Cursor) -> None:
        self._real = real
        # Until then the key is down that keeps the row open: Alt, or Command on a Mac.
        self._until: Optional[float] = None

    @property
    def switching(self) -> bool:
        """Whether the row of apps is shown."""
        return self._until is not None

    def switch(self, t: float) -> None:
        """To the app that was used before this one. Again right away: to the one before that."""
        if self._until is None:
            self._real.key("apps", True)
        self._tap("tab")
        self._until = t + self.SHOWN

    def overview(self) -> bool:
        """All windows at a glance. Again: back. False if this system has nothing like that."""
        self.let_go()
        return self._real.overview()

    def media(self, what: str) -> None:
        """"play" (or pause), "next", "previous", "louder" or "quieter"."""
        self._tap(what)

    def tick(self, t: float) -> None:
        if self._until is not None and t >= self._until:
            self.let_go()

    def let_go(self) -> None:
        """Nothing may stay pressed. While the lock screen or a permission prompt is shown
        nobody takes notice, so then this is tried again."""
        if self._until is None:
            return
        self._until = float("-inf")
        if self._real.where() is not None:
            self._real.key("apps", False)
            self._until = None

    def _tap(self, key: str) -> None:
        self._real.key(key, True)
        self._real.key(key, False)
