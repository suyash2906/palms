"""Which desktop this Linux has, and what other programs of it say by way of D-Bus. That stays
within this computer: see :mod:`palms.offline`."""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Tuple

WAYLAND = bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE") == "wayland"
_CALLED = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
# The first one that fits. Budgie calls itself "Budgie:GNOME".
DESKTOP = next((name for name in ("budgie", "gnome", "kde", "cinnamon", "xfce", "mate", "pantheon",
                                  "lxqt") if name in _CALLED), "")


class NoAnswer(Exception):
    """Nobody is there who could answer, or they would not."""


class Bus:
    """Asks other programs of this session. Each thread needs one of its own."""

    def __init__(self) -> None:
        from jeepney.io.blocking import open_dbus_connection

        try:
            self._connection = open_dbus_connection("SESSION")
        except Exception as problem:                      # there is no bus, or it is out of reach
            raise NoAnswer(str(problem)) from None

    def ask(self, who: str, where: str, what: str, kinds: str = "", *values: Any,
            seconds: float = 2.0) -> Tuple[Any, ...]:
        """``what``: the interface and the method. ``kinds``: those of the values, in the
        short way that D-Bus has for that. Nobody is started who does not run yet."""
        from jeepney import DBusAddress, MessageFlag, MessageType, new_method_call

        interface, method = what.rsplit(".", 1)
        message = new_method_call(DBusAddress(where, who, interface), method, kinds or None, values)
        message.header.flags |= MessageFlag.no_auto_start
        try:
            answer = self._connection.send_and_get_reply(message, timeout=seconds)
        except TimeoutError:
            raise NoAnswer(f"NoReply: {who}") from None
        except (OSError, ConnectionError) as problem:
            raise NoAnswer(f"Broken: {who}: {problem}") from None
        if answer.header.message_type == MessageType.error:
            raise NoAnswer(f"{who}: {answer.body[0] if answer.body else 'refused'}")
        return answer.body

    def hears(self, what: str, seconds: float) -> bool:
        """Whether somebody tells this connection ``what`` within that time."""
        from jeepney import HeaderFields, MessageType

        try:
            news = self._connection.receive(timeout=seconds)
        except TimeoutError:
            return False
        except (OSError, ConnectionError) as problem:
            raise NoAnswer(f"Broken: {problem}") from None
        return news.header.message_type in (MessageType.signal, MessageType.method_call) and \
            news.header.fields.get(HeaderFields.member) == what

    def asked(self, what: str, seconds: float):
        """The next message that calls ``what`` here."""
        from jeepney import HeaderFields, MessageType

        end = time.monotonic() + seconds
        while True:
            try:
                news = self._connection.receive(timeout=max(end - time.monotonic(), 0.001))
            except TimeoutError:
                raise NoAnswer(f"NoReply: {what}") from None
            except (OSError, ConnectionError) as problem:
                raise NoAnswer(f"Broken: {problem}") from None
            if news.header.message_type == MessageType.method_call and \
                    news.header.fields.get(HeaderFields.member) == what:
                return news

    def answer(self, message, words: str) -> None:
        """To what :meth:`asked` returned."""
        from jeepney import new_method_return

        try:
            self._connection.send(new_method_return(message, "s", (words,)))
        except (OSError, ConnectionError) as problem:
            raise NoAnswer(f"Broken: {problem}") from None

    def close(self) -> None:
        self._connection.close()

    @property
    def name(self) -> str:
        """By which others can call this connection."""
        return self._connection.unique_name


_KEEPERS = {"gnome": "org.gnome", "budgie": "org.gnome", "cinnamon": "org.cinnamon",
            "mate": "org.mate", "xfce": "org.xfce"}


class Lock:
    """Whether the screen is locked. The windows are still there then, but nobody sees what
    happens to them. A thread asks for that once a second."""

    on = False

    def __init__(self) -> None:
        threading.Thread(target=self._watch, name="screen lock", daemon=True).start()

    def _watch(self) -> None:
        who = f"{_KEEPERS.get(DESKTOP, 'org.freedesktop')}.ScreenSaver"
        bus = None
        while True:
            try:
                bus = bus or Bus()
                self.on = bool(bus.ask(who, "/" + who.replace(".", "/"), f"{who}.GetActive")[0])
            except NoAnswer:
                self.on = False
                time.sleep(20.0)                          # it has none, or not one that says so
            time.sleep(1.0)
