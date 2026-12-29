"""The tracker keeps hold of a hand: still, folded, quick and thrown.

Found anew in each picture, a still fist gets lost in every other one, and a
moving hand nearly always. A solid virtual hand shows the same, so it stands
guard here. Everything runs in step, so the result does not depend on the PC.
"""

from dataclasses import replace

import cv2
import numpy as np
import pytest

from palms.shapes import Shape, classify, measure
from palms.tracker import KNUCKLES, Tracker, _Track, hand_length
from tests import fake, virtual
from tests.virtual import FIST, PALM


class InStep:
    """Stands in for the threads: searches and faces arrive two pictures late."""

    def __init__(self):
        self.now = 0

    def submit(self, job, *args):
        late = {"_follow": 0, "_feel": 4}.get(job.__name__, 2)          # pictures
        value, ready = job(*args), self.now + late
        return type("Later", (), {"done": lambda _: self.now >= ready, "result": lambda _: value})()


def watch(metres, moves):
    """Play ``moves``, [(world, place, speed)], at 30 a second. What was seen of each."""
    room, tracker = virtual.Room(metres), Tracker()
    tracker._pool.shutdown()
    tracker._pool = InStep()
    tracker._see_face = lambda frame, _last: room.face(frame.t)
    out = []
    for i, (world, at, speed) in enumerate(moves):
        tracker._pool.now = i
        frame, true = room.frame(10 + i / 30, world, at, speed)
        hands = tracker.process(frame).hands
        off = [np.linalg.norm((h.px - true)[list(KNUCKLES)].mean(0)) / room.scale for h in hands]
        out.append((hands[int(np.argmin(off))], min(off)) if hands else (None, None))
    return out


def still(world, n, at=(-.2, .15)):
    return [(world, at, (0, 0))] * n


def slide(world, start, stop, n):
    """From one place to another, speeding up and slowing down."""
    s = np.linspace(0, 1, n)
    path = np.array(start) + np.outer(s * s * (3 - 2 * s), np.subtract(stop, start))
    return [(world, at, v) for at, v in zip(path, np.gradient(path, axis=0) * 30)]


@pytest.mark.parametrize("metres", [1.5, 4.0])
def test_a_hand_is_never_dropped(metres):
    here, there = (-.2, .15), (.2, .25)
    moves = [*still(PALM, 14), *[(PALM * (1 - m) + FIST * m, here, (0, 0)) for m in (.3, .6, .9)],
             *still(FIST, 14), *slide(FIST, here, there, 8), *still(PALM, 12, there)]
    seen = watch(metres, moves)
    first = next(i for i, (hand, _) in enumerate(seen) if hand)
    assert first <= 8, "a raised hand should be found within a quarter of a second"
    lost = [i for i, (hand, _) in enumerate(seen) if i > first and not hand]
    assert len(lost) <= 1, f"lost in pictures {lost}"
    assert len({hand.id for hand, _ in seen if hand}) == 1       # and always the same hand
    assert max(off for hand, off in seen if hand) < 0.06         # metres
    fists = [classify(measure(hand)) is Shape.FIST for hand, _ in seen[20:31]]
    assert np.mean(fists) > 0.8, "it held on, but did not see the fingers fold"
    thrown = [hand for hand, _ in seen[31:39] if hand]
    assert any(h.guessed for h in thrown), "3 m/s is a smear: it cannot have been read"
    assert not seen[-1][0].guessed                               # and it was picked up again


def test_a_slipped_place_is_put_right():
    """Followed by its looks alone, a hand's place slips by a few centimetres. A
    search sees the right place, but in a picture some moments old."""
    room, tracker = virtual.Room(3.0), Tracker()
    frame, true = room.frame(10.0, PALM, (-.2, .15))
    frame.tiny()
    slip, step = np.array([20.0, -12.0]), np.array([6.0, 2.0])           # pixels
    track = _Track(replace(fake.hand(Shape.PALM), px=true + slip, guessed=True), 9.9,
                   tracker._spare.pop(), read_at=9.8, misses=6, velocity=step * 30)
    track.read = replace(track.seen, px=true - 6 * step)
    for i in range(4):                                   # it moves on while the search runs
        track.put(replace(track.seen, px=true + slip + i * step), 10.0 + i / 30)
    tracker._tracks = [track]
    tracker._welcome(replace(track.seen, px=true.copy(), guessed=False), frame)
    assert tracker._tracks == [track] and not track.seen.guessed and not track.misses
    assert np.allclose(track.seen.px, true + 3 * step, atol=1.0)
    assert np.allclose(track.velocity, step * 30)        # being put right is not a movement
    tracker.close()


@pytest.mark.parametrize("right", [True, False])
@pytest.mark.parametrize("astray", [0.05, 0.18])
def test_a_hand_mixed_up_with_what_is_behind_it(astray, right):
    """The hand keeps still, but its looks fitted something behind it, and that was
    followed. Once it is found where it always was, it is the same hand, there. With the
    thumb up a right hand often passes for a left one."""
    room, tracker = virtual.Room(1.5), Tracker()
    frame, true = room.frame(10.0, PALM, (-.2, .15))
    frame.tiny()
    wrong = np.array([-astray * room.scale, 0.0])         # pixels, by the time of the picture
    track = _Track(replace(fake.hand(Shape.PALM), px=true + wrong, guessed=True, right=True), 9.97,
                   tracker._spare.pop(), read_at=9.93, misses=3, velocity=wrong * 15, votes=5.0)
    track.read = replace(track.seen, px=true.copy())
    for i in range(3):
        track.put(replace(track.seen, px=true + wrong * (1 + i / 2)), 10.0 + i / 30)
    tracker._tracks = [track]
    tracker._welcome(replace(track.seen, px=true.copy(), guessed=False, right=right), frame)
    assert tracker._tracks == [track] and not track.misses
    assert np.allclose(track.seen.px, true, atol=1.0)
    tracker.close()


@pytest.mark.parametrize("hand, metres", [(PALM, 0.6), (FIST, 0.7), (PALM, 0.8), (PALM, 1.2),
                                          (PALM, 3.0)])
def test_a_near_hand_costs_no_more_time(hand, metres, monkeypatch):
    """Following one by its looks took too long from nearby, and longer yet after a picture that
    was skipped for that: 14 pictures a second instead of 30."""
    room, wide, real = virtual.Room(metres), [], cv2.matchTemplate

    def match(picture, *args, **how):
        wide.append(max(picture.shape[:2]))
        return real(picture, *args, **how)
    monkeypatch.setattr(cv2, "matchTemplate", match)
    frame, true = room.frame(10.0, hand, (-.05, .02))
    track = _Track(replace(fake.hand(Shape.PALM), px=true, px_per_m=room.scale), 10.0, None,
                   tiny=frame.tiny()[0])
    for dt in (1 / 30, 2 / 30, 4 / 30):
        later, there = room.frame(10.0 + dt, hand, (-.05 + 0.8 * dt, .02))
        moved = Tracker._moved(track, later, dt)
        assert np.linalg.norm(moved - (there - true)[0]) < 0.01 * room.scale
    assert max(wide) < 270


def test_what_a_search_finds_late_is_no_second_hand():
    """It searched a picture in which the hand could be read. By now that is a smear."""
    room, tracker = virtual.Room(1.5), Tracker()
    frame, true = room.frame(10.0, PALM, (-.2, .15))
    frame.tiny()
    track = _Track(replace(fake.hand(Shape.PALM), px=true.copy()), 10.0, tracker._spare.pop(),
                   read_at=10.0)
    track.put(track.seen, 10.0)
    track.misses = 2
    track.put(replace(track.seen, px=true + (0.12 * room.scale, 0), guessed=True), 10.07)
    tracker._tracks = [track]
    tracker._welcome(replace(track.seen, px=true.copy(), guessed=False), frame)
    assert tracker._tracks == [track] and track.misses == 2
    tracker.close()


def test_two_searches_find_the_same_lost_hand():
    """The second one is done later, when the hand cannot be read again. It is still one."""
    room, tracker = virtual.Room(1.5), Tracker()
    frame, true = room.frame(10.0, PALM, (-.2, .15))
    frame.tiny()
    astray = np.array([-0.2 * room.scale, 0.1 * room.scale])
    track = _Track(replace(fake.hand(Shape.PALM), px=true.copy()), 9.9, tracker._spare.pop(),
                   read_at=9.9, known=True)
    track.put(track.seen, 9.9)
    for i in range(5):                                   # followed something else
        track.misses += 1
        track.put(replace(track.seen, px=true + astray, guessed=True), 9.93 + i / 30)
    tracker._tracks = [track]
    found = replace(track.seen, guessed=False)
    tracker._welcome(replace(found, px=true.copy()), frame)
    assert not track.misses and np.allclose(track.seen.px, true)
    track.misses = 1
    track.put(replace(track.seen, px=true + astray, guessed=True), 10.13)
    tracker._welcome(replace(found, px=true + 2.0), frame)
    assert tracker._tracks == [track]
    tracker.close()


def test_where_a_lost_hand_is_looked_for():
    """Further on, if it was on the move. But maybe it is where it was all the time."""
    hand = fake.hand(Shape.PALM, metres=2.0)
    track = _Track(hand, 10.0, None)

    def ways(read, going, n):
        track.read, track.looks = replace(hand, px=hand.px + (read * hand.px_per_m, 0.0)), 0
        track.going = np.array([0.0, going * hand.px_per_m])
        return [tuple(((track.next_place() - track.centre) / hand.px_per_m).round(2) + 0.0)
                for _ in range(n)]

    around = [(0.3, 0), (-0.3, 0), (0, -0.3)]
    assert ways(0.0, 0.0, 5) == [(0, 0), *around, (0, 0)]                # it seems to be still there
    assert ways(0.0, 0.5, 5) == [(0, 0), (0, 0.2), *around]              # it was on its way down
    assert ways(0.1, 0.0, 5) == [(-0.2, 0), (0.1, 0), (-0.2, 0), (0, 0), (0.4, 0)]    # it went left
    assert ways(0.1, 0.5, 4) == [(-0.2, 0), (0.1, 0), (0.1, 0.2), (0, 0)]


def test_what_looks_like_a_hand_has_to_do_so_twice():
    """The model for whole pictures took the folds of a shirt for a hand."""
    room, tracker = virtual.Room(1.5), Tracker()
    frame, true = room.frame(10.0, PALM, (-.2, .15))
    hand = replace(fake.hand(Shape.PALM, metres=1.5), px=true)
    folds = replace(hand, px=true + (0.4 * room.scale, 0.0))
    for i in range(2):
        tracker._search[i] = type("First", (), {"look": lambda _, _frame, _box: [folds, hand]})()
        found, = tracker._find(i, frame, None)
        assert found.px is hand.px and found.score > 0.9
    tracker.close()


def test_what_is_found_only_once_is_no_hand():
    """While PALMS holds on to a hand it lost, it looks nowhere else for one."""
    room, tracker = virtual.Room(2.0), Tracker()
    tracker._pool.shutdown()
    tracker._pool = InStep()
    tracker._see_face = lambda frame, _last: room.face(frame.t)
    frame, true = room.frame(1.0, PALM, (-.2, .15))
    frame.tiny()
    tracker._welcome(replace(fake.hand(Shape.PALM, metres=2.0), px=true.copy()), frame)
    assert len(tracker._tracks) == 1
    frame, _ = room.frame(1.0, PALM, (-.2, .15))
    frame.y[:], frame.uv[:] = room.y, room.uv             # and now there is nothing
    for i in range(1, 9):
        tracker._pool.now, frame.t, frame.id = i, 1 + i / 30, i + 1
        assert not tracker.process(frame).hands
    assert not tracker._tracks


def on_the_face(tracker, room, sure, **how):
    """A hand right in front of the user's face, or the face itself."""
    tracker._face = room.face(10.0)
    hand = fake.hand(Shape.TWO, metres=1.5)
    middle = (hand.px.min(0) + hand.px.max(0)) / 2
    return replace(hand, px=hand.px - middle + tracker._face.centre, score=sure, **how)


@pytest.mark.parametrize("sure, hands", [(0.9, 0), (0.99, 1)])
def test_the_face_is_no_hand(sure, hands):
    """It passed for one for half a minute, but the model is less sure of it."""
    room, tracker = virtual.Room(1.5), Tracker()
    frame, _ = room.frame(10.0, PALM, (-.2, .15))
    frame.tiny()
    found = on_the_face(tracker, room, sure)
    tracker._welcome(found, frame)
    assert len(tracker._tracks) == hands
    # Anywhere else that would do.
    tracker._welcome(replace(found, px=found.px - (0.4 * room.scale, 0.0)), frame)
    assert len(tracker._tracks) == hands + 1
    tracker.close()


@pytest.mark.parametrize("sure, was_there, found", [(0.9, False, False), (0.99, False, True),
                                                    (0.9, True, True)])
def test_a_hand_that_flies_past_the_face(sure, was_there, found):
    """The face is not taken for the lost hand. One that was in front of it already goes on."""
    room, tracker = virtual.Room(1.5), Tracker()
    frame, _ = room.frame(10.0, PALM, (-.2, .15))
    frame.tiny()
    here = on_the_face(tracker, room, sure)
    away = replace(here, px=here.px - (0 if was_there else 0.25 * room.scale, 0.0))
    for welcome in (True, False):                        # by a search, and by its own close-up
        track = _Track(away, 9.95, tracker._spare[0], read_at=9.9, misses=2, known=True)
        track.put(replace(away, px=here.px.copy(), guessed=True), 9.95)
        tracker._tracks = [track]
        if welcome:
            tracker._welcome(here, frame)
        else:
            track.eye = type("Eye", (), {"look": lambda _, _frame, _px: here})()
            tracker._follow(track, frame)
        assert tracker._tracks == [track] and (not track.misses) == found
    tracker.close()


@pytest.mark.parametrize("sure, stays", [(0.86, False), (0.97, True)])
def test_what_stays_on_the_face_and_is_doubted(sure, stays):
    room, tracker = virtual.Room(1.5), Tracker()
    frame, _ = room.frame(10.0, PALM, (-.2, .15))
    here = on_the_face(tracker, room, sure)
    eye = type("Eye", (), {"look": lambda _, _frame, _px: replace(here)})()
    track = _Track(here, 10.0, eye, read_at=10.0)
    kept = []
    for i in range(1, 100):
        frame.t = 10.0 + i / 30
        kept.append(tracker._follow(track, frame))
    assert all(kept[:25]) and all(kept) == stays
    tracker.close()


def test_an_empty_picture_has_no_hands():
    room = virtual.Room(2.0)
    tracker = Tracker()
    tracker._pool.shutdown()
    tracker._pool = InStep()
    tracker._see_face = lambda frame, _last: room.face(frame.t)
    frame, _ = room.frame(1.0, PALM, (-.2, .15))
    frame.y[:], frame.uv[:] = room.y, room.uv
    for i in range(12):
        tracker._pool.now, frame.t, frame.id = i, 1 + i / 30, i + 1
        assert not tracker.process(frame).hands


def test_hand_length_is_the_same_open_or_closed():
    assert hand_length(fake.hand(Shape.FIST).px) == pytest.approx(
        hand_length(fake.hand(Shape.PALM).px), rel=0.05)
