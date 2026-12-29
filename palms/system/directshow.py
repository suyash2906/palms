"""The camera on Windows: pictures by way of OpenCV, and the switches of its driver.

OpenCV cannot reach the switches that matter here, so for them this asks Windows for the
camera directly (DirectShow, through ctypes).
"""

from __future__ import annotations

import ctypes
import uuid
from ctypes import POINTER, byref, c_long, c_ulong, c_void_p
from typing import Optional

import cv2

from palms.system.source import Source


def open_camera(index: int, width: int, height: int, fps: int) -> Optional[Source]:
    """The pictures of this camera, or None if it would not open."""
    size = [cv2.CAP_PROP_FRAME_WIDTH, width, cv2.CAP_PROP_FRAME_HEIGHT, height,
            cv2.CAP_PROP_FPS, fps]
    # As the camera sends them, if that is a format that PALMS can use as it is: the quickest way.
    cap = cv2.VideoCapture(index, cv2.CAP_MSMF, [*size, cv2.CAP_PROP_CONVERT_RGB, 0])
    if cap.isOpened():
        if int(cap.get(cv2.CAP_PROP_FOURCC)) == cv2.VideoWriter.fourcc(*"NV12"):
            return Source(cap, raw=True)
        cap.release()
        cap = cv2.VideoCapture(index, cv2.CAP_MSMF, size)
    if cap.isOpened():
        return Source(cap)
    cap.release()
    return None


class Controls:
    """What the camera's driver can be told, while PALMS runs.

    Besides the time for each picture that is one more switch: in a dim room a webcam takes
    10 pictures a second instead of 30, to make them brighter for a video call.
    """

    _EXPOSURE, _SLOWER = 4, 19           # KSPROPERTY_CAMERACONTROL_EXPOSURE, _AUTO_EXPOSURE_PRIORITY
    _AUTO, _FIXED = 1, 2

    def __init__(self, index: int) -> None:
        self._control: Optional[c_void_p] = None
        try:
            self._control = _camera_control(index)
        except OSError:
            pass                                          # no such camera: leave it be
        # The driver's defaults, not what was set: after a crash that would be PALMS' own setting.
        self._usual = {what: self._default(what) for what in (self._EXPOSURE, self._SLOWER)}

    def _default(self, what: int) -> Optional[int]:
        if self._control is None:
            return None
        low, high, step, default, ways = (c_long() for _ in range(5))
        try:
            method(self._control, 3, c_long, *[POINTER(c_long)] * 5)(
                self._control, what, byref(low), byref(high), byref(step), byref(default),
                byref(ways))
        except OSError:
            return None                                   # it has no such switch
        return default.value

    def _set(self, what: int, value: int, how: int) -> bool:
        if self._usual[what] is None:
            return False
        try:
            method(self._control, 4, c_long, c_long, c_long)(self._control, what, value, how)
            return True
        except OSError:
            return False

    def keep_speed(self) -> bool:
        return self._set(self._SLOWER, 0, self._FIXED)

    def expose(self, at: Optional[int]) -> bool:
        """For 2 to the power of ``at`` seconds, or as the camera sees fit. False if it cannot."""
        if at is None:
            return self._set(self._EXPOSURE, self._usual[self._EXPOSURE] or 0, self._AUTO)
        return self._set(self._EXPOSURE, at, self._FIXED)

    def restore(self) -> None:
        """As every other program expects it to be."""
        self.expose(None)
        self._set(self._SLOWER, self._usual[self._SLOWER] or 0, self._FIXED)


def guid(text: str):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def method(obj: c_void_p, number: int, *types, result=ctypes.HRESULT):
    """Method ``number`` of a Windows COM object. By itself it raises OSError if it fails."""
    table = ctypes.cast(ctypes.cast(obj, POINTER(c_void_p))[0], POINTER(c_void_p))
    return ctypes.WINFUNCTYPE(result, c_void_p, *types)(table[number])


def _camera_control(index: int) -> c_void_p:
    """IAMCameraControl of the camera number ``index``. Raises OSError."""
    ole32 = ctypes.OleDLL("ole32")
    try:
        ole32.CoInitializeEx(None, 0)
    except OSError:
        pass                                              # already started, another way
    devices, cameras, found, device, control = (c_void_p() for _ in range(5))
    ole32.CoCreateInstance(guid("62BE5D10-60EB-11d0-BD3B-00A0C911CE86"), None, 1,
                           guid("29840822-5B84-11D0-BD3B-00A0C911CE86"), byref(devices))
    method(devices, 3, c_void_p, POINTER(c_void_p), c_ulong)(
        devices, guid("860BB310-5D01-11d0-BD3B-00A0C911CE86"), byref(cameras), 0)
    if not cameras:
        raise OSError("no cameras")
    count = c_ulong()
    for _ in range(index + 1):
        method(cameras, 3, c_ulong, POINTER(c_void_p), POINTER(c_ulong))(
            cameras, 1, byref(found), byref(count))
        if not count.value:
            raise OSError("no such camera")
    method(found, 8, c_void_p, c_void_p, c_void_p, POINTER(c_void_p))(
        found, None, None, guid("56a86895-0ad4-11ce-b03a-0020af0ba770"), byref(device))
    method(device, 0, c_void_p, POINTER(c_void_p))(
        device, guid("C6E13370-30AC-11d0-A18C-00A0C9118956"), byref(control))
    return control
