from PyQt5.QtCore import *
from PyQt5.QtGui import *
from PyQt5.QtWidgets import *

from TouchStyle import TouchDialog


class TouchHandler(QObject):
    def __init__(self, parent):
        QObject.__init__(self, parent)

    def eventFilter(self, widget, event):
        if widget.inherits("FocusLineEdit"):
            return False

        if widget.inherits("QLineEdit"):
            if event.type() == QEvent.MouseButtonPress:  # TouchBegin
                text = widget.text()
                validator = widget.validator()
                if validator:
                    # simple heuristics as checking for QIntValidator does not seem to work
                    numbers_only = (
                        validator.validate("asd", 0)[0] != QValidator.Acceptable
                        and validator.validate("123", 0)[0] == QValidator.Acceptable
                    )
                else:
                    numbers_only = False

                keyboard = TouchKeyboard(widget, numbers_only)
                keyboard.set_text(text)
                keyboard.exec_()
                widget.setText(keyboard.text())

        return False


class TouchKeyboard(TouchDialog):
    """5x6 full-alphabet on-screen keyboard inspired by the original
    fischertechnik TXT layout (all 26 letters a-z on one screen without
    tab switching).
    """

    class KeyButton(QPushButton):
        """QPushButton that can optionally draw crisp vector glyphs for
        OK checkmark, Backspace, and Space so we never depend on missing
        Unicode glyphs in embedded fonts.
        """
        def __init__(self, text="", parent=None):
            super().__init__(text, parent)
            self.icon_kind = None

        def paintEvent(self, event):
            super().paintEvent(event)
            if not self.icon_kind:
                return
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing, True)
            cx = self.width() / 2.0
            cy = self.height() / 2.0

            if self.icon_kind == "ok":
                p.setPen(QPen(QColor("#FFFFFF"), 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                pts = QPolygonF([
                    QPointF(cx - 9, cy + 1),
                    QPointF(cx - 2, cy + 8),
                    QPointF(cx + 10, cy - 7),
                ])
                p.drawPolyline(pts)
            elif self.icon_kind == "back":
                # Backspace pentagon + X
                p.setPen(QPen(QColor("#FFFFFF"), 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.setBrush(Qt.NoBrush)
                poly = QPolygonF([
                    QPointF(cx - 11, cy),
                    QPointF(cx - 4, cy - 7),
                    QPointF(cx + 10, cy - 7),
                    QPointF(cx + 10, cy + 7),
                    QPointF(cx - 4, cy + 7),
                ])
                p.drawPolygon(poly)
                p.drawLine(QPointF(cx - 1, cy - 3.5), QPointF(cx + 6, cy + 3.5))
                p.drawLine(QPointF(cx + 6, cy - 3.5), QPointF(cx - 1, cy + 3.5))
            elif self.icon_kind == "space":
                # Clean bottom bracket for space bar
                p.setPen(QPen(QColor("#fcce04"), 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                pts = QPolygonF([
                    QPointF(cx - 10, cy - 1),
                    QPointF(cx - 10, cy + 4),
                    QPointF(cx + 10, cy + 4),
                    QPointF(cx + 10, cy - 1),
                ])
                p.drawPolyline(pts)
            p.end()

    # a subclassed QLineEdit that grabs focus once it has
    # been drawn for the first time
    class FocusLineEdit(QLineEdit):
        def __init__(self, parent=None):
            QLineEdit.__init__(self, parent)
            self.init = False

        def paintEvent(self, event):
            QLineEdit.paintEvent(self, event)
            if not self.init:
                self.setFocus()  # restore focus
                self.init = True

        def reset(self):
            self.init = False

    text_changed = pyqtSignal(str)

    # Special action tokens in the 5x6 key pages:
    #   "__NUM__"   -> switch to numbers/symbols page ("12!")
    #   "__SYM__"   -> switch to extra symbols page ("=+$")
    #   "__ABC__"   -> switch to uppercase letters ("ABC")
    #   "__abc__"   -> switch to lowercase letters ("abc")
    #   "__SPACE__" -> insert space ("␣")
    #   "__BACK__"  -> backspace ("⌫")
    #   "__EMPTY__" -> disabled spacer cell
    PAGES = {
        "lower": [
            ["a", "b", "c", "d", "e"],
            ["f", "g", "h", "i", "j"],
            ["k", "l", "m", "n", "o"],
            ["p", "q", "r", "s", "t"],
            ["u", "v", "w", "x", "y"],
            ["__NUM__", "__ABC__", "z", "__SPACE__", "__BACK__"],
        ],
        "upper": [
            ["A", "B", "C", "D", "E"],
            ["F", "G", "H", "I", "J"],
            ["K", "L", "M", "N", "O"],
            ["P", "Q", "R", "S", "T"],
            ["U", "V", "W", "X", "Y"],
            ["__NUM__", "__abc__", "Z", "__SPACE__", "__BACK__"],
        ],
        "num": [
            ["1", "2", "3", "4", "5"],
            ["6", "7", "8", "9", "0"],
            ["+", "-", "*", "/", "\\"],
            [".", ",", ";", ":", "^"],
            ["'", "`", '"', "=", "_"],
            ["__SYM__", "__abc__", "@", "__SPACE__", "__BACK__"],
        ],
        "sym": [
            ["(", "<", "?", ">", ")"],
            ["[", "{", "!", "}", "]"],
            ["#", "$", "%", "&", "§"],
            ["|", "~", "°", "_", "@"],
            ["ä", "ö", "ü", "ß", "€"],
            ["__NUM__", "__abc__", "__EMPTY__", "__SPACE__", "__BACK__"],
        ],
    }

    keys_numeric = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"]

    KEY_STYLE = (
        "QPushButton {"
        "  padding: 0px; margin: 0px;"
        "  font-size: 20px; font-weight: bold;"
        "  min-width: 0px; min-height: 0px;"
        "}"
    )
    MODE_KEY_STYLE = (
        "QPushButton {"
        "  padding: 0px; margin: 0px;"
        "  font-size: 13px; font-weight: bold;"
        "  color: #fcce04;"
        "  background-color: #194b7c;"
        "  border: 1px solid #4c86c0;"
        "  border-radius: 4px;"
        "  min-width: 0px; min-height: 0px;"
        "}"
        "QPushButton:pressed {"
        "  background-color: #fcce04; color: #0c2d4d;"
        "}"
    )
    BACK_KEY_STYLE = (
        "QPushButton {"
        "  padding: 0px; margin: 0px;"
        "  font-size: 18px; font-weight: bold;"
        "  color: white;"
        "  background-color: #a83232;"
        "  border: 1px solid #e06c6c;"
        "  border-radius: 4px;"
        "  min-width: 0px; min-height: 0px;"
        "}"
        "QPushButton:pressed {"
        "  background-color: #d94848;"
        "}"
    )
    OK_KEY_STYLE = (
        "QPushButton {"
        "  padding: 0px; margin: 0px;"
        "  font-size: 20px; font-weight: bold;"
        "  color: white;"
        "  background-color: #2b8a3e;"
        "  border: 1px solid #69db7c;"
        "  border-radius: 5px;"
        "  min-width: 40px; max-width: 44px;"
        "  min-height: 36px; max-height: 38px;"
        "}"
        "QPushButton:pressed {"
        "  background-color: #40c057;"
        "}"
    )

    def __init__(self, parent=None, only_numbers=False):
        super().__init__(None, parent)

        self.mode = "lower"
        self.only_numbers = only_numbers

        self.layout = QVBoxLayout(self.centralWidget)
        self.layout.setContentsMargins(4, 4, 4, 4)
        self.layout.setSpacing(4)

        w = self.width()
        h = self.height()

        # Top row: text input field + OK (checkmark) button
        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(4)

        self.line = self.FocusLineEdit()
        self.line.setProperty("nopopup", True)
        self.line.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.line.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.line.setFixedHeight(38)
        self.line.setStyleSheet("QLineEdit { font-size: 18px; padding: 2px 6px; }")
        top_row.addWidget(self.line, 1)

        ok_btn = self.KeyButton("")
        ok_btn.icon_kind = "ok"
        ok_btn.setStyleSheet(self.OK_KEY_STYLE)
        ok_btn.clicked.connect(self.close)
        top_row.addWidget(ok_btn, 0)

        self.layout.addLayout(top_row)

        if only_numbers:
            self._build_numeric_grid(w, h)
        else:
            self._build_full_grid()
            self._apply_mode("lower")

    def _build_numeric_grid(self, w, h):
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)

        cols = 3 if w < h else 4
        for cnt, ch in enumerate(self.keys_numeric):
            but = QPushButton(ch)
            but.setProperty("key_token", ch)
            but.setStyleSheet(self.KEY_STYLE)
            but.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            but.clicked.connect(self.key_pressed)
            grid.addWidget(but, cnt // cols, cnt % cols)

        back_btn = self.KeyButton("")
        back_btn.icon_kind = "back"
        back_btn.setStyleSheet(self.BACK_KEY_STYLE)
        back_btn.setAutoRepeat(True)
        back_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        back_btn.clicked.connect(self.key_erase)
        idx = len(self.keys_numeric)
        grid.addWidget(back_btn, idx // cols, idx % cols, 1, cols - (idx % cols))

        self.layout.addWidget(page, 1)

    def _build_full_grid(self):
        page = QWidget()
        self.grid = QGridLayout(page)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(3)

        self.buttons = []
        for r in range(6):
            row_btns = []
            for c in range(5):
                but = self.KeyButton("")
                but.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
                but.clicked.connect(self.key_pressed)
                self.grid.addWidget(but, r, c)
                row_btns.append(but)
            self.buttons.append(row_btns)

        self.layout.addWidget(page, 1)

    def _apply_mode(self, mode):
        self.mode = mode
        rows = self.PAGES[mode]
        for r in range(6):
            for c in range(5):
                token = rows[r][c]
                but = self.buttons[r][c]
                but.setProperty("key_token", token)
                but.icon_kind = None
                but.setAutoRepeat(False)
                but.setEnabled(True)
                but.setVisible(True)

                if token == "__NUM__":
                    but.setText("12!")
                    but.setStyleSheet(self.MODE_KEY_STYLE)
                elif token == "__SYM__":
                    but.setText("=+$")
                    but.setStyleSheet(self.MODE_KEY_STYLE)
                elif token == "__ABC__":
                    but.setText("ABC")
                    but.setStyleSheet(self.MODE_KEY_STYLE)
                elif token == "__abc__":
                    but.setText("abc")
                    but.setStyleSheet(self.MODE_KEY_STYLE)
                elif token == "__SPACE__":
                    but.setText("")
                    but.icon_kind = "space"
                    but.setStyleSheet(self.MODE_KEY_STYLE)
                elif token == "__BACK__":
                    but.setText("")
                    but.icon_kind = "back"
                    but.setStyleSheet(self.BACK_KEY_STYLE)
                    but.setAutoRepeat(True)
                elif token == "__EMPTY__":
                    but.setText("")
                    but.setEnabled(False)
                    but.setVisible(False)
                else:
                    # Escape '&' so Qt doesn't treat it as a mnemonic shortcut
                    but.setText("&&" if token == "&" else token)
                    but.setStyleSheet(self.KEY_STYLE)

    def set_text(self, text):
        self.line.setText(text)
        self.line.setCursorPosition(len(text))

    def key_erase(self):
        self.line.backspace()
        self.line.setFocus()

    def key_pressed(self):
        token = self.sender().property("key_token")
        if not token or token == "__EMPTY__":
            return

        if token == "__NUM__":
            self._apply_mode("num")
        elif token == "__SYM__":
            self._apply_mode("sym")
        elif token == "__ABC__":
            self._apply_mode("upper")
        elif token == "__abc__":
            self._apply_mode("lower")
        elif token == "__BACK__":
            self.line.backspace()
        elif token == "__SPACE__":
            self.line.insert(" ")
        else:
            self.line.insert(token)

        self.line.setFocus()

    def close(self):
        QDialog.close(self)

    def text(self):
        return self.line.text()
