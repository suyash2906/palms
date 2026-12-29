"""Moves the mouse and presses its buttons and some keys on KDE, in the way that KDE itself has for
that: ``org_kde_kwin_fake_input``, a part of its Wayland protocol. KDE grants it to programs whose
entry in the menu asks for it, see :func:`palms.system.kde.missing`.

Wayland is a socket on this computer. Every message on it is the number of an object, then its own
length and what to do, and then the values, each in 4 bytes or a multiple of that.
"""

from __future__ import annotations

import os
import socket
import struct
import threading
from typing import Iterator, Optional, Tuple

_WANTED = "org_kde_kwin_fake_input"
_DISPLAY, _REGISTRY, _DONE, _INPUT = 1, 2, 3, 4           # the numbers of the objects here
# What can be asked of _INPUT.
_AUTHENTICATE, _BUTTON, _SCROLL, _PLACE, _KEY = 0, 2, 3, 9, 10
_VERSION = 4                                              # the first one that knows keys


class NotAllowed(Exception):
    """There is no Wayland here, or it does not offer this to PALMS."""


def _text(words: str) -> bytes:
    raw = words.encode() + b"\0"
    return struct.pack("=I", len(raw)) + raw + b"\0" * (-len(raw) % 4)


def _parts(share: float) -> int:
    """Wayland counts in 256ths."""
    return round(share * 256)


class FakeInput:
    """Any thread may use it. Each call returns when KDE has done it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._socket: Optional[socket.socket] = None

    def try_out(self) -> None:
        """Raises :class:`NotAllowed` if KDE does not offer this to PALMS."""
        with self._lock:
            try:
                self._begin()
                self._wait()
            except OSError as problem:
                raise NotAllowed(str(problem)) from None
            finally:
                self._end()

    def place(self, x: float, y: float) -> None:
        self._do(_PLACE, struct.pack("=ii", _parts(x), _parts(y)))

    def button(self, code: int, down: bool) -> None:
        self._do(_BUTTON, struct.pack("=II", code, down))

    def key(self, code: int, down: bool) -> None:
        self._do(_KEY, struct.pack("=II", code, down))

    def scroll(self, right: float, down: float) -> None:
        for axis, far in ((0, down), (1, right)):
            if far:
                self._do(_SCROLL, struct.pack("=Ii", axis, _parts(far)))

    def _do(self, what: int, values: bytes) -> None:
        with self._lock:
            for again in (True, False):                   # KDE may have started anew meanwhile
                try:
                    if self._socket is None:
                        self._begin()
                    self._send(_INPUT, what, values)
                    self._wait()
                    return
                except OSError as problem:
                    self._end()
                    if not again:
                        raise NotAllowed(str(problem)) from None

    # -- the protocol -------------------------------------------------------
    @staticmethod
    def _connect() -> socket.socket:
        line = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        line.settimeout(2.0)
        line.connect(os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""),
                                  os.environ.get("WAYLAND_DISPLAY") or "wayland-0"))
        return line

    def _begin(self) -> None:
        self._socket, self._rest = self._connect(), b""
        self._send(_DISPLAY, 1, struct.pack("=I", _REGISTRY))
        offered = [(number, version) for number, name, version in self._wait() if name == _WANTED]
        if not offered or offered[0][1] < _VERSION:
            self._end()
            raise NotAllowed("KDE does not offer it.")
        self._send(_REGISTRY, 0, struct.pack("=I", offered[0][0]) + _text(_WANTED) +
                   struct.pack("=II", _VERSION, _INPUT))
        self._send(_INPUT, _AUTHENTICATE, _text("PALMS") + _text("It follows your hand."))

    def _end(self) -> None:
        if self._socket:
            self._socket.close()
        self._socket = None

    def _send(self, whom: int, what: int, values: bytes = b"") -> None:
        self._socket.sendall(struct.pack("=II", whom, (8 + len(values)) << 16 | what) + values)

    def _wait(self) -> list:
        """Until KDE has done all of the above. Returns what it offers: (number, name, version)."""
        self._send(_DISPLAY, 0, struct.pack("=I", _DONE))
        offered = []
        for whom, what, values in self._heard():
            if whom == _DISPLAY and what == 0:
                raise OSError("KDE did not understand PALMS.")
            if whom == _DISPLAY and what == 1 and values == struct.pack("=I", _DONE):
                return offered                            # that number is free again
            if whom == _REGISTRY and what == 0:
                number, long = struct.unpack_from("=II", values)
                name = values[8:8 + long - 1].decode()
                offered.append((number, name, struct.unpack("=I", values[-4:])[0]))
        raise OSError("KDE is gone.")

    def _heard(self) -> Iterator[Tuple[int, int, bytes]]:
        while True:
            while len(self._rest) >= 8:
                whom, both = struct.unpack_from("=II", self._rest)
                long = max(both >> 16, 8)
                if len(self._rest) < long:
                    break
                message, self._rest = self._rest[8:long], self._rest[long:]
                yield whom, both & 0xFFFF, message
            more = self._socket.recv(65536)
            if not more:
                return
            self._rest += more
