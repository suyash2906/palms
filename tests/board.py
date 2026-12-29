"""A window to try PALMS on. It writes down what a mouse does to it, one line of JSON each.

    python -m tests.board LOG LEFT TOP WIDTH HEIGHT
"""

import json
import os
import re
import sys
import time

from palms import system

system.prepare()
for name in ("QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM", "QT_MAC_SET_RAISE_PROCESS"):
    os.environ.pop(name, None)                            # this one gets in front

from PySide6 import QtCore, QtGui, QtWidgets                                   # noqa: E402

Kind = QtCore.QEvent.Type


class Board(QtWidgets.QWidget):
    def __init__(self, log, box):
        super().__init__(None, QtCore.Qt.WindowType.WindowStaysOnTopHint)
        self.log = open(log, "a", encoding="utf-8")
        self.setWindowTitle("PALMS tries itself out here. This closes by itself.")
        self.text = QtWidgets.QPlainTextEdit(readOnly=True, objectName="text")
        self.text.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont)
        font.setStyleHint(QtGui.QFont.StyleHint.Monospace)
        font.setPixelSize(20)
        self.text.setFont(font)
        if os.environ.get("NO_MENU"):
            self.text.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.PreventContextMenu)
        self.text.setPlainText("\n".join(
            f"{i:03d} alpha bravo charlie delta echo foxtrot golf hotel " + "india juliett " * 12
            for i in range(400)))
        self.button = QtWidgets.QPushButton("a small button", objectName="button")
        self.button.setFixedSize(150, 32)
        column = QtWidgets.QVBoxLayout(self)
        column.addWidget(self.button)
        column.addWidget(self.text)
        self.button.clicked.connect(lambda: self.note("clicked"))
        self.text.selectionChanged.connect(
            lambda: self.note("selected", text=self.text.textCursor().selectedText()))
        self.text.verticalScrollBar().valueChanged.connect(lambda v: self.note("down to", line=v))
        self.text.horizontalScrollBar().valueChanged.connect(lambda v: self.note("across to", x=v))
        QtWidgets.QApplication.instance().installEventFilter(self)
        self.move(box[0], box[1])
        self.resize(box[2], box[3])
        self.show()
        QtCore.QTimer.singleShot(700, self.ready)

    def note(self, what, **more):
        spot = QtGui.QCursor.pos()
        self.log.write(json.dumps({"what": what, "t": round(time.perf_counter(), 3),
                                   "at": [spot.x(), spot.y()], **more}) + "\n")
        self.log.flush()

    @staticmethod
    def real(widget, x, y):
        """Where a point of a widget is on the desktop."""
        spot = widget.mapToGlobal(QtCore.QPoint(int(x), int(y)))
        return [spot.x(), spot.y()]

    def word(self, line, word):
        """The left end, the middle and the right end of a word."""
        cursor = QtGui.QTextCursor(self.text.document().findBlockByNumber(line))
        start = cursor.block().position() + re.search(word, cursor.block().text()).start()
        ends = []
        for position in (start, start + len(word)):
            cursor.setPosition(position)
            ends.append(self.text.cursorRect(cursor).center())
        y, port = ends[0].y(), self.text.viewport()
        return [self.real(port, x, y) for x in
                (ends[0].x(), (ends[0].x() + ends[1].x()) / 2, ends[1].x())]

    def box(self):
        frame = self.frameGeometry()
        return [frame.x(), frame.y(), frame.x() + frame.width(), frame.y() + frame.height()]

    def ready(self):
        self.note("ready", process=os.getpid(), box=self.box(), charlie=self.word(6, "charlie"),
                  bravo=self.word(9, "bravo"), echo=self.word(11, "echo"),
                  golf=self.word(14, "golf"),
                  button=self.real(self.button, self.button.width() / 2, self.button.height() / 2),
                  grip=[self.geometry().x() + 330, (self.box()[1] + self.geometry().y()) // 2])

    def moveEvent(self, _event):
        self.note("moved", box=self.box())

    def eventFilter(self, thing, event):
        kind, name = event.type(), thing.objectName() or type(thing).__name__
        if name == "text" or thing is self:
            return False                                  # they only hear of it a second time
        if name == "qt_scrollarea_viewport":
            name = "text"
        if thing.isWidgetType() and kind in (Kind.MouseButtonPress, Kind.MouseButtonRelease,
                                             Kind.MouseButtonDblClick):
            how = {Kind.MouseButtonPress: "press", Kind.MouseButtonRelease: "release",
                   Kind.MouseButtonDblClick: "double"}[kind]
            self.note(how, button=event.button().name[:-6].lower(), on=name)
        elif thing.isWidgetType() and kind == Kind.Wheel and name == "text":
            # A Mac tells how many pixels it is, the others how far the wheel was turned.
            self.note("wheel", by=[event.angleDelta().x(), event.angleDelta().y()],
                      zooms=bool(event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier))
        elif kind == Kind.Show and isinstance(thing, QtWidgets.QMenu):
            self.note("menu")
        return False


if __name__ == "__main__":
    application = QtWidgets.QApplication(sys.argv)
    board = Board(sys.argv[1], [int(n) for n in sys.argv[2:6]])
    QtCore.QTimer.singleShot(90_000, application.quit)
    application.exec()
