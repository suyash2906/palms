"""How long the camera exposes its pictures. None of this switches the real one on."""

import numpy as np
import pytest

from palms.camera import Exposure, Frame
from palms.system import Controls


class Room:
    """A camera in a room with ``lamps`` times as much light as an ordinary one in the evening,
    where a picture of 1/64 of a second has a brightness of 40."""

    def __init__(self, lamps):
        self.lamps, self.exposure, self.t, self.changes = lamps, Exposure(), 0.0, []

    def bright(self):
        at = self.exposure.at
        if at is None:                                    # it takes what it needs, up to a limit
            return min(16 + 113 * self.lamps, 129.0)
        return min(16 + 24 * self.lamps * 1.6 ** (at + 6), 255.0)

    def wait(self, seconds, calm=True):
        for _ in range(int(seconds * 30)):
            self.t += 1 / 30
            if self.exposure.see(self.bright(), self.t, calm):
                self.changes.append((round(self.t, 1), self.exposure.at))
        return self


def test_in_a_lit_room_the_pictures_are_short():
    room = Room(1).wait(3600)
    assert room.exposure.at == -6 and not room.changes


def test_in_the_sun_they_are_shorter_still():
    room = Room(30).wait(5)
    assert room.exposure.at < -6 and room.bright() < 150
    many = len(room.changes)
    assert not room.wait(60).changes[many:], "it cannot make up its mind"
    room.lamps = 1.0                                      # the curtains are drawn
    assert room.wait(5, calm=False).exposure.at == -6 and room.bright() > 32


def test_where_it_is_too_dark_the_camera_decides():
    room = Room(0.4).wait(1.5, calm=False)
    assert room.exposure.at is None and room.t < 2
    room.wait(600, calm=False)
    assert room.exposure.at is None, "a hand was in use, and it tried a black picture"


def test_it_tries_again_but_rarely():
    """The camera makes a dim room look like any other, so only trying tells."""
    room = Room(0.6)
    room.bright = lambda: 129.0 if room.exposure.at is None else 28.0
    room.wait(3600)
    tries = [t for t, at in room.changes if at is not None]
    assert 5 <= len(tries) <= 12 and tries[0] > 15
    dark = sum(b - a for (a, at), (b, _) in zip(room.changes, room.changes[1:]) if at is not None)
    assert dark < 10, "and each time it is soon over"


def test_when_the_lamp_is_switched_on_they_get_short_again():
    room = Room(0.3).wait(120)
    assert len(room.changes) == 1, "it is out of light, so there is no point in trying"
    room.lamps = 1.0
    assert room.wait(2).exposure.at == -6
    assert room.wait(3600).exposure.at == -6 and len(room.changes) == 2


@pytest.mark.parametrize("lamps", [1, 4, 20])
def test_the_light_in_the_room_is_told_as_the_camera_would_show_it(lamps):
    """What PALMS says about a dark room must not depend on how short the pictures are."""
    room = Room(lamps).wait(5)
    picture = np.full((64, 64), room.bright(), np.float32)
    frame = Frame(1, 0.0, picture, None, darker=room.exposure.darker)
    assert frame.light() > 120


def test_no_such_camera():
    """Then there is nothing to set, and nothing breaks."""
    controls = Controls(99)
    assert not controls.expose(-6) and not controls.expose(None) and not controls.keep_speed()
    controls.restore()
