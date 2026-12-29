"""PALMS never uses the internet once it is set up. This makes sure of it.

The tracking library was chosen, and is tested, for having no internet code in
it (tests/test_local_only.py). This closes the other door: Python's own.
"""

from __future__ import annotations

import socket

# On Linux, programs talk to the desktop by way of a file on this computer. That leads nowhere else.
_WITHIN = getattr(socket, "AF_UNIX", None)
_USUAL = {name: getattr(socket.socket, name) for name in ("connect", "connect_ex", "sendto", "sendmsg")
          if hasattr(socket.socket, name)}


def _refuse(*_args, **_kwargs):
    raise OSError("PALMS runs offline and does not open connections")


def _only_within(usual):
    def guarded(self, *args, **kwargs):
        if _WITHIN is None or self.family != _WITHIN:
            _refuse()
        return usual(self, *args, **kwargs)
    return guarded


def enforce() -> None:
    """Switch off outgoing connections in this process, for good."""
    for name, usual in _USUAL.items():
        setattr(socket.socket, name, _only_within(usual))
    socket.create_connection = _refuse
    socket.getaddrinfo = _refuse
