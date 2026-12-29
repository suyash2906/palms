"""What PALMS says to KDE to move the mouse, with a made-up KDE at the other end of the line."""

import socket
import struct
import sys
import threading

import pytest

from palms.system.fakeinput import FakeInput, NotAllowed

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="Windows only has such a line by "
                                "way of its network, and PALMS keeps off that")
NAME = b"org_kde_kwin_fake_input\0"                       # 24 letters: no padding


class Kde(threading.Thread):
    """Understands just as much of Wayland as it takes, and writes down what it is asked to do."""

    def __init__(self, offers=NAME, version=6):
        super().__init__(daemon=True)
        self.line, self.other = socket.socketpair()
        self.other.settimeout(2.0)
        self.offers, self.version, self.heard = offers, version, []
        self.start()

    def tell(self, whom, what, values):
        message = struct.pack("=II", whom, (8 + len(values)) << 16 | what) + values
        self.line.sendall(message[:5])                    # it may arrive in pieces
        self.line.sendall(message[5:])

    def run(self):
        while True:
            head = self.line.recv(8, socket.MSG_WAITALL)
            if len(head) < 8:
                return
            whom, both = struct.unpack("=II", head)
            long, what = (both >> 16) - 8, both & 0xFFFF
            values = self.line.recv(long, socket.MSG_WAITALL) if long else b""
            assert long % 4 == 0 and len(values) == long
            if (whom, what) == (1, 1):                    # what is there?
                for number, (name, version) in enumerate([(b"wl_seat\0", 9), (self.offers, self.version)]):
                    self.tell(2, 0, struct.pack("=II", 40 + number, len(name)) + name +
                              struct.pack("=I", version))
            elif (whom, what) == (1, 0):                  # has all of that been done?
                self.tell(*struct.unpack("=I", values), 0, struct.pack("=I", 7))
                self.tell(1, 1, values)
            else:
                self.heard.append((whom, what, values))


@pytest.fixture
def kde(monkeypatch):
    def begin(**how):
        kde = Kde(**how)
        monkeypatch.setattr(FakeInput, "_connect", staticmethod(lambda: kde.other))
        return kde, FakeInput()
    return begin


def test_what_it_says(kde):
    kde, hand = kde()
    hand.place(-3.5, 1080.25)
    hand.button(0x110, True)
    hand.button(0x110, False)
    hand.scroll(2.5, -10)
    hand.key(29, True)
    bind, hello, *done = kde.heard
    assert bind == (2, 0, struct.pack("=II", 41, len(NAME)) + NAME + struct.pack("=II", 4, 4))
    assert hello[:2] == (4, 0) and hello[2].startswith(struct.pack("=I", 6) + b"PALMS\0\0\0")
    assert done == [(4, 9, struct.pack("=ii", -896, 276544)),
                    (4, 2, struct.pack("=II", 0x110, 1)), (4, 2, struct.pack("=II", 0x110, 0)),
                    (4, 3, struct.pack("=Ii", 0, -2560)), (4, 3, struct.pack("=Ii", 1, 640)),
                    (4, 10, struct.pack("=II", 29, 1))]


@pytest.mark.parametrize("how", [{"offers": b"something_else\0\0"}, {"version": 3}])
def test_not_allowed(kde, how):
    kde, hand = kde(**how)
    with pytest.raises(NotAllowed):
        hand.try_out()
    assert not kde.heard


def test_kde_started_anew(kde, monkeypatch):
    first, hand = kde()
    hand.place(1, 1)
    first.line.shutdown(socket.SHUT_RDWR)
    second = Kde()
    monkeypatch.setattr(FakeInput, "_connect", staticmethod(lambda: second.other))
    hand.place(2, 2)
    assert second.heard[-1] == (4, 9, struct.pack("=ii", 512, 512))
