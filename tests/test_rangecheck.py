"""The range check, walked through by a made-up person."""

import json

import numpy as np
import pytest

from palms.rangecheck import MODES, Check, ball, earlier, passed, table
from palms.shapes import Shape
from tests import fake
from tests.test_screens import ABOVE


class Person:
    """Does what the screen says, a second late, with a shaky far reading."""

    def __init__(self, check, seed=0, late=1.0, room=9.0):
        self.check, self.rng, self.metres = check, np.random.default_rng(seed), 0.6
        self.late, self.room = late, room
        self.shape, self.look = Shape.PALM, (0, 196)
        self.today = dict(wrong=(-3.0, 9.0), noise=1.0)    # a level head reads 9 degrees up
        self.head = self.old = self.new = np.array([0.0, 196.0])
        self.turned = 0.0

    def turn(self, t):
        """A head takes a moment to turn, and stops a bit short of the screen or goes
        beyond it, differently every time."""
        if tuple(self.look) != getattr(self, "meant", None):
            self.meant, self.old, self.turned = tuple(self.look), self.head, t
            self.new = np.array(self.look) + (0, self.rng.normal(0, 0.12) * 295.5)
        s = min(1.0, (t - self.turned) / 0.4)
        self.head = self.old + (self.new - self.old) * s * s * (3 - 2 * s)
        return self.head

    def seen(self, t):
        step, since = self.check.now, t - self.check.began
        late = since > self.late
        if step is None:
            goal = self.check.distances[min(self.check.stage, len(self.check.distances) - 1)]
            self.metres += np.clip(min(goal, self.room) - self.metres, -1 / 30, 1 / 30)
            self.shape = Shape.PALM
        elif late and step.kind in ("shape", "move"):
            self.shape = Shape(step.want)
        elif late and step.kind == "look":
            self.look = ABOVE[step.screen].centre_mm
        x = 0.35
        if step is not None and step.kind == "move" and late:
            x += 0.2 * ball(since - 0.3)
        if step is not None and step.kind == "throw" and late:
            x += min(1.0, 2.2 * (since - self.late))
        face = fake.face(self.metres, self.turn(t), 1.0, t=t, at=(0, -0.1), rng=self.rng, **self.today)
        lost = step is not None and step.kind == "throw" and x > 0.9
        hands = [] if lost else [fake.hand(self.shape, (x, -0.05), self.metres, 1.0, rng=self.rng)]
        return fake.see(t, *hands, face=face)


def walk(check, clock, person, until=lambda c: c.results is not None, limit=400):
    start = clock[0]
    while not until(check):
        clock[0] += 1 / 30
        check.take(person.seen(clock[0]))
        check.tick()
        assert clock[0] - start < limit, "the range check never finished"
    return clock[0] - start


def make(tmp_path, distances=(1, 2)):
    clock = [100.0]
    return Check(ABOVE, distances, tmp_path, lambda: clock[0], lambda pitch: None), clock


def test_a_whole_run(tmp_path):
    check, clock = make(tmp_path)
    took = walk(check, clock, Person(check))
    assert [round(r["metres"]) for r in check.results] == [1, 2]
    for r in check.results:
        assert r["found"] > 0.95 and r["shape"] > 0.9 and r["screen"] > 0.9 and passed(r)
        assert r["moving"] == 1.0 and r["moving_speed"] > 0.5
        assert 1.5 < r["throw"]["speed"] < 4.5
        assert r["steady_mm"] < 2
    assert took < 100
    assert len(table(check.results)) == 3
    saved = json.loads(next(tmp_path.glob("range-check-*.json")).read_text())
    assert len(saved["rows"]) > 1000 and saved["walk"] and (tmp_path / "look.json").exists()


def test_staying_at_the_laptop_starts_nothing(tmp_path):
    """Else 0.6 m would be measured, and called 2 m."""
    for goal, near in ((1, 0.7), (2, 0.6)):
        check, clock = make(tmp_path, (goal,))
        person = Person(check, room=near)
        walk(check, clock, person, until=lambda c: clock[0] > 160)
        assert check.now is None and not check.rows
        assert f"step back {goal - near:.1f} m" in check.advice()[0]
        person.room = 9.0
        walk(check, clock, person, until=lambda c: c.now is not None)
        assert person.metres > goal - 0.3


def test_a_short_room_still_works(tmp_path):
    """As far back as the room goes will do, and is then the last distance."""
    check, clock = make(tmp_path, (1, 2, 3))
    walk(check, clock, Person(check, room=1.6))
    assert [round(r["metres"], 1) for r in check.results] == [1.0, 1.6]
    assert not passed(check.results[1])                  # it says nothing about 2 m


def test_someone_slower_is_judged_fairly(tmp_path):
    check, clock = make(tmp_path)
    walk(check, clock, Person(check, late=1.25))
    assert all(r["shape"] > 0.9 and r["screen"] > 0.9 for r in check.results)


def test_earlier_checks_are_lessons(tmp_path):
    check, clock = make(tmp_path)
    walk(check, clock, Person(check))
    again, clock = make(tmp_path, (2,))
    again.lessons = again.lessons or []
    assert len(again.lessons) == len(check.rows)
    walk(again, clock, Person(again, seed=5))
    assert again.results[0]["screen"] > 0.9


def test_short_and_late_looks_of_another_check(tmp_path):
    """Its looks lasted 1.6 seconds, and for one of them somebody was too late."""
    rows = [{"stage": 0, "step": step, "kind": "look", "t": 50 + 1.6 * step + i / 30}
            for step in range(3) for i in range(48)]
    (tmp_path / "range-check-1.json").write_text(json.dumps({"rows": rows, "late": [[0, 1]]}))
    (tmp_path / "range-check-2.json").write_text("cut off in the middle")
    lessons = earlier(tmp_path)
    assert {r["step"] for r in lessons} == {0, 2}
    counted = [r["t"] - 50 for r in lessons if r["step"] == 0 and r["measured"]]
    assert counted and min(counted) > 1.1                # not while the head was still turning


def test_stopping_early_keeps_what_is_complete(tmp_path):
    check, clock = make(tmp_path)
    person = Person(check)
    walk(check, clock, person, until=lambda c: c.stage == 0 and c.step == 5)
    assert not check.stop_early() and not list(tmp_path.glob("*.json"))
    check, clock = make(tmp_path)
    person = Person(check)
    walk(check, clock, person, until=lambda c: c.stage == 1 and c.step == 5)
    assert check.stop_early()
    assert [r["asked"] for r in check.results] == [1]
    assert len(list(tmp_path.glob("range-check-*.json"))) == 1 and (tmp_path / "look.json").exists()


def test_a_covered_camera_pauses_it(tmp_path):
    check, clock = make(tmp_path, (1,))
    person = Person(check)
    walk(check, clock, person, until=lambda c: c.step == 3)
    seen = person.seen(clock[0])
    seen.blocked = True
    check.take(seen)
    for _ in range(90):
        clock[0] += 1 / 30
        check.tick()
    assert "shutter" in check.problem and check.step == 3
    walk(check, clock, person)
    assert not check.problem and check.results


@pytest.mark.parametrize("dark,lit_up,late", [(20.0, 12.0, 80), (110.0, 0.8, 80), (120.0, 0.12, 80),
                                              (120.0, 0.12, 190), (120.0, 0.0, None)])
def test_the_blink_test_finds_the_delay(dark, lit_up, late):
    """A camera that reports a brighter room 80 ms late is measured as 80 ms, also
    in a bright room where a blink is lost in the flicker. If nothing shows, it says so."""
    from palms.rangecheck import measure_delay

    clock, state = [0.0], {"flips": [], "feed": None}
    rng = np.random.default_rng(0)

    class LateCamera:
        def __init__(self, seen, _problem, width, height, eager):
            assert eager                                  # or it would look only now and then
            self.seen, self.next = seen, clock[0]
            state["feed"] = self

        def start(self):
            return self

        def stop(self):
            state["feed"] = None

        def run(self):
            while self.next <= clock[0]:
                since = self.next - ((late or 80) - 24) / 1000
                lit = [white for at, white in state["flips"] if at < since][-1:] == [True]
                o = fake.see(self.next)
                drift = 1.5 * np.sin(self.next / 3)       # clouds, the camera adjusting itself
                o.light, o.busy_ms = dark + lit_up * lit + drift + rng.normal(0, 0.09), 24.0
                self.seen(o)
                self.next += 1 / 30

    def pause(seconds):
        clock[0] += seconds
        state["feed"].run()

    def blink(white):
        state["flips"].append((clock[0], white))

    delays = measure_delay(blink, pause, LateCamera, lambda: clock[0])
    assert set(delays) == {f"{wide}x{high}" for wide, high in MODES}
    for ms in delays.values():
        assert ms is None if late is None else abs(ms - late) < 12
