"""The settings in config.toml, and what holds where that file says nothing."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


@dataclass(frozen=True)
class Settings:
    speed: float = 1.0
    scroll: float = 1.0
    camera: int = 0
    width: int = 1920
    height: int = 1080
    lens_degrees: float = 72.0

    @property
    def feed(self) -> dict:
        """The camera, as :class:`palms.tracker.Feed` wants to be told about it."""
        return dict(index=self.camera, width=self.width, height=self.height,
                    lens_degrees=self.lens_degrees)


# Where each setting is written, and what it may be.
_PLACES = {"speed": ("cursor", "speed", 0.2, 5.0), "scroll": ("scroll", "speed", 0.2, 5.0),
           "camera": ("camera", "number", 0, 9),
           "width": ("camera", "width", 320, 4096), "height": ("camera", "height", 240, 4096),
           "lens_degrees": ("camera", "lens_degrees", 40, 120)}


def read(file: Path = ROOT / "config.toml") -> Settings:
    """A setting that is missing or makes no sense is left at its usual value."""
    try:
        text = tomllib.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except (OSError, ValueError) as exc:
        print(f"config.toml cannot be read, so the usual settings are used: {exc}")
        return Settings()
    out = {}
    for name, (part, key, low, high) in _PLACES.items():
        section = text.get(part)
        value = section.get(key) if isinstance(section, dict) else None
        if value is None:
            continue
        kind = type(getattr(Settings, name))
        if isinstance(value, bool) or not isinstance(value, (int, float)) or \
                not low <= value <= high or kind(value) != value:
            print(f"config.toml: {key} = {value!r} is not between {low} and {high}; "
                  f"{getattr(Settings, name)} is used.")
            continue
        out[name] = kind(value)
    return Settings(**out)
