"""The few keys that PALMS presses: always in the right order, and none stays down."""

import pytest

from palms.keys import Keys
from tests.test_mouse import Desktop


@pytest.fixture
def keys():
    keys = Keys(Desktop())
    keys.pressed = keys._real.keys
    return keys


def down(pressed):
    """What is held down after all that."""
    held = []
    for note in pressed:
        if note != "overview":
            key, what = note.split()
            held.append(key) if what == "down" else held.remove(key)
    return held


def test_the_app_before(keys):
    keys.switch(1.0)
    assert keys.switching and down(keys.pressed) == ["apps"]
    keys.tick(1.7)
    assert keys.switching
    keys.switch(1.75)                                     # one more, before the row is gone
    keys.tick(2.5)
    assert keys.switching
    keys.tick(2.6)
    assert keys.pressed == ["apps down", "tab down", "tab up", "tab down", "tab up", "apps up"]
    assert not keys.switching
    keys.let_go()
    keys.tick(9.0)
    assert len(keys.pressed) == 6


def test_all_windows(keys):
    keys.overview()
    assert keys.pressed == ["overview"]
    del keys.pressed[:]
    keys.switch(1.0)                                      # that key must not be down any more then
    keys.overview()
    assert keys.pressed.index("apps up") < keys.pressed.index("overview")
    assert not down(keys.pressed)


@pytest.mark.parametrize("what", ["play", "next", "previous", "louder", "quieter"])
def test_media(keys, what):
    keys.media(what)
    assert keys.pressed == [f"{what} down", f"{what} up"]
