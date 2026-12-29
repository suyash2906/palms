"""Placing the screens from the system's layout, and telling which one is looked at."""

import numpy as np
import pytest

from palms.screens import Look, beeps, place, way
from palms.system.kinds import Screen
from tests import fake


def screen(device, name, rect, size, builtin=False, primary=False):
    return Screen(device, name, rect, rect, primary, builtin, size)


LAPTOP = screen(r"\\.\DISPLAY1", "Laptop screen", (0, 0, 1920, 1080), (344, 193), True, True)


def tv(rect):
    return screen(r"\\.\DISPLAY2", "Big TV", rect, (698, 392))


# A TV straight above a laptop.
ABOVE = place([tv((0, -1080, 1920, 0)), LAPTOP])
TV, PANEL = 0, 1


def test_layout_becomes_real_positions():
    assert ABOVE[PANEL].centre_mm == (0, -96.5)          # just below the camera
    assert ABOVE[TV].centre_mm == (0, 196)               # just above it
    left = place([tv((-1920, 0, 0, 1080)), LAPTOP])
    assert left[0].centre_mm[0] == -(344 + 698) / 2
    right = place([LAPTOP, tv((1920, 0, 3840, 1080))])
    assert right[1].centre_mm[0] == (344 + 698) / 2
    below = place([LAPTOP, tv((0, 1080, 1920, 2160))])
    assert below[1].centre_mm[1] < -193


def test_which_way_the_other_one_is():
    right, below = tv((1920, 0, 3840, 1080)), tv((0, 1080, 1920, 2160))
    for other, there, back in ((tv((-1920, 0, 0, 1080)), "left", "right"), (right, "right", "left"),
                               (tv((0, -1080, 1920, 0)), "up", "down"), (below, "down", "up")):
        one, other = place([LAPTOP, other])
        assert way(one, other) == there and way(other, one) == back
        assert beeps([one, other]) == (([0, 1], "upper", "lower") if there == "up" else
                                       ([1, 0], "upper", "lower") if there == "down" else
                                       ([0, 1], "right", "left") if there == "right" else
                                       ([1, 0], "right", "left"))
    assert beeps(place([right, tv((-1920, 0, 0, 1080)), LAPTOP]))[0] == [1, 0, 0.5]
    assert beeps(place([LAPTOP]))[0] == [0]


def test_pixels_become_positions_on_the_right_screen():
    assert ABOVE[TV].point_mm(960, -540) == (0, 196)
    x, y = ABOVE[TV].point_mm(0, -1080)                  # top-left corner
    assert x == pytest.approx(-349) and y == pytest.approx(392)


def looks(screens, target, metres, rng, n=1, gap=0.0, **person):
    """Readings of someone looking around the middle of a screen."""
    s = screens[target]
    out = []
    for _ in range(n):
        x = s.centre_mm[0] + rng.uniform(-.35, .35) * s.size_mm[0]
        y = s.centre_mm[1] + rng.uniform(-.35, .35) * s.size_mm[1] + gap * (target == TV)
        out.append((fake.face(metres, (x, y), rng=rng, **person), (x, y - gap * (target == TV))))
    return out


def desktop(s, mm):
    return (s.rect[0] + ((mm[0] - s.centre_mm[0]) / s.size_mm[0] + .5) * s.width,
            s.rect[1] + (.5 - (mm[1] - s.centre_mm[1]) / s.size_mm[1]) * s.height)


def accuracy(look, screens, metres, rng, **kw):
    """Share of looks judged right, each averaged over a third of a second."""
    good = 0
    for i in range(200):
        target = i % 2
        s = screens[target]
        point = (s.centre_mm[0], s.centre_mm[1] + kw.get("gap", 0) * (target == TV))
        person = {k: v for k, v in kw.items() if k != "gap"}
        faces = [fake.face(metres, point, rng=rng, **person) for _ in range(5)]
        aim = np.mean([look.direction(f) for f in faces], axis=0)
        good += look.guess(faces[-1], aim)[0] == target
    return good / 200


def test_a_perfect_reading_needs_no_learning():
    rng = np.random.default_rng(1)
    for metres in (0.6, 1, 2, 3):
        assert accuracy(Look(ABOVE), ABOVE, metres, rng) == 1.0


@pytest.mark.parametrize("metres,least", [(1, .99), (2, .97), (3, .9)])
def test_clicks_teach_it_one_persons_habits(metres, least):
    """A real face is misread by a few degrees, always the same way; the head
    does only part of the turning; and the TV hangs 20 cm higher than assumed."""
    rng = np.random.default_rng(7)
    person = dict(wrong=(-4.0, 11.0), noise=1.5, head_share=0.8, gap=200.0)
    look = Look(ABOVE)
    before = accuracy(look, ABOVE, metres, rng, **person)
    for i in range(30):
        far = rng.uniform(0.8, 3.5)
        for face, point in looks(ABOVE, i % 2, far, rng, **person):
            look.learn(face, *desktop(ABOVE[i % 2], point))
    after = accuracy(look, ABOVE, metres, rng, **person)
    assert after >= least, f"{metres} m: {before:.0%} before, {after:.0%} after"


def test_it_switches_only_after_a_steady_look():
    look, t = Look(ABOVE), 0.0
    look.current = PANEL
    for _ in range(10):
        t += 1 / 15
        look.update(fake.face(1.5, (0, -96), t=t), t)
    assert look.current == PANEL and look.facing
    t += 1 / 15                                          # a glance is not enough
    look.update(fake.face(1.5, (0, 220), t=t), t)
    assert look.current == PANEL
    for _ in range(12):
        t += 1 / 15
        look.update(fake.face(1.5, (0, 220), t=t), t)
    assert look.current == TV


def test_looking_away_is_not_looking_at_a_screen():
    look = Look(ABOVE)
    for i in range(10):
        look.update(fake.face(1.5, (2500, 0), t=i / 15), i / 15)
    assert not look.facing


def test_what_it_learned_is_kept_for_this_layout_only(tmp_path):
    rng, file = np.random.default_rng(2), tmp_path / "look.json"
    look = Look(ABOVE, file)
    for face, point in looks(ABOVE, TV, 2, rng, 20, wrong=(0, 8)):
        look.learn(face, *desktop(ABOVE[TV], point))
    look.save()
    face = fake.face(2, (0, 0))
    assert np.allclose(Look(ABOVE, file).direction(face), look.direction(face))
    side = place([LAPTOP, tv((1920, 0, 3840, 1080))])
    assert np.allclose(Look(side, file).direction(face), Look(side).direction(face))


def watch(look, seconds, up, t, metres=2.1, rng=None, right=0.0):
    """Readings, 15 a second, of a head pitched to ``up`` degrees: a number, or one at each moment."""
    seen = []
    for i in range(int(seconds * 15)):
        t += 1 / 15
        angle = up(i / 15) if callable(up) else up
        f = fake.face(metres, (0, 0), t=t)
        f.head = (right + rng.normal(0, 0.5), angle + rng.normal(0, 0.5))
        look.update(f, t)
        seen.append(look.current)
    return t, seen


def test_a_sinking_head_is_not_a_look_at_the_laptop():
    """From 2.1 m a head turned to the TV reads some 17 degrees up, and to the laptop 2. But
    whoever works on the TV sinks into the chair, and half a minute later it reads 7."""
    rng = np.random.default_rng(2)
    look, t = Look(ABOVE), 0.0
    for up, screen in ((17, TV), (2.5, PANEL), (15, TV), (3, PANEL), (13, TV)):
        t, seen = watch(look, 2.0, up, t, rng=rng)
        assert seen[-1] == screen
    t, seen = watch(look, 25, lambda s: 13 - 6 * min(s / 20, 1), t, rng=rng)
    assert set(seen) == {TV}
    t, seen = watch(look, 3, 5.0, t, rng=rng)             # a small move down, still on the TV
    assert set(seen) == {TV}
    t, seen = watch(look, 2, 14, t, rng=rng)              # sits up again
    assert set(seen) == {TV}
    t, seen = watch(look, 12, lambda s: 14 - 5 * min(s / 8, 1), t, rng=rng)
    t, seen = watch(look, 1.5, 2, t, rng=rng)             # and really looks down at the laptop
    assert seen[-1] == PANEL and seen.index(PANEL) <= 8   # noticed within about half a second


def test_someone_who_comes_back_is_judged_afresh():
    rng = np.random.default_rng(3)
    look = Look(ABOVE)
    t, seen = watch(look, 3, 16, 0.0, rng=rng)
    assert seen[-1] == TV
    t, seen = watch(look, 2, 2, t + 60, rng=rng)
    assert seen[-1] == PANEL


def test_the_user_can_overrule_it():
    """Pushing the cursor over an edge says where the user really looks. The same
    misreading must then not send it back, nor spoil the next look."""
    rng = np.random.default_rng(4)
    look = Look(ABOVE)
    t, seen = watch(look, 3, 5.5, 0.0, rng=rng)           # a very low head, but on the TV
    assert seen[-1] == PANEL
    look.told(TV)
    t, seen = watch(look, 5, 5.5, t, rng=rng)
    assert set(seen) == {TV}
    t, seen = watch(look, 2, -3, t, rng=rng)
    assert seen[-1] == PANEL
    t, seen = watch(look, 2, 5.5, t, rng=rng)
    assert seen[-1] == TV
