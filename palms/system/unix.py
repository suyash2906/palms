"""What macOS and Linux do alike: PALMS as a program in a terminal window, and its sounds."""

from __future__ import annotations

import fcntl
import math
import os
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path
from typing import Callable, Optional

# The terminal window is closed; somebody wants PALMS to end.
_ENDS = signal.SIGHUP, signal.SIGTERM


def alone(name: str) -> Optional[Callable[[], None]]:
    """Two of these would fight over the cursor. The lock is gone when PALMS ends."""
    folder = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())
    file = open(folder / f"{name.replace(' ', '-')}-{os.getuid()}.lock", "w")
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        file.close()
        return None
    return file.close


def when_closed(ended: threading.Event, _tidy: threading.Event) -> Callable[[], None]:
    """Sets ``ended`` when the window is closed that PALMS runs in. Returns what undoes this."""
    if threading.current_thread() is not threading.main_thread():
        return lambda: None                               # only that one hears of it
    before = {what: signal.signal(what, lambda *_: ended.set()) for what in _ENDS}

    def undo() -> None:
        for what, how in before.items():
            signal.signal(what, how)
    return undo


def shelter() -> None:
    """Ctrl+C goes to every program in the window, also to one that is only just starting. What
    this thread starts from now on does not hear it any more."""
    signal.pthread_sigmask(signal.SIG_BLOCK, (signal.SIGINT, signal.SIGHUP))


def apart() -> None:
    """Closing the window, or Ctrl+C in it, would end the camera's process on the spot, with
    the camera still set up for PALMS. It ends when its pipe does, in order."""
    for what in (signal.SIGINT, signal.SIGHUP):
        signal.signal(what, signal.SIG_IGN)
    # MediaPipe and the camera's libraries write notes for programmers to that window, by the
    # dozen. What Python itself has to say is still seen there.
    sys.stderr = os.fdopen(os.dup(2), "w", buffering=1)
    nowhere = os.open(os.devnull, os.O_WRONLY)
    for stream in (1, 2):
        os.dup2(nowhere, stream)
    os.close(nowhere)


def beep(pitch: int, ms: int) -> None:
    """A short tone. A small program of the system plays it: some of them only take files."""
    player = next((p for p in ("afplay", "pw-play", "paplay", "aplay") if shutil.which(p)), None)
    if player is not None:
        threading.Thread(target=_play, args=(player, pitch, ms), daemon=True).start()


def _play(player: str, pitch: int, ms: int) -> None:
    rate = 44100
    many = rate * ms // 1000
    # Soft at both ends: a tone that is cut off clicks.
    tone = (9000 * min(i, many - i, 400) / 400 * math.sin(2 * math.pi * pitch * i / rate)
            for i in range(many))
    with tempfile.NamedTemporaryFile(suffix=".wav") as file:
        with wave.open(file, "wb") as sound:
            sound.setparams((1, 2, rate, many, "NONE", ""))
            sound.writeframes(b"".join(struct.pack("<h", round(n)) for n in tone))
        file.flush()
        try:
            subprocess.run([player, file.name], timeout=5.0, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            pass
