"""PALMS must stay local: the tracking library may not contain internet code.

MediaPipe after 0.10.21 reports usage statistics to Google and cannot be told
not to. This looks inside the installed files, so raising the version by
accident fails here rather than quietly going online.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import pathlib
import sys

# A file that opens a connection has to name one of these: libraries on Windows, functions
# elsewhere. (With the byte that ends a name, or it could be a part of another one.)
NETWORK = (b"winhttp.dll", b"wininet.dll", b"ws2_32.dll") if sys.platform == "win32" else (
    b"getaddrinfo\0", b"gethostbyname\0", b"cfnetwork", b"nsurlsession", b"nsurlconnection")
# And these are the names of Google's reporting client.
REPORTING = (b"clearcut", b"playlog", b"play.googleapis.com", b"firelog", b"libcurl")


def _native_files() -> list[pathlib.Path]:
    spec = importlib.util.find_spec("mediapipe")
    assert spec and spec.origin, "mediapipe is not installed"
    root = pathlib.Path(spec.origin).parent
    return sorted(file for kind in ("pyd", "dll", "so", "dylib") for file in root.rglob(f"*.{kind}"))


def test_tracking_library_has_no_internet_code():
    files = _native_files()
    assert files, "found no native files to check"
    found = {}
    for path in files:
        data = path.read_bytes().lower()
        hits = [w.decode() for w in (*NETWORK, *REPORTING) if w in data]
        if hits:
            found[path.name] = hits
    assert not found, f"internet code in the tracking library: {found}"


def test_tracking_library_version_is_the_checked_one():
    assert importlib.metadata.version("mediapipe") == "0.10.21"
