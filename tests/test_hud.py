"""The display, drawn but not shown: what is where, and when it is gone again."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from palms.hud import Hud, unit
from palms.view import InHand, Note, View
from tests.test_screens import ABOVE, PANEL, TV

WINDOW, PLACE = 71, (100, 100, 900, 700)                  # on the laptop screen


@pytest.fixture(scope="module", autouse=True)
def qt():
    return QApplication.instance() or QApplication(["PALMS"])


class Stage:
    """A display whose clock and eyes belong to the test. 60 looks a second."""

    def __init__(self):
        self.view, self.t, self.cursor, self.loud = View(screen=PANEL), 99.0, (500, 500), 0.4
        self.windows, self.failed = {WINDOW: PLACE}, []
        self.hud = Hud(ABOVE, lambda: self.view, lambda: self.cursor, self.windows.get,
                       self.failed.append, lambda: self.loud, lambda: self.t)
        self.ring, self.frame, self.card = self.hud._ring, self.hud._frame, self.hud._card

    def go(self, seconds, **view):
        """``view``: what there is to see from now on. Nothing given: the same as before."""
        if view:
            self.view = View(**{"awake": True, "screen": PANEL, **view})
        for _ in range(round(seconds * 60)):
            self.t += 1 / 60
            self.hud._look()
        assert not self.failed
        return self

    def sleep(self, seconds):
        self.view = View(screen=self.view.screen)
        return self.go(seconds)

    def shown(self):
        names = {self.ring: "ring", self.frame: "frame", self.card: "card"}
        for i, (glow, panel) in enumerate(zip(self.hud._glows, self.hud._panels)):
            names.update({glow: f"glow {i}", panel: f"panel {i}"})
        return {names[layer] for layer in self.hud._layers() if layer.isVisible()}


def middle(layer):
    return layer.x() + layer.width() / 2, layer.y() + layer.height() / 2


def inside(layer, screen):
    left, top, right, bottom = ABOVE[screen].rect
    x, y = middle(layer)
    return left <= x - 0.3 * layer.width() and x + 0.3 * layer.width() <= right and \
        top <= y - 0.3 * layer.height() and y + 0.3 * layer.height() <= bottom


def held(to=PANEL, way=(0.0, 0.0), **more):
    return InHand(WINDOW, "Notes", to, way, **more)


def test_all_of_it_grows_with_the_distance():
    assert unit(ABOVE[TV], 2.0) == pytest.approx(2 * unit(ABOVE[TV], 1.0))
    assert unit(ABOVE[PANEL], 1.0) > 1.5 * unit(ABOVE[TV], 1.0)       # its pixels are smaller
    assert unit(ABOVE[TV], 0.1) == unit(ABOVE[TV], 0.6) > 1           # but within reason
    s = Stage().go(0.3, ring="point", metres=0.8)
    near = s.ring.width()
    assert s.go(0.3, ring="point", metres=2.0).ring.width() > 2 * near
    far = s.ring.width()
    assert s.go(0.3, ring="point", metres=2.1).ring.width() == far    # not for a small step


def test_nothing_is_there_at_rest():
    s = Stage().go(1.0)
    assert not s.shown() and s.hud._timer.interval() == 0             # (it was never started)
    s.hud.start()
    s.go(0.3, ring="point", held=held(), thumb="up").sleep(1.0)
    assert not s.shown() and s.hud._timer.interval() == s.hud.SLOW


def test_the_ring_is_around_the_cursor():
    s = Stage().go(0.3, ring="point")
    assert s.shown() == {"ring", f"glow {PANEL}"} and s.ring.seen == 1
    for s.cursor in ((500, 500), (1900, 20), (700, -400)):
        s.go(1 / 60)
        assert middle(s.ring) == pytest.approx(s.cursor, abs=1)
    s.cursor = None                                       # Windows shows its lock screen
    assert "ring" not in s.go(0.4).shown()
    s.cursor = 500, 500
    assert "ring" in s.go(0.2).shown() and "ring" not in s.go(0.4, ring="").shown()


@pytest.mark.parametrize("ring, button", [("point", ""), ("rest", ""), ("scroll", ""), ("zoom", ""), (
    "pinch", "left"), ("pinch", "right"), ("pinch", "middle"), ("hold", "left")])
def test_the_ring_can_show_everything(ring, button):
    s = Stage().go(0.3, ring=ring, button=button)
    picture = s.ring.grab().toImage()
    ink = sum(picture.pixelColor(x, y).alpha() > 60 for x in range(0, picture.width(), 2)
              for y in range(0, picture.height(), 2))
    assert 40 < ink < 0.4 * picture.width() * picture.height() / 4
    assert picture.pixelColor(0, 0).alpha() == 0


def test_a_click_shows_on_it():
    s = Stage().go(0.3, ring="point")
    before = s.ring.grab().toImage()
    s.go(0.1, ring="point", clicked=s.t)
    assert s.ring.grab().toImage() != before
    assert s.go(0.5).ring.grab().toImage() == before


def test_the_screen_looked_at_glows():
    s = Stage().go(0.3, ring="point")
    bright = s.hud._glows[PANEL].seen
    s.go(2.0)
    assert 0.2 < s.hud._glows[PANEL].seen < 0.6 * bright              # it is not in the way
    s.go(1.0, ring="point", screen=TV)
    assert s.shown() == {"ring", f"glow {TV}"}
    # Windows holds back its messages if a window covers a whole screen, like a film does.
    glow, screen = s.hud._glows[TV], ABOVE[TV]
    assert (glow.width(), glow.height()) == (screen.width - 1, screen.height)


def test_a_window_in_the_hand():
    s = Stage().go(0.6, held=held())
    assert s.shown() == {"card", "frame", f"glow {PANEL}"}
    assert (s.frame.x(), s.frame.y()) == PLACE[:2] and s.frame.width() == PLACE[2] - PLACE[0] - 1
    x, y = middle(s.card)
    assert inside(s.card, PANEL) and s.card.width() < 0.5 * ABOVE[PANEL].width
    s.go(0.5, held=held(way=(0.1, 0.05)))                 # it goes where the hand goes
    assert middle(s.card)[0] > x + 100 and middle(s.card)[1] < y - 50
    s.go(0.5, held=held(way=(-2.0, 2.0)))                 # but not out of sight
    assert inside(s.card, PANEL)
    s.go(0.8, screen=TV, held=held(TV))
    assert inside(s.card, TV) and s.shown() == {"card", "frame", f"glow {TV}"}
    assert (s.frame.x(), s.frame.y()) == PLACE[:2]        # there it still is


@pytest.mark.parametrize("side", [1, -1])
def test_thrown_away_it_flies_off_and_can_come_back(side):
    s = Stage().go(0.6, held=held())
    x, _ = middle(s.card)
    s.go(0.12, held=held(thrown=side))
    assert (middle(s.card)[0] - x) * side > 300 and s.card.seen < 0.8
    # Which one will be closed, and what can be done about it.
    assert s.go(0.6).shown() == {"frame", f"glow {PANEL}", f"panel {PANEL}"}
    assert s.hud._panels[PANEL]._note == "Closing Notes. A fist keeps it."

    def covers():
        """How much of the window's middle does not show."""
        picture = s.frame.grab().toImage()
        return picture.pixelColor(picture.width() // 2, picture.height() // 2).alpha() / 255
    assert covers() > 0.7
    s.go(0.6, held=held())
    assert covers() < 0.1
    assert middle(s.card)[0] == pytest.approx(x, abs=2) and s.card.seen == 1
    assert f"panel {PANEL}" not in s.shown()
    s.go(0.8, held=held(thrown=side))
    s.windows.clear()                                     # and closed
    assert s.go(0.5, ring="rest").shown() == {"ring", f"glow {PANEL}"} and not s.card.handle


def test_let_go_it_goes_back_to_its_window():
    s = Stage().go(0.6, held=held(way=(0.2, 0.0)))
    s.windows[WINDOW] = 300, -900, 1100, -300             # by now that is on the other screen
    s.go(0.1, ring="rest", screen=TV)
    assert middle(s.card)[1] < 200 and 0 < s.card.seen < 0.6
    assert s.go(0.5).shown() == {"ring", f"glow {TV}"}


def test_two_fists_show_how_far_they_got():
    wide = [Stage().go(0.6, held=held(pull=pull)).card.width() for pull in (-0.9, 0.0, 0.9)]
    assert wide[0] < 0.8 * wide[1] and wide[2] > 1.3 * wide[1]


def test_a_window_that_shows_no_picture():
    s = Stage()
    s.windows.clear()
    assert s.go(0.5, held=held()).shown() == {"card", f"glow {PANEL}"}


def test_messages():
    s, note = Stage(), Note("Notes is still open. Perhaps it asks about unsaved work.")
    s.hud.tell(note)
    assert s.go(0.3).shown() == {"panel 0", "panel 1"}    # nobody knows where its owner looks
    assert s.go(3.0).shown() == {"panel 0", "panel 1"}    # that much takes a while to read
    assert not s.go(3.0).shown()
    s.go(0.2, ring="point", screen=TV)
    s.hud.tell(note)
    assert f"panel {TV}" in s.go(0.3).shown() and f"panel {PANEL}" not in s.shown()
    panel, screen = s.hud._panels[TV], ABOVE[TV]
    assert panel.width() < screen.width and panel.y() + panel.height() < screen.work[3] - 60
    for text in ("one", "two", "three", "four", "five"):
        s.hud.tell(Note(text, "hand"))
    s.go(0.2)
    assert panel._note == "five"                          # the news, not the old ones


def test_a_message_stays_above_all_else():
    s = Stage().go(0.3, ring="point")
    s.hud.tell(Note("Next track", "next"))
    s.go(0.2)
    order = []
    for name, layer in (("panel", s.hud._panels[PANEL]), ("frame", s.frame), ("card", s.card)):
        layer.raise_ = lambda name=name: order.append(name)
    s.go(0.2, held=held())
    assert {"frame", "card"} <= set(order) and order[-1] == "panel"


@pytest.mark.parametrize("icon", ["play", "next", "previous", "hand", "pause", "!"])
def test_the_signs_differ(icon):
    def picture(name):
        s = Stage()
        s.hud.tell(Note("x", name))
        return s.go(0.3).hud._panels[0].grab().toImage()
    assert all(picture(icon) != picture(other) for other in ("play", "next", "previous", "!")
               if other != icon)


def test_the_volume():
    s = Stage().go(0.3, thumb="up")
    assert f"panel {PANEL}" in s.shown() and s.hud._panels[PANEL]._loud == 0.4
    s.loud = 0.62
    assert s.go(0.1, thumb="leans").hud._panels[PANEL]._loud == 0.62
    s.hud.tell(Note("Next track", "next"))                # a message goes first, except while
    s.go(0.1)                                             # it changes
    assert s.hud._panels[PANEL]._note is None
    s.loud = None                                         # nothing to play it on
    assert f"panel {PANEL}" not in s.go(0.5).shown()


def test_nobody_can_click_on_it():
    for layer in Stage().hud._layers():
        flags = layer.windowFlags()
        for flag in (Qt.WindowTransparentForInput, Qt.WindowDoesNotAcceptFocus, Qt.Tool,
                     Qt.WindowStaysOnTopHint):
            assert flags & flag == flag
        assert layer.testAttribute(Qt.WA_ShowWithoutActivating)


def test_the_screens_are_rearranged():
    s = Stage().go(0.5, ring="point", screen=TV, held=held(TV))
    s.hud.set_screens(ABOVE[:1])
    s.go(0.3)                                             # PALMS still speaks of the other one
    s.go(0.5, ring="point", screen=0)
    assert "glow 0" in s.shown() and len(s.hud._panels) == 1


def test_without_the_display_palms_goes_on():
    s = Stage().go(0.3, ring="point")
    s.hud.start()
    s.view = None
    s.hud._look()
    assert "Traceback" in s.failed[0] and not s.hud._timer.isActive()
    assert not any(layer.isVisible() for layer in s.hud._layers())
