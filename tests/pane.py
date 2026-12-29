"""A window to take hold of. It writes down what becomes of it, one line of JSON each.

    python -m tests.pane LOG KIND LEFT TOP RIGHT BOTTOM        (as it is seen)

KIND: "plain", "asks" (something in it is not saved, so it asks before it closes), or
"fixed" (it has only one size).
"""

import json
import os
import sys
import time

from palms import system

system.prepare()
for name in ("QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM", "QT_MAC_SET_RAISE_PROCESS"):
    os.environ.pop(name, None)                            # this one gets in front

from PySide6 import QtCore, QtWidgets                                          # noqa: E402


class Pane(QtWidgets.QLabel):
    def __init__(self, log, kind, box):
        super().__init__("PALMS tries itself out on this window.\nIt closes by itself.")
        self.log, self.kind, self.last = open(log, "a", encoding="utf-8"), kind, None
        self.setWindowTitle(f"PALMS test ({kind})")
        self.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        if kind == "fixed":
            self.setFixedSize(420, 260)
        self.wanted = box
        self.move(box[0], box[1])
        self.resize(box[2] - box[0], box[3] - box[1])
        self.show()
        self.activateWindow()
        QtCore.QTimer.singleShot(150, self.place)
        QtCore.QTimer.singleShot(700, self.ready)

    def place(self):
        """Put its edges, as they are seen, exactly there. By now it has a frame."""
        seen = self.seen()
        if self.kind != "fixed":
            self.resize(self.width() + self.wanted[2] - self.wanted[0] - (seen[2] - seen[0]),
                        self.height() + self.wanted[3] - self.wanted[1] - (seen[3] - seen[1]))
        seen, frame = self.seen(), self.frameGeometry()
        self.move(frame.x() + self.wanted[0] - seen[0], frame.y() + self.wanted[1] - seen[1])

    def note(self, what, **more):
        self.log.write(json.dumps({"what": what, "t": round(time.perf_counter(), 3), **more}) + "\n")
        self.log.flush()

    def seen(self):
        """Where its edges are seen. Windows has invisible borders around them."""
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            box = wintypes.RECT()
            ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(int(self.winId())), 9,
                                                       ctypes.byref(box), 16)
            return [box.left, box.top, box.right, box.bottom]
        frame = self.frameGeometry()
        return [frame.x(), frame.y(), frame.x() + frame.width(), frame.y() + frame.height()]

    def ready(self):
        self.note("ready", process=os.getpid())
        self.watch = QtCore.QTimer(self)
        self.watch.timeout.connect(self.look)
        self.watch.start(30)

    def look(self):
        now = {"state": "minimised" if self.isMinimized() else
               "maximised" if self.isMaximized() else "normal",
               "box": self.seen(), "active": self.isActiveWindow()}
        if now != self.last:
            self.last = now
            self.note("is", **now)

    def closeEvent(self, event):
        self.note("asked to close")
        if self.kind == "asks":
            event.ignore()
            question = QtWidgets.QMessageBox(self)
            question.setWindowTitle("PALMS test: save it?")
            question.setText("Something is not saved.")
            question.open()
            self.note("asks")
        else:
            self.note("closed")


if __name__ == "__main__":
    application = QtWidgets.QApplication(sys.argv)
    pane = Pane(sys.argv[1], sys.argv[2], [int(n) for n in sys.argv[3:7]])
    QtCore.QTimer.singleShot(90_000, application.quit)
    application.exec()
