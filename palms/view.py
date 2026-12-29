"""What there is to see of PALMS. The display (:mod:`palms.hud`) draws this and knows nothing
else of what is going on.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class InHand:
    """A window that a fist holds, or that was just thrown away."""

    handle: int
    name: str
    screen: int                          # the one it goes to
    way: Tuple[float, float] = (0.0, 0.0)        # how far the hand went: metres right, and up
    pull: float = 0.0                    # two fists: at 1 it gets large, at -1 it is put away
    thrown: int = 0                      # 1: to the right, -1: to the left


@dataclass(frozen=True)
class View:
    """What PALMS is doing right now."""

    awake: bool = False
    screen: int = 0                      # the one its owner looks at
    metres: float = 2.0                  # how far away they are
    # What the hand does with the cursor: "point", "rest", "pinch", "hold", "scroll" or "zoom".
    # Empty if that is nothing, or if the real mouse is in use.
    ring: str = ""
    button: str = ""                     # "left", "right" or "middle", for a pinch
    clicked: float = 0.0                 # when it clicked last
    held: Optional[InHand] = None
    thumb: str = ""                      # "up", or "leans" while that changes the volume


class Note(str):
    """Something that PALMS says, and shows on the screen as well. The rest is only printed."""

    icon: str                            # "play", "next", "previous", "hand", "pause" or "!"

    def __new__(cls, text: str, icon: str = "!") -> "Note":
        note = super().__new__(cls, text)
        note.icon = icon
        return note
