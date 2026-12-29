"""The three tracking models: fetched once at setup, checked, then only read.

This is the one file in PALMS that uses the internet, and only at setup:

    python -m palms setup

Every file must match its SHA-256 below or it is deleted and not used.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "models"

_GOOGLE = "https://storage.googleapis.com/mediapipe-models"
_OPENCV = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models"

# name -> (address, SHA-256). Fixed version 1 files, never "latest".
MODELS = {
    "hand_landmarker.task": (
        f"{_GOOGLE}/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
        "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1",
    ),
    "face_landmarker.task": (
        f"{_GOOGLE}/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
        "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
    ),
    "face_detection_yunet_2023mar.onnx": (
        f"{_OPENCV}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
}


def path(name: str) -> str:
    """Where a model is, or a clear error if setup has not been run."""
    file = FOLDER / name
    if not file.exists():
        raise FileNotFoundError(
            f"{file} is missing. Run setup again: python -m palms setup")
    return str(file)


def _sha256(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


def fetch() -> int:
    """Download whatever is missing or damaged. Returns a process exit code."""
    import urllib.request

    FOLDER.mkdir(exist_ok=True)
    for name, (url, digest) in MODELS.items():
        file = FOLDER / name
        if file.exists() and _sha256(file) == digest:
            print(f"{name}: ok")
            continue
        part = file.with_suffix(".part")
        print(f"{name}: downloading")
        urllib.request.urlretrieve(url, part)  # noqa: S310 - fixed https address above
        if _sha256(part) != digest:
            print(f"{name}: does not match its checksum, not using it ({_sha256(part)})")
            part.unlink()
            return 1
        part.replace(file)
        print(f"{name}: ready")
    return 0


if __name__ == "__main__":
    sys.exit(fetch())
