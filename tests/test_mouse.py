"""The real cursor follows PALMS, and PALMS makes way for the real mouse."""

import time

import numpy as np
import pytest

from palms.mouse import Mouse
from palms.pointer import Pointer
from tests.test_screens import ABOVE


class Desktop:
    """Stands in for the system, which carries out a move ``behind`` ticks later."""

    def __init__(self, behind=0):
        self.at, self.queue, self.behind, self.moves, self.ticks = (400, 300), [], behind, [], 0
        self.did = []                                     # (what, where): "left down", "left up"...
        self.before = []                                  # how many moves came before each
        self.wheeled, self.natural = [], True             # (forwards, right) each time
        self.keys, self.zoomed = [], []                   # "apps down", "tab down"...; notches

    def place(self, x, y):
        self.moves.append((x, y))
        self.queue.append((self.ticks + self.behind, (x, y)))
        self._catch_up()

    def where(self):
        self.ticks += 1
        self._catch_up()
        return self.at

    def button(self, name, down):
        self.did.append((f"{name} {'down' if down else 'up'}", self.at))
        self.before.append(len(self.moves))

    def twice(self):
        return 0.5

    def wheel(self, forwards, right):
        self.wheeled.append((forwards, right))

    def follows(self):
        return self.natural

    def key(self, key, down):
        self.keys.append(f"{key} {'down' if down else 'up'}")

    def overview(self):
        self.keys.append("overview")
        return True

    def zoom(self, forwards):
        self.zoomed.append(forwards / 120)

    def _catch_up(self):
        while self.queue and self.queue[0][0] <= self.ticks:
            self.at = self.queue.pop(0)[1]


def point(pointer, mouse, start, seconds, speed):
    """The hand goes right at ``speed``, 30 pictures and 120 mouse moves a second."""
    for i in range(int(seconds * 120)):
        t = start + i / 120
        if i % 4 == 0:
            pointer.move((speed / 30, 0), t)
        mouse.tick(t)
    return start + seconds


@pytest.fixture
def both():
    desktop = Desktop()
    pointer = Pointer(ABOVE)
    return desktop, pointer, Mouse(pointer, desktop)


def test_it_starts_where_the_cursor_is_and_follows(both):
    desktop, pointer, mouse = both
    mouse.take()
    assert pointer.place == (400, 300)
    point(pointer, mouse, 0.0, 1.0, 0.2)
    assert desktop.at[0] > 900 and desktop.at[1] == 300
    steps = [b[0] - a[0] for a, b in zip(desktop.moves, desktop.moves[1:])]
    assert max(steps) < 25 and min(steps) >= 0            # glides, 30 pictures a second or not


@pytest.mark.parametrize("behind", [0, 1, 3])
def test_a_slow_system_is_not_taken_for_a_hand_on_the_mouse(behind):
    desktop, pointer = Desktop(behind), Pointer(ABOVE)
    mouse = Mouse(pointer, desktop)
    mouse.take()
    point(pointer, mouse, 0.0, 1.0, 0.5)
    assert not mouse.aside


def test_the_real_mouse_wins_at_once(both):
    desktop, pointer, mouse = both
    mouse.take()
    t = point(pointer, mouse, 0.0, 0.5, 0.2)
    desktop.at = (800, 700)                               # the user moves the mouse
    count = len(desktop.moves)
    t = point(pointer, mouse, t, 1.4, 0.2)
    assert len(desktop.moves) == count and mouse.aside
    desktop.at = (820, 720)                               # and again: that much longer
    t = point(pointer, mouse, t, 1.4, 0.2)
    assert len(desktop.moves) == count
    point(pointer, mouse, t, 0.5, 0.2)
    assert desktop.moves[count][1] == 720 and abs(desktop.moves[count][0] - 820) < 25
    assert not mouse.aside


def test_it_leaves_the_cursor_alone_when_told_to_rest(both):
    desktop, pointer, mouse = both
    mouse.start()
    mouse.take()
    pointer.move((0, 0), 0.0)
    pointer.adopt(500, 500)
    time.sleep(0.1)
    assert desktop.at == (500, 500)
    mouse.rest()
    count = len(desktop.moves)
    pointer.adopt(900, 900)
    time.sleep(0.1)
    assert len(desktop.moves) == count
    mouse.stop()
    assert not mouse._thread.is_alive()


def test_the_lock_screen_does_no_harm(both):
    desktop, pointer, mouse = both
    desktop.where = lambda: None                          # the system does not say
    mouse.take()
    point(pointer, mouse, 0.0, 0.2, 0.2)
    assert not desktop.moves


def scroll(mouse, start, seconds, right, up):
    """The page goes on by that many metres a second."""
    for i in range(int(seconds * 120)):
        t = start + i / 120
        if i % 4 == 0:
            mouse.page.move((right / 30, up / 30), t)
        mouse.tick(t)
    return start + seconds


def test_the_wheel_turns_as_far_as_the_page_goes(both):
    desktop, pointer, mouse = both
    mouse.take()
    scroll(mouse, 0.0, 1.0, 0, 0.2)                       # hand up: the page goes up with it
    forwards, right = np.sum(desktop.wheeled, axis=0)
    assert right == 0 and max(abs(a) for a, _ in desktop.wheeled) < 60       # smoothly
    mouse.rest()
    assert abs(np.sum(desktop.wheeled, axis=0)[0] - 1.2 * mouse.page.place[1]) <= 1
    assert forwards < -500 and desktop.at == (400, 300)   # the cursor stays


@pytest.mark.parametrize("natural", [True, False])
def test_pages_go_the_way_the_touchpad_is_set(both, natural):
    desktop, pointer, mouse = both
    desktop.natural = natural
    mouse.take()
    t = scroll(mouse, 0.0, 0.7, 0, -0.2)
    forwards = np.sum(desktop.wheeled, axis=0)[0]
    assert (forwards > 300) if natural else (forwards < -300)
    desktop.wheeled.clear()
    mouse.page.pause()
    scroll(mouse, t, 0.7, 0.2, 0)
    right = np.sum(desktop.wheeled, axis=0)[1]
    assert (right < -300) if natural else (right > 300)


def test_the_wheel_rests_while_the_real_mouse_is_in_use(both):
    desktop, pointer, mouse = both
    mouse.take()
    t = scroll(mouse, 0.0, 0.5, 0, 0.2)
    desktop.at = (800, 700)
    count = len(desktop.wheeled)
    t = scroll(mouse, t, 1.4, 0, 0.2)
    assert len(desktop.wheeled) == count and mouse.aside
    scroll(mouse, t, 0.3, 0, 0.0)
    assert abs(np.sum(desktop.wheeled[count:], axis=0, initial=0).sum()) < 60     # nor is it made up for


def test_a_button_is_let_go_even_after_the_lock_screen(both):
    """While that is shown, nobody takes input from PALMS."""
    desktop, pointer, mouse = both
    mouse.take()
    assert mouse.press("left")
    shown, desktop.where = desktop.where, lambda: None
    mouse.release()
    mouse.rest()
    mouse.start()
    time.sleep(0.4)
    assert [what for what, _ in desktop.did] == ["left down"] and not mouse.held
    desktop.where = shown
    time.sleep(0.4)
    assert [what for what, _ in desktop.did] == ["left down", "left up"]
    mouse.stop()
