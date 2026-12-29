"""Quick strokes of a hand: a throw, a swipe, a flick.

A hand that is flung is a smear in the picture. Its fingers cannot be read then, and now
and then it is out of sight for a moment. So a stroke is judged only by where it began,
where it got to, and how long that took.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, Optional, Tuple

import numpy as np


@dataclass(frozen=True)
class Stroke:
    way: np.ndarray                      # how far it has got: metres to the right, and up
    pace: float                          # metres a second, where it was quickest
    began: float                         # when the hand set off
    ended: float
    unseen: bool = False                 # it was lost on the way, and may have been quicker
    place: Optional[np.ndarray] = None   # from where it set off

    @property
    def sideways(self) -> bool:
        return abs(self.way[0]) > abs(self.way[1])


class Path:
    """Where a hand was over the last second or so: metres to the user's right, and up."""

    LONG = 1.2                           # seconds that are remembered
    # No hand is quicker than this (m/s). One that seems to be was mixed up with something
    # else for a moment, and must not look as if it had been thrown.
    TOP = 3.6
    REST, STILL = 0.09, 0.03             # a hand rests that stays this long (s) within this (m)
    # A stroke gets this far (m) this soon (s) after the hand set off. Many set off gently: they
    # have to get further, and straight aside or up, with at most this much of it the other way:
    # a hand that is lowered goes both. One picture can be misread, so two have to say so.
    FAR = 0.15
    REACH = (FAR, 0.20, 1.0), (0.28, 0.35, 0.35)
    # Seconds until it has to be read again: sideways, and up or down. What nobody read may
    # have been something behind it that moved.
    CERTAIN, UPRIGHT = 0.55, 0.35
    BACK = 1.4                           # seconds in which the way back does not count
    # Out of sight for longer than this (s), a hand may have waited at either end. It must
    # have been quick to get lost at all, so its speed counts for so much more then.
    GAP, UNSEEN = 0.08, 0.6
    LEAP = 0.05                          # metres: found again this far off, it was lost
    FALLING = 0.7                        # m/s downwards: it is being lowered, and upwards raised

    def __init__(self) -> None:
        # (time, place, whether it was read there; else that is a guess)
        self._spots: Deque[Tuple[float, np.ndarray, bool]] = deque(maxlen=60)
        self._guesses = 0                # how many of the last ones are
        self._sure: Optional[Tuple[float, np.ndarray]] = None      # when and where it was read last
        # When it was last found again somewhere else, and how far from where it got lost.
        self.leapt = float("-inf"), np.zeros(2)
        self.at = np.zeros(2)            # from where it was first seen
        self._rest: Optional[Tuple[float, np.ndarray]] = None      # when and where it last rested
        # A stroke under way: when and where the hand set off, when it had got far enough, and
        # what that was: one of REACH.
        self._begun: Optional[Tuple[float, np.ndarray, float, Tuple[float, float, float]]] = None
        self._last: Optional[Tuple[float, np.ndarray]] = None      # the last stroke

    @property
    def last(self) -> float:
        """When it was last seen."""
        return self._spots[-1][0] if self._spots else float("-inf")

    @property
    def rests(self) -> bool:
        """Whether the hand is at rest right now."""
        return self._rest is not None and self._rest[0] == self.last

    @property
    def falls(self) -> bool:
        across, up = self.velocity()
        return -up > max(self.FALLING, abs(across))

    @property
    def rises(self) -> bool:
        across, up = self.velocity()
        return up > max(self.FALLING, abs(across))

    def add(self, step: np.ndarray, t: float, read: bool = True) -> None:
        """The hand went ``step`` metres right and up, up to the picture taken at ``t``.
        ``read``: it was, there. If not, this is only where it seems to be."""
        since, place = self._sure if read and self._sure else (self.last, self.at)
        way, most = self.at + step - place, self.TOP * max(t - since, 0.02)
        to = place + way * min(1.0, most / max(float(np.linalg.norm(way)), 1e-9))
        if read:
            # The guesses before this one were off by as much as it leaps now. It did not
            # leap, of course: it was on its way all the time.
            for k in range(1, min(self._guesses, len(self._spots)) + 1):
                when, spot, _ = self._spots[-k]
                self._spots[-k] = when, spot + (to - self.at) * (1 - k / (self._guesses + 1)), False
            if (self._guesses or t - self.last > self.GAP) and \
                    np.linalg.norm(to - self.at) > self.LEAP:
                self.leapt = t, to - place
            self._sure = t, to
        self.at = to
        self._guesses = 0 if read else self._guesses + 1
        self._spots.append((t, self.at, read))
        while t - self._spots[0][0] > self.LONG:
            self._spots.popleft()
        if read and self._stayed(t):
            self._rest = t, self.at

    def _stayed(self, t: float) -> bool:
        """Whether it was read here all the time lately. Guesses say nothing about that."""
        for when, spot, sure in reversed(self._spots):
            if sure and np.linalg.norm(spot - self.at) >= self.STILL:
                return False
            if sure and t - when >= self.REST:
                return True
        return False

    def struck(self) -> Optional[Stroke]:
        """Ask this at every picture. A quick stroke, as soon as the hand is read again. Each
        is reported once, and the hand's way back is not one."""
        t = self.last
        if self._rest is not None and np.linalg.norm(self.at - self._rest[1]) >= self.FAR:
            # All the pictures since then: guesses among them may have been put right just now.
            began, place = self._rest
            for reach in self.REACH:
                beyond = [when for when, spot, _ in self._spots if began < when <= began + reach[1]
                          and np.linalg.norm(spot - place) >= reach[0]]
                if len(beyond) >= 2:
                    self._begun, self._rest = (began, place, beyond[1], reach), None
                    break
        if self._begun is None or self._guesses:
            return None
        began, place, there, (far, soon, crooked) = self._begun
        # Now it is known which way it really went.
        since = [(when, spot - place) for when, spot, _ in self._spots if when >= began]
        paces = [float(np.linalg.norm(b - a) / (now - then))
                 for (then, a), (now, b) in zip(since, since[2:])]
        if paces[-1] == max(paces) and t - there < self.REST:
            return None                                   # it still gets quicker
        self._begun = None
        way = max((spot for when, spot in since if when <= began + soon + 0.05),
                  key=np.linalg.norm)
        late = self.CERTAIN if abs(way[0]) > abs(way[1]) else self.UPRIGHT
        if t - there > late or np.linalg.norm(way) < 0.8 * far or \
                np.abs(way).min() > crooked * np.abs(way).max():
            return None
        if self._last and t - self._last[0] < self.BACK and \
                way @ self._last[1] < -0.5 * np.linalg.norm(way) * np.linalg.norm(self._last[1]):
            return None
        self._last = t, way
        return Stroke(way, max(paces), began, t, self.leapt[0] > began, place)

    def fling(self, since: float, until: float, far: float, quick: float) -> Optional[Stroke]:
        """The longest stretch between these times that the hand went at ``quick`` metres a
        second or more, if that is at least ``far`` metres."""
        then = [(when, spot) for when, spot, _ in self._spots if since <= when <= until]
        if len(then) < 2:
            return None
        times, spots = np.array([when for when, _ in then]), np.array([spot for _, spot in then])
        ways = spots[None] - spots[:, None]               # [from, to]
        took, long = times[None] - times[:, None], np.linalg.norm(ways, axis=2)
        steps = np.diff(times, prepend=times[0])
        due = np.cumsum(steps * np.where(steps > self.GAP, self.UNSEEN * quick, quick))
        long = np.where((took > 0.05) & (long >= due[None] - due[:, None]), long, 0.0)
        best = np.unravel_index(long.argmax(), long.shape)
        if long[best] < far:
            return None
        began, ended = times[best[0]], times[best[1]]
        return Stroke(ways[best], float(long[best] / took[best]), float(began), float(ended))

    def long(self, seconds: float) -> bool:
        """Whether it is in sight for so long already."""
        return bool(self._spots) and self.last - self._spots[0][0] >= seconds

    def gone(self, since: float, until: float = float("inf")) -> float:
        """How far it got between these times, in metres: from the one place to the other."""
        then = [spot for when, spot, _ in self._spots if since - 1e-3 <= when <= until + 1e-3]
        return float(np.linalg.norm(then[-1] - then[0])) if then else 0.0

    def level(self) -> Dict[float, float]:
        """How far to the right it was at which time, since it was raised or lowered last."""
        spots, out = list(self._spots), {}
        for (then, was, _), (now, at, _) in zip(spots[-3::-1], spots[:1:-1]):
            across, up = (at - was) / max(now - then, 1e-3)
            if abs(up) > max(self.FALLING, abs(across)):
                break
            out[now] = float(at[0])
        return out

    def velocity(self) -> np.ndarray:
        """Which way it goes right now, and how quickly: metres a second."""
        if len(self._spots) < 3:
            return np.zeros(2)
        (then, was, _), (now, at, _) = self._spots[-3], self._spots[-1]
        return (at - was) / max(now - then, 1e-3)

    def pace(self) -> float:
        return float(np.linalg.norm(self.velocity()))
