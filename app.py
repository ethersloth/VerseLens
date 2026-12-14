from __future__ import annotations
import html
import math
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from string import Template

from PySide6.QtCore import (
    QElapsedTimer, QEventLoop, QIODevice, QPointF, QRectF, QSize, QStandardPaths, Qt, QTimer, QUrl, Signal, QFile
)
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QInputDevice, QKeySequence, QPainter, QPainterPath,
    QPalette, QPen, QPixmap, QPolygonF, QShortcut
)
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QPushButton, QScrollArea, QScroller, QSizePolicy, QSlider,
    QSplashScreen, QStackedWidget, QTextBrowser, QTextEdit, QToolButton, QVBoxLayout, QWidget
)

from bible_app import db
from bible_app.recorder import Recorder

APP_NAME = "VerseLens"
APP_VERSION = "0.2.0"  # keep in sync with buildozer.spec
APP_SUBTITLE = "King James Bible · Notes & Sermons"
ORG_NAME = "Gregory Whitlock"

GRID_MIN_COLUMNS = 5
GRID_CELL_WIDTH = 96       # logical px per chapter/verse button when the grid has room for more columns
BOOK_CELL_WIDTH = 170      # logical px per book button
PAGE_MAX_WIDTH = 900       # settings, search, notes and bookmarks pages
SIDE_NOTE_MIN_WIDTH = 1000  # window width from which the note editor opens beside the text
SEARCH_PAGE_SIZE = 100

HIGHLIGHT_COLORS = [
    ("Yellow", "#fff59d"),
    ("Green", "#c5e1a5"),
    ("Blue", "#b3e5fc"),
    ("Pink", "#f8bbd0"),
    ("Orange", "#ffcc80"),
]

VIEW_MODES = [("chapter", "Chapter"), ("verse", "Single Verse"), ("range", "Verse Range")]

TAG_RE = re.compile(r"(?<![\w&])#(\w[\w-]*)")
ADDED_WORDS_RE = re.compile(r"\[([^\]]*)\]")
WORDS_OF_JESUS_RE = re.compile(r"‹([^›]*)›")
# The source closes and reopens ‹ › around words the translators added inside a saying
# ("‹Blessed› [are] ‹the poor›"); those words belong to the saying too.
JESUS_GAP_RE = re.compile(r"›([\s,;:\x01\x02]*(?:\[[^\]]*\][\s,;:\x01\x02]*)*)‹")  # \x01\x02: search hits

# Every colour is set explicitly: Android's own dark mode otherwise leaks into Qt's
# default palette and produces unreadable mixes (light text on light bars, etc.).
THEMES = {
    "dark": dict(
        window="#0e1420", base="#141c2b", alt="#1c2638", text="#e7eaf0", sub="#98a2b3",
        button="#172031", mid="#2a3549", accent="#6b9bff", sep="#232d40", on_accent="#ffffff",
        box="#98a2b3", hit="#5a4a12", red="#ff8a80", rec="#d32f2f",
    ),
    "light": dict(
        window="#f2f4f8", base="#ffffff", alt="#e9eef7", text="#1a2130", sub="#5f6b7d",
        button="#ffffff", mid="#d4dae4", accent="#2f6be0", sep="#e6eaf0", on_accent="#ffffff",
        box="#5f6b7d", hit="#fff1a8", red="#b71c1c", rec="#d32f2f",
    ),
}

STYLE = Template("""
QWidget { color: $text; }
QMainWindow, QStackedWidget > QWidget { background: $window; }
QFrame#appbar { border-bottom: 1px solid $mid; }
QFrame#bottombar { background: $base; border-top: 1px solid $mid; }
QFrame#notedock { background: $window; border-left: 1px solid $mid; }
QLabel { font-size: 12pt; }
QLabel#apptitle { font-size: 18pt; font-weight: 700; }
QLabel#appsub { font-size: 9pt; color: $sub; }
QLabel#fieldcaption { font-size: 10pt; color: $sub; }
QLabel#fieldvalue { font-size: 12pt; }
QLabel#pagetitle { font-size: 14pt; font-weight: 600; padding-left: 4px; }
QLabel#section { font-size: 11pt; font-weight: 600; padding-top: 10px; color: $accent; }
QLabel#hint { font-size: 10pt; color: $sub; }
QLabel#toast {
    background: $text; color: $window; border-radius: 18px; padding: 8px 18px; font-size: 11pt;
}
QToolButton#bar {
    min-height: 44px; min-width: 44px; padding: 0 6px;
    border: none; border-radius: 8px; font-size: 13pt; background: transparent;
}
QToolButton#bar:pressed { background: $alt; }
QToolButton#nav {
    border: none; border-radius: 10px; padding: 4px 0; background: transparent;
    font-size: 10pt; color: $accent;
}
QToolButton#nav:pressed, QToolButton#nav:checked { background: $alt; }
QPushButton {
    min-height: 44px; padding: 0 14px; font-size: 12pt;
    background: $button; color: $text; border: 1px solid $mid; border-radius: 10px;
}
QPushButton:pressed { background: $alt; }
QPushButton:checked, QPushButton#gridcell[current="true"], QPushButton#bookcell[current="true"] {
    background: $accent; color: $on_accent; border-color: $accent;
}
QPushButton#gridcell { min-width: 0; padding: 0; }
QPushButton#bookcell { min-width: 0; padding: 0 10px; text-align: left; }
QPushButton#field { padding: 0; text-align: left; }
QPushButton#setting { text-align: left; }
QPushButton#tag { min-height: 34px; padding: 0 12px; border-radius: 17px; font-size: 11pt; }
QPushButton#recbutton { background: $rec; color: #ffffff; border-color: $rec; font-weight: 600; }
QPushButton#recbutton:pressed { background: #b71c1c; }
QPushButton#recbanner {
    background: $rec; color: #ffffff; border: none; border-radius: 0; min-height: 40px;
    font-size: 11pt; font-weight: 600;
}
QFrame#panel { background: $base; border: 1px solid $mid; border-radius: 14px; }
QLabel#clock { font-size: 26pt; font-weight: 600; }
QSlider::groove:horizontal { height: 6px; background: $mid; border-radius: 3px; }
QSlider::sub-page:horizontal { background: $accent; border-radius: 3px; }
QSlider::handle:horizontal { background: $accent; width: 22px; margin: -8px 0; border-radius: 11px; }
QLineEdit {
    min-height: 44px; font-size: 12pt; padding: 0 8px;
    background: $button; border: 1px solid $mid; border-radius: 10px;
}
QTextEdit { font-size: 12pt; background: $base; border: 1px solid $mid; border-radius: 10px; }
QCheckBox { min-height: 44px; font-size: 12pt; spacing: 12px; }
QCheckBox::indicator { width: 22px; height: 22px; border-radius: 6px; }
QCheckBox::indicator:unchecked { border: 2px solid $box; background: $base; }
QCheckBox::indicator:checked { border: 2px solid $accent; background: $accent; image: url($check); }
QListWidget { font-size: 13pt; border: none; background: $window; }
QListWidget::item { padding: 10px 12px; border-bottom: 1px solid $sep; }
QListWidget::item:selected { background: $alt; color: $text; }
QFrame#sheet {
    background: $base;
    border-top-left-radius: 16px; border-top-right-radius: 16px;
}
QLabel#sheettitle { font-size: 14pt; font-weight: 600; }
QTextBrowser { border: none; background: $window; }
QTextBrowser#card { background: $base; border: 1px solid $mid; border-radius: 14px; }
QTextBrowser#versequote { background: $base; border: 1px solid $mid; border-radius: 10px; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { width: 4px; background: transparent; margin: 0; }
QScrollBar::handle:vertical { background: $mid; border-radius: 2px; min-height: 40px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {
    height: 0; background: transparent;
}
""")

def resource_path(*parts: str) -> Path:
    return Path(__file__).resolve().parent / "assets" / Path(*parts)

def app_icon() -> QIcon:
    p = resource_path("verselens_icon.png")
    return QIcon(str(p)) if p.exists() else QIcon()

def rounded_icon(size, dpr=1.0):
    """The app icon at size logical px, clipped to its rounded square: the PNG has white
    corners, which show on dark backgrounds."""
    src = QPixmap(str(resource_path("verselens_icon.png")))
    pix = QPixmap(int(size * dpr), int(size * dpr))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.transparent)
    if src.isNull():
        return pix
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    inset = size * 0.035
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(inset, inset, size - 2 * inset, size - 2 * inset), size * 0.2, size * 0.2)
    p.setClipPath(clip)
    p.drawPixmap(QRectF(0, 0, size, size), src, QRectF(src.rect()))
    p.end()
    return pix

def system_prefers_dark():
    hints = QGuiApplication.styleHints()
    scheme = getattr(hints, "colorScheme", None)
    if scheme is not None and hasattr(Qt, "ColorScheme"):
        return scheme() == Qt.ColorScheme.Dark
    return QGuiApplication.palette().color(QPalette.Window).lightness() < 128

def draw_icon(name, color, size=24, filled=False):
    """Line icons drawn on a 24-unit grid, so no icon font or SVG plugin is needed."""
    dpr = 3.0
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(dpr)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 24, size / 24)
    c = QColor(color)
    p.setPen(QPen(c, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    line = lambda *pts: p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in pts]))

    if name == "left":
        line((15, 5), (8, 12), (15, 19))
    elif name == "right":
        line((9, 5), (16, 12), (9, 19))
    elif name == "down":
        line((7, 10), (12, 15), (17, 10))
    elif name == "search":
        p.drawEllipse(QPointF(10.5, 10.5), 6.5, 6.5)
        line((15.5, 15.5), (20.5, 20.5))
    elif name == "note":
        doc = QPainterPath()
        doc.moveTo(6, 3); doc.lineTo(14, 3); doc.lineTo(19, 8); doc.lineTo(19, 21)
        doc.lineTo(6, 21); doc.closeSubpath()
        if filled:
            fill = QColor(c)
            fill.setAlpha(90)
            p.setBrush(fill)
        p.drawPath(doc)
        p.setBrush(Qt.NoBrush)
        line((14, 3), (14, 8), (19, 8))
        for y, x2 in ((12, 16), (15, 16), (18, 13)):
            line((9, y), (x2, y))
    elif name == "star":
        pts = []
        for i in range(10):
            r = 9 if i % 2 == 0 else 3.9
            a = math.radians(-90 + i * 36)
            pts.append(QPointF(12 + r * math.cos(a), 12.6 + r * math.sin(a)))
        if filled:
            p.setBrush(c)
        p.drawPolygon(QPolygonF(pts))
    elif name == "more":
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        for x in (5, 12, 19):
            p.drawEllipse(QPointF(x, 12), 2, 2)
    elif name == "vmore":
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        for y in (5, 12, 19):
            p.drawEllipse(QPointF(12, y), 2, 2)
    elif name == "mic":
        p.drawRoundedRect(QRectF(9, 2.5, 6, 11.5), 3, 3)
        arc = QPainterPath()
        arc.moveTo(5.5, 11)
        arc.cubicTo(5.5, 19.5, 18.5, 19.5, 18.5, 11)
        p.drawPath(arc)
        line((12, 17.4), (12, 21))
        line((8.5, 21), (15.5, 21))
    elif name == "dot":
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(QPointF(12, 12), 7, 7)
    elif name == "play":
        p.setBrush(c)
        p.drawPolygon(QPolygonF([QPointF(8, 5), QPointF(19, 12), QPointF(8, 19)]))
    elif name == "pause":
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(6.5, 5, 4, 14), 1, 1)
        p.drawRoundedRect(QRectF(13.5, 5, 4, 14), 1, 1)
    elif name == "stop":
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(6, 6, 12, 12), 2, 2)
    elif name == "check":
        p.setPen(QPen(c, 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        line((5, 12.5), (10, 17.5), (19, 7))
    p.end()
    return pm

def has_touchscreen():
    return QGuiApplication.platformName() == "android" or any(
        d.type() == QInputDevice.DeviceType.TouchScreen for d in QInputDevice.devices()
    )

def enable_touch_scroll(area):
    # Kinetic finger scrolling; mouse and wheel input behave as before.
    gesture = QScroller.TouchGesture
    android = QGuiApplication.platformName() == "android"
    if not isinstance(area, QTextEdit) and has_touchscreen():
        # Touchscreens (Android, Windows tablets) turn finger touches into mouse presses,
        # which lists and buttons act on before a touch scroller sees the drag. A mouse
        # gesture holds the press back until it is clear the finger is tapping.
        gesture = QScroller.LeftMouseButtonGesture
    QScroller.grabGesture(area.viewport(), gesture)
    if isinstance(area, QTextBrowser) and android:
        # Android can synthesize mouse drags from touch input.
        area.setTextInteractionFlags(
            area.textInteractionFlags()
            & ~(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        )

def bar_button(text="", tip=""):
    b = QToolButton()
    b.setObjectName("bar")
    b.setText(text)
    b.setToolTip(tip or text)
    b.setFocusPolicy(Qt.NoFocus)
    b.setIconSize(QSize(24, 24))
    return b

def scripture_html(text, red=None):
    """KJV text as HTML.

    The source text marks words the translators added with [brackets] (shown in italics,
    as printed KJVs do), the words of Jesus with ‹ › (shown in red when red is a colour,
    otherwise plain) and 1611 paragraph starts with ¶ (dropped).
    """
    text = JESUS_GAP_RE.sub(r"\1", text.replace("¶", ""))
    out = ADDED_WORDS_RE.sub(r"<i>\1</i>", html.escape(text))
    span = f"<span style='color:{red};'>\\1</span>" if red else r"\1"
    out = WORDS_OF_JESUS_RE.sub(span, out)
    return re.sub(r"\s{2,}", " ", out).strip()

def scripture_plain(text):
    """KJV text for copying: none of the source's marker characters."""
    text = ADDED_WORDS_RE.sub(r"\1", text)
    text = text.replace("¶", "").replace("‹", "").replace("›", "")
    return re.sub(r"\s+", " ", text).strip()

def verse_label(book, chapter, start, end):
    if start == db.CHAPTER_NOTE:
        return f"{book} {chapter}"
    if start == end:
        return f"{book} {chapter}:{start}"
    return f"{book} {chapter}:{start}–{end}"

def local_time(ts, with_time=False):
    """SQLite CURRENT_TIMESTAMP (UTC) as local time."""
    try:
        t = datetime.fromisoformat(ts).replace(tzinfo=timezone.utc).astimezone()
    except (TypeError, ValueError):
        return ts or ""
    return t.strftime("%Y-%m-%d %H:%M" if with_time else "%Y-%m-%d")

def clock(ms, hours=False):
    """Milliseconds as M:SS, or H:MM:SS when long (or hours=True)."""
    s = max(0, int(ms) // 1000)
    h, m, s = s // 3600, s // 60 % 60, s % 60
    return f"{h}:{m:02d}:{s:02d}" if h or hours else f"{m}:{s:02d}"

def copy_file_to(src, dest):
    """Copy a local file to a path or content:// URI (through QFile, like write_text_file)."""
    f = QFile(dest)
    if not f.open(QIODevice.WriteOnly | QIODevice.Truncate):
        raise OSError(f.errorString())
    with open(src, "rb") as data:
        while chunk := data.read(1 << 20):
            if f.write(chunk) != len(chunk):
                err = f.errorString()
                f.close()
                raise OSError(err)
    f.close()

def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"

def note_tags(text):
    return sorted({t.lower() for t in TAG_RE.findall(text)})

def write_text_file(path, text):
    """Write through QFile so Android content:// URIs from the file dialog work too."""
    f = QFile(path)
    if not f.open(QIODevice.WriteOnly | QIODevice.Truncate):
        raise OSError(f.errorString())
    f.write(text.encode("utf-8"))
    f.close()

def read_text_file(path):
    f = QFile(path)
    if not f.open(QIODevice.ReadOnly):
        raise OSError(f.errorString())
    data = bytes(f.readAll())
    f.close()
    return data.decode("utf-8-sig")

class IconBrowser(QTextBrowser):
    """QTextBrowser that serves <img src='icon:theme/name'> from drawn icons."""

    def __init__(self, icon_image):
        super().__init__()
        self.icon_image = icon_image
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        enable_touch_scroll(self)

    def loadResource(self, rtype, url):
        if url.scheme() == "icon":
            return self.icon_image(url.path())
        return super().loadResource(rtype, url)

class FieldButton(QPushButton):
    """Tappable dropdown-style field: small caption over a value, chevron on the right."""

    def __init__(self, caption=None):
        super().__init__()
        self.setObjectName("field")
        self.setFocusPolicy(Qt.NoFocus)
        lay = QHBoxLayout(self)
        # Let the row's stretch factors decide the width instead of the labels' text.
        lay.setSizeConstraint(QLayout.SetNoConstraint)
        lay.setContentsMargins(10, 4, 6, 4)
        lay.setSpacing(2)
        col = QVBoxLayout()
        col.setSpacing(0)
        labels = []
        if caption:
            cap = QLabel(caption)
            cap.setObjectName("fieldcaption")
            col.addWidget(cap)
            labels.append(cap)
        self.value = QLabel()
        self.value.setObjectName("fieldvalue")
        self.value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        col.addWidget(self.value)
        lay.addLayout(col, 1)
        self.chevron = QLabel()
        lay.addWidget(self.chevron)
        for w in labels + [self.value, self.chevron]:
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setMinimumHeight(58 if caption else 44)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def set_value(self, text):
        self.value.setText(text)

    def sizeHint(self):
        return self.layout().sizeHint().expandedTo(self.minimumSize())

class Column(QWidget):
    """Holds one widget centred, no wider than a maximum, so wide windows keep readable lines."""

    def __init__(self, inner, max_width=PAGE_MAX_WIDTH):
        super().__init__()
        self.inner = inner
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addStretch(1)
        lay.addWidget(inner, 1000)
        lay.addStretch(1)
        inner.setMaximumWidth(max_width)

    def set_max_width(self, w):
        self.inner.setMaximumWidth(int(w))

class Page(QWidget):
    """Full-screen page: an app bar (back button, title, extra buttons) over a body."""

    def __init__(self, title="", max_width=None):
        super().__init__()
        self.bar = QFrame()
        self.bar.setObjectName("appbar")
        self.bar_layout = QHBoxLayout(self.bar)
        self.bar_layout.setContentsMargins(4, 4, 4, 4)
        self.bar_layout.setSpacing(2)

        self.back_button = bar_button(tip="Back")
        self.bar_layout.addWidget(self.back_button)

        self.title = QLabel(title)
        self.title.setObjectName("pagetitle")
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.bar_layout.addWidget(self.title, 1)

        self.body = QVBoxLayout()
        self.body.setContentsMargins(12, 8, 12, 8)
        self.body.setSpacing(8)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.bar)
        if max_width:
            holder = QWidget()
            holder.setLayout(self.body)
            root.addWidget(Column(holder, max_width), 1)
        else:
            root.addLayout(self.body, 1)

    def add_bar_widget(self, w):
        self.bar_layout.addWidget(w)

class Toast(QLabel):
    """Short message floating above the bottom of the window."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.timer = QTimer(self, singleShot=True, timeout=self.hide)
        self.hide()

    def show_message(self, text, ms=1800):
        self.setText(text)
        self.adjustSize()
        p = self.parentWidget()
        self.move((p.width() - self.width()) // 2, p.height() - self.height() - 110)
        self.raise_()
        self.show()
        self.timer.start(ms)

class VerseSheet(QWidget):
    """Bottom sheet of verse actions drawn over the main window."""

    chosen = Signal(str, int, str)  # action, verse, argument

    def __init__(self, parent):
        super().__init__(parent)
        self.verse = 0
        self.hide()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch(1)

        self.panel = QFrame()
        self.panel.setObjectName("sheet")
        self.panel.setMaximumWidth(640)
        pl = QVBoxLayout(self.panel)
        pl.setContentsMargins(16, 14, 16, 16)
        pl.setSpacing(8)

        self.title = QLabel()
        self.title.setObjectName("sheettitle")
        self.title.setWordWrap(True)
        pl.addWidget(self.title)

        self.note_b = QPushButton()
        self.new_note_b = QPushButton("New note on this verse")
        self.bookmark_b = QPushButton()
        self.copy_b = QPushButton("Copy verse")
        for b, action in ((self.note_b, "note"), (self.new_note_b, "newnote"),
                          (self.bookmark_b, "bookmark"), (self.copy_b, "copy")):
            b.clicked.connect(lambda _=False, a=action: self._choose(a))
            pl.addWidget(b)

        section = QLabel("Highlight")
        section.setObjectName("section")
        pl.addWidget(section)
        row = QHBoxLayout()
        row.setSpacing(8)
        for name, color in HIGHLIGHT_COLORS:
            s = QPushButton()
            s.setToolTip(name)
            s.setFixedSize(44, 44)
            s.setStyleSheet(
                f"QPushButton{{background:{color};border:1px solid #888;"
                f"border-radius:22px;min-height:0;padding:0;}}"
            )
            s.clicked.connect(lambda _=False, c=color: self._choose("highlight", c))
            row.addWidget(s)
        clear = QPushButton("None")
        clear.clicked.connect(lambda: self._choose("clear"))
        row.addWidget(clear, 1)
        pl.addLayout(row)

        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.hide)
        pl.addWidget(cancel)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.addStretch(1)
        bottom.addWidget(self.panel, 1000)
        bottom.addStretch(1)
        outer.addLayout(bottom)

    def open(self, verse, reference, note_count, bookmarked):
        self.verse = verse
        self.title.setText(reference)
        self.note_b.setText({0: "Add note", 1: "Edit note"}.get(note_count, f"Notes ({note_count})"))
        self.new_note_b.setVisible(note_count > 0)
        self.bookmark_b.setText("Remove bookmark" if bookmarked else "Bookmark")
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()

    def _choose(self, action, arg=""):
        self.hide()
        self.chosen.emit(action, self.verse, arg)

    def mousePressEvent(self, e):
        if not self.panel.geometry().contains(e.position().toPoint()):
            self.hide()

    def paintEvent(self, e):
        QPainter(self).fillRect(self.rect(), QColor(0, 0, 0, 120))

class NoteEditor(QWidget):
    """Editor for one note: reference and verse range, the verses themselves, then the text."""

    done = Signal()
    delete = Signal()
    pick_start = Signal()
    pick_end = Signal()

    def __init__(self, icon_image):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 10)
        lay.setSpacing(8)

        head = QHBoxLayout()
        self.ref = QLabel()
        self.ref.setObjectName("sheettitle")
        self.ref.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        head.addWidget(self.ref, 1)
        self.delete_b = QPushButton("Delete")
        self.done_b = QPushButton("Done")
        # Shown while a sermon is being recorded: puts the recording time in the note.
        self.time_b = QPushButton("Time")
        self.time_b.setToolTip("Insert the recording time")
        self.time_b.setFocusPolicy(Qt.NoFocus)
        self.time_b.hide()
        head.addWidget(self.time_b)
        head.addWidget(self.delete_b)
        head.addWidget(self.done_b)
        lay.addLayout(head)

        self.range_row = QWidget()
        rr = QHBoxLayout(self.range_row)
        rr.setContentsMargins(0, 0, 0, 0)
        rr.setSpacing(8)
        self.start_field = FieldButton("From verse")
        self.end_field = FieldButton("To verse")
        rr.addWidget(self.start_field, 1)
        rr.addWidget(self.end_field, 1)
        lay.addWidget(self.range_row)

        self.quote = IconBrowser(icon_image)
        self.quote.setObjectName("versequote")
        self.quote.document().setDocumentMargin(10)
        self.quote.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay.addWidget(self.quote)

        self.editor = QTextEdit()
        self.editor.setAcceptRichText(False)
        self.editor.setPlaceholderText("Write your note here…  Add #tags to group notes.")
        lay.addWidget(self.editor, 3)

        self.status = QLabel()
        self.status.setObjectName("hint")
        lay.addWidget(self.status)

        self.done_b.clicked.connect(self.done)
        self.delete_b.clicked.connect(self.delete)
        self.quote_max_share = 0.35
        self.start_field.clicked.connect(self.pick_start)
        self.end_field.clicked.connect(self.pick_end)

    def fit_quote(self):
        """Size the verse quote to its text, up to a share of the editor's height."""
        doc = self.quote.document()
        doc.setTextWidth(self.quote.viewport().width())
        wanted = int(doc.size().height()) + 2 * self.quote.frameWidth() + 4
        cap = max(80, int(self.height() * self.quote_max_share))
        self.quote.setFixedHeight(min(wanted, cap))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self.fit_quote)

class MainWindow(QMainWindow):
    READER, BOOKS, GRID, SEARCH, SETTINGS, PICKER, NOTE, TEXT, NOTES, MARKS, RECORD = range(11)

    def __init__(self):
        super().__init__()
        self.translation = db.translation()
        self.books_by_number = db.book_names()
        self.book_rows = [(int(b["book_number"]), b["name"], b["testament"]) for b in db.get_books()]

        self.book_number, self.chapter = 1, 1
        pos = db.get_setting("position", "1:1").split(":")
        if len(pos) == 2 and pos[0].isdigit() and pos[1].isdigit() and int(pos[0]) in self.books_by_number:
            self.book_number, self.chapter = int(pos[0]), int(pos[1])
        self.chapter_numbers = []  # chapters of the current book
        self.verse_numbers = []    # verses of the current chapter
        self.verse_start = None
        self.verse_end = None
        self.rows = []
        self.verse_notes = {}
        self.font_size = int(db.get_setting("font_size", "14"))
        saved_dark = db.get_setting("dark", None)
        self.dark = system_prefers_dark() if saved_dark is None else saved_dark == "1"
        self.red_letter = db.get_setting("red_letter", "1") == "1"
        self.view_mode = db.get_setting("view_mode", "chapter")
        if self.view_mode not in dict(VIEW_MODES):
            self.view_mode = "chapter"

        self.history = []
        self.list_pick = None
        self.grid_pick = None
        self.grid_args = None
        self.book_columns = None
        self.note = None          # dict(id, b, c, start, end) of the note being edited
        self.note_docked = False
        self.notes_tag = None
        self.search_query = ""
        self.search_matches = []  # every matching verse
        self.search_shown = 0
        self.icon_cache = {}
        self.recorder = Recorder(self)
        self.rec_link = None        # (book_number, chapter) the next recording is linked to
        self.player = None          # QMediaPlayer, created on first playback
        self.player_rec = None      # recording row loaded in the player
        self.rec_delete_pending = None

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(430, 880)

        self.note_timer = QTimer(self, singleShot=True, interval=800, timeout=self._autosave_note)

        self._build()
        self._connect()
        self._apply_theme()
        self._init_nav()
        QGuiApplication.instance().applicationStateChanged.connect(self._app_state_changed)
        # Give a note being typed the room the bottom bar would take while the keyboard is up.
        QGuiApplication.inputMethod().visibleChanged.connect(
            lambda: self.bottom_bar.setVisible(not QGuiApplication.inputMethod().isVisible()))

    # ----- theme and icons -----

    @property
    def theme_name(self):
        return "dark" if self.dark else "light"

    @property
    def theme(self):
        return THEMES[self.theme_name]

    def _pixmap(self, name, color=None, filled=False, size=24):
        key = (name, color or self.theme["accent"], filled, size)
        if key not in self.icon_cache:
            self.icon_cache[key] = draw_icon(name, key[1], size, filled)
        return self.icon_cache[key]

    def _icon(self, name, color=None, filled=False):
        return QIcon(self._pixmap(name, color, filled))

    def _html_icon(self, path):
        # path is "<theme>/<name>" or "<theme>/<name>_on"
        _, _, name = path.partition("/")
        filled = name.endswith("_on")
        base = name[:-3] if filled else name
        color = self.theme["accent"] if filled else self.theme["sub"]
        return self._pixmap(base, color, filled).toImage()

    def _check_image(self):
        """Checkbox tick as a file, because style sheets can only load images from paths."""
        base = Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation))
        base.mkdir(parents=True, exist_ok=True)
        path = base / "check.png"
        if not path.exists():
            pm = draw_icon("check", "#ffffff", 22)
            pm.setDevicePixelRatio(1)
            pm.save(str(path))
        return path.as_posix()

    def _apply_theme(self):
        t = self.theme
        p = QPalette()
        for role, key in (
            (QPalette.Window, "window"), (QPalette.WindowText, "text"), (QPalette.Base, "base"),
            (QPalette.AlternateBase, "alt"), (QPalette.Text, "text"), (QPalette.Button, "button"),
            (QPalette.ButtonText, "text"), (QPalette.Highlight, "accent"),
            (QPalette.HighlightedText, "on_accent"), (QPalette.Mid, "mid"),
            (QPalette.Midlight, "alt"), (QPalette.Dark, "sub"), (QPalette.Shadow, "mid"), (QPalette.Link, "accent"), (QPalette.LinkVisited, "accent"),
            (QPalette.PlaceholderText, "sub"), (QPalette.ToolTipBase, "base"),
            (QPalette.ToolTipText, "text"),
        ):
            p.setColor(role, QColor(t[key]))
        for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
            p.setColor(QPalette.Disabled, role, QColor(t["sub"]))
        app = QApplication.instance()
        app.setPalette(p)
        app.setStyleSheet(STYLE.substitute(t, check=self._check_image()))

        for page in (self.stack.widget(i) for i in range(self.stack.count())):
            if isinstance(page, Page):
                page.back_button.setIcon(self._icon("left", t["text"]))
        for b in (self.menu_button, self.compact_menu_b):
            b.setIcon(self._icon("vmore", t["text"]))
        self.search_icon_action.setIcon(self._icon("search", t["sub"]))
        for f in (self.book_field, self.chapter_field, self.view_field, self.verse_field,
                  self.note_editor.start_field, self.note_editor.end_field):
            f.chevron.setPixmap(self._pixmap("down", t["sub"], size=16))
        for b, name in self.nav_icons:
            b.setIcon(self._icon(name))
        self._update_recording_ui()
        self._player_progress()
        self._apply_font()

    # ----- layout -----

    def _build(self):
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self.note_editor = NoteEditor(self._html_icon)
        for build in (
            self._build_reader, self._build_books, self._build_grid, self._build_search,
            self._build_settings, self._build_picker, self._build_note, self._build_text,
            self._build_notes, self._build_marks, self._build_record,
        ):
            self.stack.addWidget(build())
        self.sheet = VerseSheet(self)
        self.toast = Toast(self)

    def _build_reader(self):
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)
        root.addLayout(middle, 1)

        reading = QWidget()
        rl = QVBoxLayout(reading)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)

        top = QVBoxLayout()
        top.setContentsMargins(12, 10, 8, 8)
        top.setSpacing(8)

        self.header = QWidget()
        header = QHBoxLayout(self.header)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(rounded_icon(46, self.devicePixelRatioF() or 1.0))
        header.addWidget(logo)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel(APP_NAME)
        title.setObjectName("apptitle")
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        sub = QLabel(APP_SUBTITLE)
        sub.setObjectName("appsub")
        sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        titles.addWidget(title)
        titles.addWidget(sub)
        header.addLayout(titles, 1)
        self.menu_button = bar_button(tip="Settings")
        header.addWidget(self.menu_button)
        top.addWidget(self.header)

        fields = QHBoxLayout()
        fields.setSpacing(8)
        self.book_field = FieldButton("Book")
        self.chapter_field = FieldButton("Chapter")
        self.view_field = FieldButton("View")
        self.verse_field = FieldButton("Verse")
        for f, stretch in ((self.book_field, 3), (self.chapter_field, 2), (self.view_field, 3), (self.verse_field, 2)):
            fields.addWidget(f, stretch)
        # Settings button for landscape, where the header row is hidden to give the text more room.
        self.compact_menu_b = bar_button(tip="Settings")
        fields.addWidget(self.compact_menu_b)
        top.addLayout(fields)

        self.quick_search = QLineEdit()
        self.quick_search.setPlaceholderText("Search the King James Bible…")
        self.quick_search.setClearButtonEnabled(True)
        # Don't take focus (and pop up the keyboard) until tapped.
        self.quick_search.setFocusPolicy(Qt.ClickFocus)
        self.search_icon_action = self.quick_search.addAction(QIcon(), QLineEdit.LeadingPosition)
        top.addWidget(self.quick_search)
        rl.addLayout(top)

        card_wrap = QVBoxLayout()
        card_wrap.setContentsMargins(12, 0, 12, 10)
        self.reader = IconBrowser(self._html_icon)
        self.reader.setObjectName("card")
        self.reader.document().setDocumentMargin(14)
        self.reader.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        card_wrap.addWidget(self.reader)
        rl.addLayout(card_wrap, 1)

        middle.addWidget(reading, 1)

        # Note editor beside the text on wide screens (tablet landscape, desktop).
        self.note_dock = QFrame()
        self.note_dock.setObjectName("notedock")
        self.note_dock_layout = QVBoxLayout(self.note_dock)
        self.note_dock_layout.setContentsMargins(0, 0, 0, 0)
        self.note_dock.hide()
        middle.addWidget(self.note_dock)

        bottom = self.bottom_bar = QFrame()
        bottom.setObjectName("bottombar")
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(6, 4, 6, 4)
        bl.setSpacing(2)
        self.prev_b = QToolButton()
        self.search_b = QToolButton()
        self.notes_b = QToolButton()
        self.marks_b = QToolButton()
        self.record_b = QToolButton()
        self.next_b = QToolButton()
        self.nav_icons = [
            (self.prev_b, "left"), (self.search_b, "search"), (self.notes_b, "note"),
            (self.marks_b, "star"), (self.record_b, "mic"), (self.next_b, "right"),
        ]
        for b, text in zip((b for b, _ in self.nav_icons),
                           ("Previous", "Search", "Notes", "Bookmarks", "Record", "Next")):
            b.setObjectName("nav")
            b.setText(text)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIconSize(QSize(26, 26))
            b.setFocusPolicy(Qt.NoFocus)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            b.setMinimumHeight(60)
            bl.addWidget(b)
        # While recording: a red bar above the buttons that leads back to the recorder.
        self.rec_banner = QPushButton()
        self.rec_banner.setObjectName("recbanner")
        self.rec_banner.setFocusPolicy(Qt.NoFocus)
        self.rec_banner.hide()
        root.addWidget(self.rec_banner)
        root.addWidget(bottom)
        return page

    def _scroll_area(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        enable_touch_scroll(scroll)
        return scroll

    def _build_books(self):
        page = Page("Book")
        page.body.setContentsMargins(0, 0, 0, 0)
        self.books_scroll = self._scroll_area()
        page.body.addWidget(self.books_scroll, 1)
        return page

    def _build_grid(self):
        page = Page()
        self.grid_page = page
        self.grid_scroll = self._scroll_area()
        page.body.addWidget(self.grid_scroll, 1)
        return page

    def _build_search(self):
        page = Page("Search", PAGE_MAX_WIDTH)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Words or a \"quoted phrase\"…")
        self.search.setClearButtonEnabled(True)
        self.search_go = QPushButton("Go")
        row.addWidget(self.search, 1)
        row.addWidget(self.search_go)
        page.body.addLayout(row)
        self.search_results = IconBrowser(self._html_icon)
        page.body.addWidget(self.search_results, 1)
        return page

    def _build_settings(self):
        page = Page("Settings")
        page.body.setContentsMargins(0, 0, 0, 0)
        scroll = self._scroll_area()
        inner = QWidget()
        l = QVBoxLayout(inner)
        l.setContentsMargins(16, 8, 16, 16)
        l.setSpacing(8)

        def section(text):
            s = QLabel(text)
            s.setObjectName("section")
            l.addWidget(s)

        def setting_button(text=""):
            b = QPushButton(text)
            b.setObjectName("setting")
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            l.addWidget(b)
            return b

        section("Display")
        size_row = QHBoxLayout()
        size_row.addWidget(QLabel("Text size"), 1)
        self.a_minus = QPushButton("A−")
        self.size_label = QLabel()
        self.size_label.setAlignment(Qt.AlignCenter)
        self.size_label.setMinimumWidth(56)
        self.a_plus = QPushButton("A+")
        size_row.addWidget(self.a_minus)
        size_row.addWidget(self.size_label)
        size_row.addWidget(self.a_plus)
        l.addLayout(size_row)
        self.dark_box = QCheckBox("Dark theme")
        l.addWidget(self.dark_box)
        self.red_box = QCheckBox("Words of Jesus in red")
        l.addWidget(self.red_box)

        section("Notes, bookmarks & highlights")
        self.export_md_b = setting_button("Export notes as a document (Markdown)…")
        self.copy_notes_b = setting_button("Copy all notes")
        self.backup_b = setting_button("Back up notes, bookmarks && highlights…")
        self.restore_b = setting_button("Restore from a backup…")
        hint = QLabel("Your notes are stored only on this device. Back them up before uninstalling "
                      "or moving to a new device.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        l.addWidget(hint)

        section(APP_NAME)
        self.kjv_info_b = setting_button("About the King James text")
        self.about_b = setting_button(f"About {APP_NAME}")
        l.addStretch(1)

        scroll.setWidget(Column(inner))
        page.body.addWidget(scroll, 1)
        return page

    def _build_picker(self):
        page = Page(max_width=PAGE_MAX_WIDTH)
        self.picker_page = page
        page.body.setContentsMargins(0, 0, 0, 0)
        self.picker = QListWidget()
        self.picker.setWordWrap(True)
        self.picker.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        enable_touch_scroll(self.picker)
        page.body.addWidget(self.picker, 1)
        return page

    def _build_note(self):
        page = Page("Note", PAGE_MAX_WIDTH)
        page.body.setContentsMargins(0, 0, 0, 0)
        self.note_page = page
        page.body.addWidget(self.note_editor, 1)
        return page

    def _build_text(self):
        page = Page(max_width=PAGE_MAX_WIDTH)
        self.text_page = page
        page.body.setContentsMargins(0, 0, 0, 0)
        self.text_browser = QTextBrowser()
        self.text_browser.setOpenExternalLinks(True)
        self.text_browser.document().setDocumentMargin(12)
        enable_touch_scroll(self.text_browser)
        page.body.addWidget(self.text_browser, 1)
        return page

    def _build_notes(self):
        page = Page("Notes", PAGE_MAX_WIDTH)
        self.notes_export_b = bar_button("Export")
        page.add_bar_widget(self.notes_export_b)
        self.notes_filter = QLineEdit()
        self.notes_filter.setPlaceholderText("Find in notes…")
        self.notes_filter.setClearButtonEnabled(True)
        page.body.addWidget(self.notes_filter)
        self.tags_scroll = QScrollArea()
        self.tags_scroll.setWidgetResizable(True)
        self.tags_scroll.setFrameShape(QFrame.NoFrame)
        self.tags_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tags_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tags_scroll.setFixedHeight(44)
        QScroller.grabGesture(self.tags_scroll.viewport(), QScroller.LeftMouseButtonGesture)
        page.body.addWidget(self.tags_scroll)
        self.notes_list = IconBrowser(self._html_icon)
        page.body.addWidget(self.notes_list, 1)
        return page

    def _build_marks(self):
        page = Page("Bookmarks & highlights", PAGE_MAX_WIDTH)
        self.marks_list = IconBrowser(self._html_icon)
        page.body.addWidget(self.marks_list, 1)
        return page

    def _build_record(self):
        page = Page("Sermon recordings")
        page.body.setContentsMargins(0, 0, 0, 0)
        scroll = self._scroll_area()
        inner = QWidget()
        l = QVBoxLayout(inner)
        l.setContentsMargins(12, 8, 12, 16)
        l.setSpacing(10)

        # Recorder
        rec = QFrame()
        rec.setObjectName("panel")
        rl = QVBoxLayout(rec)
        rl.setContentsMargins(14, 12, 14, 14)
        rl.setSpacing(8)
        top = QHBoxLayout()
        self.rec_clock = QLabel("0:00:00")
        self.rec_clock.setObjectName("clock")
        top.addWidget(self.rec_clock)
        self.rec_state = QLabel()
        self.rec_state.setObjectName("hint")
        top.addWidget(self.rec_state, 1)
        rl.addLayout(top)
        self.rec_title = QLineEdit()
        self.rec_title.setPlaceholderText("Title, e.g. the speaker or sermon name (optional)")
        self.rec_title.setClearButtonEnabled(True)
        rl.addWidget(self.rec_title)
        self.rec_passage = QLabel()
        self.rec_passage.setObjectName("hint")
        self.rec_passage.setWordWrap(True)
        rl.addWidget(self.rec_passage)
        buttons = QHBoxLayout()
        self.rec_start_b = QPushButton("Start recording")
        self.rec_start_b.setObjectName("recbutton")
        self.rec_pause_b = QPushButton("Pause")
        self.rec_stop_b = QPushButton("Stop && save")
        for b in (self.rec_start_b, self.rec_pause_b, self.rec_stop_b):
            b.setFocusPolicy(Qt.NoFocus)
            buttons.addWidget(b, 1)
        rl.addLayout(buttons)
        tip = QLabel("Recording keeps going while you read, take notes, switch apps or turn the screen "
                     "off. Tap the red bar to come back here. In a note, Time inserts the recording time.")
        tip.setObjectName("hint")
        tip.setWordWrap(True)
        rl.addWidget(tip)
        l.addWidget(rec)

        # Player for the chosen recording
        self.player_panel = QFrame()
        self.player_panel.setObjectName("panel")
        pl = QVBoxLayout(self.player_panel)
        pl.setContentsMargins(14, 12, 14, 14)
        pl.setSpacing(8)
        self.play_title = QLineEdit()
        self.play_title.setToolTip("Rename the recording")
        pl.addWidget(self.play_title)
        self.play_info = QLabel()
        self.play_info.setObjectName("hint")
        self.play_info.setWordWrap(True)
        self.play_info.setTextFormat(Qt.RichText)
        pl.addWidget(self.play_info)
        self.play_slider = QSlider(Qt.Horizontal)
        self.play_slider.setMinimumHeight(36)
        pl.addWidget(self.play_slider)
        controls = QHBoxLayout()
        self.play_time = QLabel("0:00 / 0:00")
        controls.addWidget(self.play_time, 1)
        self.back15_b = QPushButton("−15s")
        self.play_b = QPushButton()
        self.play_b.setIconSize(QSize(26, 26))
        self.play_b.setMinimumWidth(72)
        self.fwd30_b = QPushButton("+30s")
        for b in (self.back15_b, self.play_b, self.fwd30_b):
            b.setFocusPolicy(Qt.NoFocus)
            controls.addWidget(b)
        pl.addLayout(controls)
        actions = QHBoxLayout()
        self.play_open_b = QPushButton("Open passage")
        self.play_save_b = QPushButton("Save a copy…")
        self.play_delete_b = QPushButton("Delete")
        for b in (self.play_open_b, self.play_save_b, self.play_delete_b):
            b.setFocusPolicy(Qt.NoFocus)
            actions.addWidget(b, 1)
        pl.addLayout(actions)
        self.player_panel.hide()
        l.addWidget(self.player_panel)

        self.rec_list = IconBrowser(self._html_icon)
        self.rec_list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rec_list.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        l.addWidget(self.rec_list)
        l.addStretch(1)

        scroll.setWidget(Column(inner))
        page.body.addWidget(scroll, 1)
        return page

    def _connect(self):
        for i in range(self.stack.count()):
            p = self.stack.widget(i)
            if isinstance(p, Page):
                p.back_button.clicked.connect(self.go_back)
        QShortcut(QKeySequence(Qt.Key_Back), self, self.go_back)
        QShortcut(QKeySequence(Qt.Key_Escape), self, self.go_back)

        for b in (self.menu_button, self.compact_menu_b):
            b.clicked.connect(lambda: self.show_page(self.SETTINGS))
        self.book_field.clicked.connect(self.open_books)
        self.chapter_field.clicked.connect(lambda: self.open_chapter_grid(self.book_number))
        self.view_field.clicked.connect(self.open_view_picker)
        self.verse_field.clicked.connect(self.open_verse_grid)
        self.quick_search.returnPressed.connect(self._quick_search)
        self.search_icon_action.triggered.connect(self._quick_search)

        self.prev_b.clicked.connect(self.previous)
        self.next_b.clicked.connect(self.next_chapter)
        self.search_b.clicked.connect(self.open_search)
        self.notes_b.clicked.connect(self.open_notes)
        self.marks_b.clicked.connect(self.open_marks)
        self.record_b.clicked.connect(self.open_recordings)
        self.rec_banner.clicked.connect(self.open_recordings)
        self.rec_start_b.clicked.connect(self.start_recording)
        self.rec_pause_b.clicked.connect(self.recorder.toggle_pause)
        self.rec_stop_b.clicked.connect(self.recorder.stop)
        self.recorder.changed.connect(self._update_recording_ui)
        self.recorder.failed.connect(self._recording_failed)
        self.recorder.finished.connect(self._recording_finished)
        self.rec_list.anchorClicked.connect(self._recordings_link)
        self.play_b.clicked.connect(self._toggle_play)
        self.back15_b.clicked.connect(lambda: self._skip(-15000))
        self.fwd30_b.clicked.connect(lambda: self._skip(30000))
        self.play_slider.sliderMoved.connect(lambda v: self.player and self.player.setPosition(v))
        self.play_title.editingFinished.connect(self._rename_recording)
        self.play_open_b.clicked.connect(self._open_recording_passage)
        self.play_save_b.clicked.connect(self._save_recording_copy)
        self.play_delete_b.clicked.connect(self._delete_recording)
        self.play_info.linkActivated.connect(lambda _: self._open_recording_passage())
        self.note_editor.time_b.clicked.connect(self._insert_recording_time)
        self.reader.anchorClicked.connect(self._link)
        self.sheet.chosen.connect(self._verse_action)

        self.picker.itemClicked.connect(self._picker_clicked)

        self.search.returnPressed.connect(self.search_text)
        self.search_go.clicked.connect(self.search_text)
        self.search_results.anchorClicked.connect(self._search_link)

        self.notes_filter.textChanged.connect(self._render_notes)
        self.notes_list.anchorClicked.connect(self._notes_link)
        self.notes_export_b.clicked.connect(self.export_markdown)
        self.marks_list.anchorClicked.connect(self._goto_link)

        ne = self.note_editor
        ne.editor.textChanged.connect(self._note_edited)
        ne.done.connect(self.close_note)
        ne.delete.connect(self._delete_note)
        ne.pick_start.connect(lambda: self._pick_note_range("start"))
        ne.pick_end.connect(lambda: self._pick_note_range("end"))

        self.export_md_b.clicked.connect(self.export_markdown)
        self.copy_notes_b.clicked.connect(self.copy_all_notes)
        self.backup_b.clicked.connect(self.backup)
        self.restore_b.clicked.connect(self.restore)
        self.kjv_info_b.clicked.connect(self.translation_info)
        self.about_b.clicked.connect(self.show_about)
        self.a_minus.clicked.connect(lambda: self._font(-1))
        self.a_plus.clicked.connect(lambda: self._font(1))
        self.dark_box.toggled.connect(self._toggle_theme)
        self.red_box.toggled.connect(self._toggle_red_letter)

    # ----- page navigation -----

    def show_page(self, index, reset=False):
        if reset:
            self.history.clear()
        elif self.stack.currentIndex() != index:
            self.history.append(self.stack.currentIndex())
        self.stack.setCurrentIndex(index)

    def go_back(self):
        current = self.stack.currentIndex()
        if self.sheet.isVisible():
            self.sheet.hide()
        elif current == self.NOTE:
            self.close_note()
        elif self.history:
            self.stack.setCurrentIndex(self.history.pop())
        elif current != self.READER:
            self.stack.setCurrentIndex(self.READER)
        elif self.note_docked and self.note:
            self.close_note()
        elif self.recorder.active:
            # Closing would end the recording; Home leaves it running in the background.
            self.toast.show_message("Recording — stop it before closing VerseLens", 2500)
        else:
            self.close()

    def showEvent(self, e):
        super().showEvent(e)
        win = self.windowHandle()
        if win and not getattr(self, "_safe_area_hooked", False):
            # Android 15+ draws apps edge-to-edge; keep content clear of the system bars.
            win.safeAreaMarginsChanged.connect(self._apply_safe_area)
            self._safe_area_hooked = True
        self._apply_safe_area()
        self.reader.setFocus()

    def _apply_safe_area(self, *_):
        win = self.windowHandle()
        if win:
            m = win.safeAreaMargins()
            self.centralWidget().setContentsMargins(m.left(), m.top(), m.right(), m.bottom())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.sheet.isVisible():
            self.sheet.setGeometry(self.rect())
        self._apply_layout_mode()

    def _apply_layout_mode(self):
        # Landscape: hide the title row and quick search so the text gets the height.
        compact = self.width() > self.height()
        self.header.setVisible(not compact)
        self.quick_search.setVisible(not compact)
        self.compact_menu_b.setVisible(compact)
        if self.note:
            self._place_note_editor()
        current = self.stack.currentIndex()
        if current == self.BOOKS:
            self._render_books()
        elif current == self.GRID and self.grid_args:
            self._render_grid()
        elif current == self.RECORD:
            QTimer.singleShot(0, self._render_recordings)

    def _app_state_changed(self, state):
        if state != Qt.ApplicationActive and self.note:
            self._save_note()

    # ----- list and grid pickers -----

    def open_list(self, title, items, current, on_pick):
        """Full-screen single-choice list; items are (label, data) pairs."""
        self.picker_page.title.setText(title)
        self.list_pick = on_pick
        self.picker.clear()
        for label, data in items:
            it = QListWidgetItem(label)
            it.setData(Qt.UserRole, data)
            self.picker.addItem(it)
            if data == current:
                self.picker.setCurrentItem(it)
        self.show_page(self.PICKER)
        if self.picker.currentItem():
            self.picker.scrollToItem(self.picker.currentItem())

    def _picker_clicked(self, item):
        pick, self.list_pick = self.list_pick, None
        self.go_back()
        if pick:
            pick(item.data(Qt.UserRole))

    def _columns(self, cell_width, minimum, maximum):
        width = self.stack.width() or self.width()
        return max(minimum, min(maximum, width // cell_width))

    def open_grid(self, title, numbers, current, on_pick):
        """Full-screen grid of number buttons (chapters or verses)."""
        self.grid_page.title.setText(title)
        self.grid_pick = on_pick
        self.grid_args = (numbers, current, None)
        self._render_grid()
        self.show_page(self.GRID)

    def _render_grid(self):
        numbers, current, built_columns = self.grid_args
        columns = self._columns(GRID_CELL_WIDTH, GRID_MIN_COLUMNS, 15)
        if columns == built_columns:
            return
        self.grid_args = (numbers, current, columns)
        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 4, 0, 4)
        grid.setSpacing(6)
        for i, n in enumerate(numbers):
            b = QPushButton(str(n))
            b.setObjectName("gridcell")
            b.setProperty("current", n == current)
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            b.setMinimumHeight(48)
            b.clicked.connect(lambda _=False, v=n: self.grid_pick and self.grid_pick(v))
            grid.addWidget(b, i // columns, i % columns)
        grid.setRowStretch(grid.rowCount(), 1)
        self.grid_scroll.setWidget(host)

    def open_books(self):
        self.book_columns = None
        self._render_books()
        self.show_page(self.BOOKS)

    def _render_books(self):
        width = self.stack.width() or self.width()
        side_by_side = width >= 900
        pane_width = width // 2 if side_by_side else width
        columns = max(2, min(6, pane_width // BOOK_CELL_WIDTH))
        key = (columns, side_by_side, self.book_number)
        if key == self.book_columns:
            return
        self.book_columns = key

        host = QWidget()
        outer = (QHBoxLayout if side_by_side else QVBoxLayout)(host)
        outer.setContentsMargins(12, 6, 12, 12)
        outer.setSpacing(18)
        for heading in ("Old Testament", "New Testament"):
            pane = QVBoxLayout()
            pane.setSpacing(6)
            label = QLabel(heading)
            label.setObjectName("section")
            pane.addWidget(label)
            grid = QGridLayout()
            grid.setSpacing(6)
            books = [(n, name) for n, name, t in self.book_rows if t == heading]
            for i, (n, name) in enumerate(books):
                b = QPushButton(name)
                b.setObjectName("bookcell")
                b.setProperty("current", n == self.book_number)
                b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                b.clicked.connect(lambda _=False, num=n: self.open_chapter_grid(num))
                grid.addWidget(b, i // columns, i % columns)
            pane.addLayout(grid)
            pane.addStretch(1)
            outer.addLayout(pane, 1)
        self.books_scroll.setWidget(host)

    def open_chapter_grid(self, book):
        chapters = db.get_chapters(book)
        current = self.chapter if book == self.book_number else None

        def pick(ch):
            self._go(book, ch)
            self.show_page(self.READER, reset=True)

        self.open_grid(f"{self.books_by_number[book]} · Chapter", chapters, current, pick)

    def open_view_picker(self):
        self.open_list("View", [(label, mode) for mode, label in VIEW_MODES], self.view_mode, self._set_view_mode)

    def open_verse_grid(self):
        ref = f"{self._book_name()} {self.chapter}"
        if self.view_mode == "range":
            def pick_start(v):
                self.verse_start = v
                later = [n for n in self.verse_numbers if n >= v]
                self.open_grid(f"{ref}:{v} · End verse", later, self.verse_end, pick_end)

            def pick_end(v):
                self.verse_end = v
                self.show_chapter()
                self.show_page(self.READER, reset=True)

            self.open_grid(f"{ref} · Start verse", self.verse_numbers, self.verse_start, pick_start)
        else:
            def pick(v):
                self.verse_start = self.verse_end = v
                self.show_chapter()
                self.show_page(self.READER, reset=True)

            self.open_grid(f"{ref} · Verse", self.verse_numbers, self.verse_start, pick)

    # ----- books / chapters / verses -----

    def _init_nav(self):
        self._reload_chapters(self.chapter)
        self._sync_controls()
        self.show_chapter()

    def _reload_chapters(self, want=1):
        self.chapter_numbers = db.get_chapters(self.book_number)
        if want in self.chapter_numbers:
            self.chapter = want
        elif self.chapter_numbers:
            self.chapter = self.chapter_numbers[0]
        self._reload_verses()

    def _reload_verses(self):
        self.verse_numbers = [int(r["verse"]) for r in db.get_chapter(self.book_number, self.chapter)]
        if not self.verse_numbers:
            self.verse_start = self.verse_end = None
            return
        if self.verse_start not in self.verse_numbers:
            self.verse_start = self.verse_numbers[0]
        if self.verse_end not in self.verse_numbers:
            self.verse_end = self.verse_numbers[-1]
        if self.verse_end < self.verse_start:
            self.verse_end = self.verse_start

    def _book_name(self, number=None):
        return self.books_by_number.get(self.book_number if number is None else number, "")

    def _go(self, book, chapter):
        self.book_number = book
        self._reload_chapters(chapter)
        self.show_chapter()

    def _set_view_mode(self, mode):
        if mode == self.view_mode:
            return
        self.view_mode = mode
        db.set_setting("view_mode", self.view_mode)
        if mode == "verse":
            self.verse_end = self.verse_start
        elif mode == "range" and self.verse_end == self.verse_start and self.verse_numbers:
            self.verse_end = self.verse_numbers[-1]
        self.show_chapter()

    def _selected_verse_bounds(self):
        if self.view_mode == "chapter" or self.verse_start is None:
            return None, None
        start = int(self.verse_start)
        if self.view_mode == "verse":
            return start, start
        end = int(self.verse_end) if self.verse_end is not None else start
        return start, max(start, end)

    def _filter_rows_for_view(self, rows):
        start, end = self._selected_verse_bounds()
        if start is None:
            return rows
        return [r for r in rows if start <= int(r["verse"]) <= end]

    def _reference_heading(self, book_name):
        start, end = self._selected_verse_bounds()
        if start is None:
            return f"{book_name} {self.chapter}"
        return verse_label(book_name, self.chapter, start, end)

    def _update_fields(self):
        self.book_field.set_value(self._book_name())
        self.chapter_field.set_value(str(self.chapter))
        self.view_field.set_value(dict(VIEW_MODES)[self.view_mode])
        self.verse_field.setVisible(self.view_mode != "chapter")
        start, end = self._selected_verse_bounds()
        if start is None:
            self.verse_field.set_value("")
        else:
            self.verse_field.set_value(str(start) if start == end else f"{start}–{end}")

    def previous(self):
        i = self.chapter_numbers.index(self.chapter) if self.chapter in self.chapter_numbers else 0
        if i > 0:
            self._go(self.book_number, self.chapter_numbers[i - 1])
            return
        numbers = [n for n, _, _ in self.book_rows]
        bi = numbers.index(self.book_number) if self.book_number in numbers else 0
        if bi <= 0:
            return
        ch = db.get_chapters(numbers[bi - 1])
        if ch:
            self._go(numbers[bi - 1], ch[-1])

    def next_chapter(self):
        i = self.chapter_numbers.index(self.chapter) if self.chapter in self.chapter_numbers else 0
        if i < len(self.chapter_numbers) - 1:
            self._go(self.book_number, self.chapter_numbers[i + 1])
            return
        numbers = [n for n, _, _ in self.book_rows]
        bi = numbers.index(self.book_number) if self.book_number in numbers else 0
        if bi >= len(numbers) - 1:
            return
        self._go(numbers[bi + 1], 1)

    def _jump(self, b, c, v=None):
        """Open a chapter (from search, notes or bookmarks) and scroll to the verse."""
        self.book_number = b
        self._reload_chapters(c)
        if self.view_mode != "chapter" and v:
            self.verse_start = self.verse_end = v
        self.show_chapter(verse=v)
        self.show_page(self.READER, reset=True)

    def _goto_link(self, url):
        value = url.toString()
        if value.startswith("goto:"):
            _, b, c, v = value.split(":")
            self._jump(int(b), int(c), int(v) or None)

    # ----- rendering -----

    def _scripture(self, text, on_light=False):
        """scripture_html with this window's red-letter setting and theme."""
        if not self.red_letter:
            return scripture_html(text)
        return scripture_html(text, THEMES["light"]["red"] if on_light else self.theme["red"])

    def _heading_html(self, heading, chapter_notes):
        t = self.theme
        icon = f"icon:{self.theme_name}/note{'_on' if chapter_notes else ''}"
        label = "Chapter note" if not chapter_notes else (
            "Chapter note" if len(chapter_notes) == 1 else f"Chapter notes ({len(chapter_notes)})")
        preview = ""
        if chapter_notes:
            first = chapter_notes[0]["note_text"].strip().splitlines()[0]
            preview = (f"<p style='color:{t['sub']};margin-top:2px;margin-bottom:6px;'>"
                       f"{html.escape(first[:160])}</p>")
        return (
            "<table width='100%' cellspacing='0' cellpadding='0'><tr>"
            f"<td><p style='font-size:xx-large;font-weight:700;margin:0;'>{html.escape(heading)}</p></td>"
            f"<td align='right' valign='middle' style='white-space:nowrap;'>"
            f"<a href='chapternote:0' style='color:{t['accent']};text-decoration:none;'>"
            f"<img src='{icon}' width='20' height='20'>&nbsp;{label}</a></td></tr></table>"
            f"<p style='font-style:italic;color:{t['sub']};margin-top:4px;margin-bottom:10px;'>"
            f"{html.escape(self.translation['name'])}</p>{preview}"
        )

    def _verse_row(self, v, body, note_count=0, bookmarked=False, bg=None):
        """One verse as table rows: number | text | note, bookmark and more icons."""
        t = self.theme
        theme = self.theme_name

        def icon(action, name, on):
            src = f"icon:{theme}/{name}{'_on' if on else ''}"
            return f"<a href='{action}:{v}'><img src='{src}' width='22' height='22'></a>"

        icons = "&nbsp;&nbsp;&nbsp;".join((
            icon("note", "note", note_count),
            icon("bookmark", "star", bookmarked),
            icon("more", "more", False),
        ))
        row_bg = f" bgcolor='{bg}'" if bg else ""
        # Highlight colours are light, so force dark text for the dark theme.
        text_color = "color:#111;" if bg else ""
        return (
            f"<tr{row_bg}>"
            f"<td width='34' nowrap valign='top' style='padding:10px 2px 10px 0;white-space:nowrap;'>"
            f"<a name='v{v}'></a><a href='verse:{v}' style='color:{t['accent']};"
            f"text-decoration:none;font-size:x-large;font-weight:700;'>{v}</a></td>"
            f"<td valign='top' style='padding:12px 6px 12px 4px;{text_color}'>{body}</td>"
            f"<td width='92' valign='top' align='right' style='padding:12px 0 12px 4px;white-space:nowrap;'>{icons}</td>"
            "</tr>"
            f"<tr><td colspan='3' bgcolor='{t['sep']}' style='font-size:1px;'></td></tr>"
        )

    def show_chapter(self, keep_scroll=False, verse=None):
        bar = self.reader.verticalScrollBar()
        pos = bar.value()
        db.set_setting("position", f"{self.book_number}:{self.chapter}")
        chapter_rows = db.get_chapter(self.book_number, self.chapter)
        self.rows = self._filter_rows_for_view(chapter_rows)
        if not self.rows:
            self.reader.setHtml("<p>No verses found for the selected reference.</p>")
        else:
            self.verse_notes, chapter_notes, hi, bm = db.chapter_annotations(self.book_number, self.chapter)
            parts = [
                self._heading_html(self._reference_heading(self._book_name()), chapter_notes),
                "<table width='100%' cellspacing='0' cellpadding='0'>",
            ]
            for r in self.rows:
                v = int(r["verse"])
                parts.append(self._verse_row(v, self._scripture(r["text"], on_light=v in hi), len(self.verse_notes.get(v, ())),
                                             v in bm, hi.get(v)))
            parts.append("</table>")
            self.reader.setHtml("".join(parts))
        self._apply_font()
        self._update_fields()
        if keep_scroll:
            QTimer.singleShot(0, lambda: bar.setValue(pos))
        elif verse is not None:
            QTimer.singleShot(0, lambda: self.reader.scrollToAnchor(f"v{verse}"))

    # ----- verse actions -----

    def _row(self, v):
        return next((r for r in self.rows if int(r["verse"]) == v), None)

    def _link(self, url):
        value = url.toString()
        if ":" not in value:
            return
        action, arg = value.split(":", 1)
        if action == "chapternote":
            self._open_chapter_note()
            return
        try:
            v = int(arg)
        except ValueError:
            return
        r = self._row(v)
        if not r:
            return

        if action == "note":
            self._open_verse_notes(v)
        elif action == "bookmark":
            self._verse_action("bookmark", v, "")
        elif action in ("verse", "more"):
            bookmarked = v in db.chapter_annotations(self.book_number, self.chapter)[3]
            self.sheet.open(v, f"{self._book_name()} {self.chapter}:{v}",
                            len(self.verse_notes.get(v, ())), bookmarked)

    def _verse_action(self, action, v, arg):
        r = self._row(v)
        if not r:
            return
        b, c = self.book_number, self.chapter

        if action == "note":
            self._open_verse_notes(v)
            return
        if action == "newnote":
            self._new_note(v)
            return
        if action == "bookmark":
            on = db.toggle_bookmark(b, c, v)
            self.toast.show_message("Bookmarked" if on else "Bookmark removed")
        elif action == "highlight":
            db.set_highlight(b, c, v, arg)
        elif action == "clear":
            db.set_highlight(b, c, v, None)
        elif action == "copy":
            QGuiApplication.clipboard().setText(
                f"{self._book_name()} {c}:{v} (KJV) {scripture_plain(r['text'])}")
            self.toast.show_message("Verse copied")
            return
        self.show_chapter(keep_scroll=True)

    # ----- notes -----

    def _note_choice_label(self, n):
        first = n["note_text"].strip().splitlines()[0]
        ref = verse_label(self._book_name(n["book_number"]), n["chapter"], n["verse_start"], n["verse_end"])
        return f"{ref} — {first[:80]}"

    def _open_verse_notes(self, v):
        notes = self.verse_notes.get(v, [])
        if not notes:
            self._new_note(v)
        elif len(notes) == 1:
            self.open_note(notes[0]["id"])
        else:
            items = [(self._note_choice_label(n), n["id"]) for n in notes]
            items.append((f"+ New note on verse {v}", -v))
            self.open_list(f"Notes on {self._book_name()} {self.chapter}:{v}", items, None,
                           lambda d: self.open_note(d) if d > 0 else self._new_note(-d))

    def _open_chapter_note(self):
        chapter_notes = db.chapter_annotations(self.book_number, self.chapter)[1]
        if not chapter_notes:
            self._edit_note(None, self.book_number, self.chapter, db.CHAPTER_NOTE, db.CHAPTER_NOTE, "")
        elif len(chapter_notes) == 1:
            self.open_note(chapter_notes[0]["id"])
        else:
            items = [(self._note_choice_label(n), n["id"]) for n in chapter_notes]
            self.open_list(f"Notes on {self._book_name()} {self.chapter}", items, None, self.open_note)

    def _new_note(self, v):
        start = end = v
        sel_start, sel_end = self._selected_verse_bounds()
        if self.view_mode == "range" and sel_start is not None and sel_start <= v <= sel_end:
            start, end = sel_start, sel_end  # reading a range: note the whole passage
        self._edit_note(None, self.book_number, self.chapter, start, end, "")

    def open_note(self, note_id):
        n = db.get_note(note_id)
        if n:
            if (n["book_number"], n["chapter"]) != (self.book_number, self.chapter):
                self._jump(n["book_number"], n["chapter"], n["verse_start"] or None)
            self._edit_note(n["id"], n["book_number"], n["chapter"], n["verse_start"], n["verse_end"],
                            n["note_text"], n["updated_at"])

    def _edit_note(self, note_id, b, c, start, end, text, updated=None):
        if self.note:
            self._save_note()
        self.note = dict(id=note_id, b=b, c=c, start=start, end=end)
        ne = self.note_editor
        ne.editor.blockSignals(True)
        ne.editor.setPlainText(text)
        ne.editor.blockSignals(False)
        ne.status.setText(f"Last edited {local_time(updated, True)}" if updated else "Saved automatically as you type.")
        self._refresh_note_header()
        self._place_note_editor()
        ne.editor.setFocus()
        cursor = ne.editor.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        ne.editor.setTextCursor(cursor)

    def _refresh_note_header(self):
        n, ne = self.note, self.note_editor
        book = self._book_name(n["b"])
        chapter_note = n["start"] == db.CHAPTER_NOTE
        ne.ref.setText(verse_label(book, n["c"], n["start"], n["end"]) + (" · chapter note" if chapter_note else ""))
        ne.range_row.setVisible(not chapter_note)
        ne.start_field.set_value(str(n["start"]))
        ne.end_field.set_value(str(n["end"]))
        ne.delete_b.setEnabled(bool(n["id"]))
        if chapter_note:
            ne.quote.setHtml(f"<p style='color:{self.theme['sub']};'>A note on the whole of "
                             f"{html.escape(book)} {n['c']}.</p>")
        else:
            verses = db.get_verses(n["b"], n["c"], n["start"], n["end"])
            ne.quote.setHtml("".join(
                f"<p style='margin:0 0 6px 0;'><b style='color:{self.theme['accent']};'>{r['verse']}</b>&nbsp; "
                f"{self._scripture(r['text'])}</p>" for r in verses))
        self.note_page.title.setText("Note")
        QTimer.singleShot(0, ne.fit_quote)

    def _place_note_editor(self):
        """Beside the text on wide windows, on its own page otherwise."""
        want_docked = self.width() >= SIDE_NOTE_MIN_WIDTH
        ne = self.note_editor
        if want_docked:
            if ne.parentWidget() is not self.note_dock:
                self.note_dock_layout.addWidget(ne)
            self.note_dock.setFixedWidth(max(420, int(self.width() * 0.38)))
            self.note_dock.show()
            ne.show()
            if self.stack.currentIndex() == self.NOTE:
                self.stack.setCurrentIndex(self.READER)
                if self.history and self.history[-1] == self.READER:
                    self.history.pop()
            elif self.stack.currentIndex() != self.GRID:
                self.show_page(self.READER)
        else:
            self.note_dock.hide()
            if ne.parentWidget() is not self.note_page.body.parentWidget():
                self.note_page.body.addWidget(ne, 1)
            ne.show()
            if self.stack.currentIndex() not in (self.NOTE, self.GRID):
                self.show_page(self.NOTE)
        self.note_docked = want_docked

    def _note_edited(self):
        if self.note:
            self.note_editor.status.setText("Editing…")
            self.note_timer.start()

    def _autosave_note(self):
        if self.note:
            self._save_note()
            self.note_editor.status.setText("Saved")

    def _save_note(self):
        n = self.note
        if not n:
            return
        self.note_timer.stop()
        text = self.note_editor.editor.toPlainText()
        n["id"] = db.save_note(n["id"], n["b"], n["c"], n["start"], n["end"], text)
        self.note_editor.delete_b.setEnabled(bool(n["id"]))
        if (n["b"], n["c"]) == (self.book_number, self.chapter):
            self.show_chapter(keep_scroll=True)

    def close_note(self):
        if not self.note:
            if self.stack.currentIndex() == self.NOTE:
                self.stack.setCurrentIndex(self.READER)
            return
        had_text = bool(self.note_editor.editor.toPlainText().strip())
        self._save_note()
        self.note = None
        self.note_dock.hide()
        if self.stack.currentIndex() == self.NOTE:
            self.stack.setCurrentIndex(self.history.pop() if self.history else self.READER)
        if had_text:
            self.toast.show_message("Note saved")
        if self.stack.currentIndex() == self.NOTES:
            self._render_notes()

    def _delete_note(self):
        if self.note and self.note["id"]:
            db.delete_note(self.note["id"])
        self.note_editor.editor.blockSignals(True)
        self.note_editor.editor.clear()
        self.note_editor.editor.blockSignals(False)
        self.note["id"] = None
        self.close_note()
        self.toast.show_message("Note deleted")
        self.show_chapter(keep_scroll=True)

    def _pick_note_range(self, which):
        n = self.note
        verses = [int(r["verse"]) for r in db.get_chapter(n["b"], n["c"])]
        ref = f"{self._book_name(n['b'])} {n['c']}"

        def pick(v):
            if which == "start":
                n["start"] = v
                n["end"] = max(v, n["end"])
            else:
                n["end"] = v
            self.go_back()  # leave the grid
            self._refresh_note_header()
            self._save_note()

        if which == "start":
            self.open_grid(f"{ref} · Note starts at verse", verses, n["start"], pick)
        else:
            self.open_grid(f"{ref} · Note ends at verse", [v for v in verses if v >= n["start"]], n["end"], pick)

    def open_notes(self):
        self.notes_tag = None
        self.notes_filter.clear()
        self._render_notes()
        self.show_page(self.NOTES)

    def _render_tags(self, notes):
        tags = sorted({t for n in notes for t in note_tags(n["note_text"])})
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        for tag in ([None] + tags) if tags else []:
            b = QPushButton("All" if tag is None else f"#{tag}")
            b.setObjectName("tag")
            b.setCheckable(True)
            b.setChecked(tag == self.notes_tag)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, t=tag: self._set_notes_tag(t))
            row.addWidget(b)
        row.addStretch(1)
        self.tags_scroll.setWidget(host)
        self.tags_scroll.setVisible(bool(tags))

    def _set_notes_tag(self, tag):
        self.notes_tag = tag
        self._render_notes()

    def _render_notes(self):
        t = self.theme
        notes = db.all_notes()
        self._render_tags(notes)
        query = self.notes_filter.text().strip().lower()
        shown = []
        for n in notes:
            book = self._book_name(n["book_number"])
            ref = verse_label(book, n["chapter"], n["verse_start"], n["verse_end"])
            if self.notes_tag and self.notes_tag not in note_tags(n["note_text"]):
                continue
            if query and query not in n["note_text"].lower() and query not in ref.lower():
                continue
            shown.append((ref, n))
        if not notes:
            self.notes_list.setHtml(
                f"<p style='color:{t['sub']};'>No notes yet.</p>"
                f"<p style='color:{t['sub']};'>Tap the note icon beside a verse, or <b>Chapter note</b> at the "
                "top of a chapter, to write one. Add <b>#tags</b> to group notes together.</p>")
            return
        parts = [f"<p style='color:{t['sub']};'>{len(shown)} of {plural(len(notes), 'note')}</p>"]
        for ref, n in shown:
            body = html.escape(n["note_text"].strip())
            if len(body) > 400:
                body = body[:400].rsplit(" ", 1)[0] + "…"
            body = TAG_RE.sub(lambda m: f"<span style='color:{t['accent']};'>#{m.group(1)}</span>", body)
            body = body.replace("\n", "<br>")
            parts.append(
                f"<p style='margin-bottom:2px;'><a href='note:{n['id']}' style='text-decoration:none;'>"
                f"<b style='font-size:large;'>{html.escape(ref)}</b></a>"
                f"&nbsp;&nbsp;<span style='color:{t['sub']};font-size:small;'>{local_time(n['updated_at'])}</span></p>"
                f"<p style='margin-top:0;margin-bottom:16px;'><a href='note:{n['id']}' "
                f"style='color:{t['text']};text-decoration:none;'>{body}</a></p>")
        self.notes_list.setHtml("".join(parts))

    def _notes_link(self, url):
        value = url.toString()
        if value.startswith("note:"):
            self.open_note(int(value.split(":")[1]))

    # ----- sermon recordings -----

    def open_recordings(self):
        if not self.recorder.active:
            self.rec_link = (self.book_number, self.chapter)
        self.rec_delete_pending = None
        self._update_recording_ui()
        self._render_recordings()
        self.show_page(self.RECORD)
        QTimer.singleShot(0, self._render_recordings)  # again, at the page's real width

    def start_recording(self):
        b, c = self.rec_link or (self.book_number, self.chapter)
        now = datetime.now()
        title = self.rec_title.text().strip() or f"Sermon, {now:%b} {now.day}, {now.year}"
        if self.player:
            self.player.pause()
        self.recorder.start(title, b, c)

    def _recording_failed(self, message):
        self.show_text("Recording", f"<p>{html.escape(message)}</p>")
        self._update_recording_ui()
        self._render_recordings()

    def _recording_finished(self, rec_id):
        self.rec_title.clear()
        self.rec_link = (self.book_number, self.chapter)
        r = db.get_recording(rec_id)
        self.toast.show_message(f"Saved “{r['title']}” ({clock(r['duration_ms'])})" if r else "Recording saved")
        self._render_recordings()
        if r:
            self._load_recording(r)

    def _update_recording_ui(self):
        if not hasattr(self, "rec_clock"):
            return
        rec, t = self.recorder, self.theme
        active, paused = rec.active, rec.paused
        self.rec_clock.setText(clock(rec.elapsed_ms if active else 0, hours=True))
        self.rec_clock.setStyleSheet(f"color:{t['rec']};" if active and not paused else "")
        self.rec_state.setText("Paused" if paused else "Recording…" if active else "Ready")
        self.rec_start_b.setVisible(not active)
        self.rec_pause_b.setVisible(active)
        self.rec_stop_b.setVisible(active)
        self.rec_pause_b.setText("Resume" if paused else "Pause")
        self.rec_title.setEnabled(not active)
        b, c = (self.rec_link or (self.book_number, self.chapter))
        self.rec_passage.setText(
            f"{'Linked' if active else 'Will be linked'} to {self._book_name(b)} {c}"
            + ("" if active else " — the chapter you are reading."))
        dot = "Paused" if paused else "● Recording"
        self.rec_banner.setText(f"{dot}  {clock(rec.elapsed_ms, hours=True)}   ·   Tap for the recorder")
        self.rec_banner.setVisible(active)
        self.record_b.setIcon(self._icon("dot", t["rec"]) if active else self._icon("mic"))
        self.record_b.setText(clock(rec.elapsed_ms) if active else "Record")
        self.note_editor.time_b.setVisible(active)

    def _insert_recording_time(self):
        if self.recorder.active:
            cursor = self.note_editor.editor.textCursor()
            prefix = "" if cursor.atBlockStart() else "\n"
            cursor.insertText(f"{prefix}[{clock(self.recorder.elapsed_ms)}] ")
            self.note_editor.editor.setFocus()

    def _render_recordings(self):
        t = self.theme
        rows = [r for r in db.all_recordings() if r["id"] != self.recorder.rec_id]
        if not rows:
            self.rec_list.setHtml(f"<p style='color:{t['sub']};'>No recordings yet.</p>")
        else:
            folder = db.recordings_dir()
            size = sum((folder / r["file_name"]).stat().st_size for r in rows)
            parts = [f"<p style='color:{t['sub']};'>{plural(len(rows), 'recording')} · "
                     f"{size / 1e6:.0f} MB on this device</p>"]
            for r in rows:
                where = (f"{self._book_name(r['book_number'])} {r['chapter']}"
                         if r["book_number"] in self.books_by_number else "")
                meta = " · ".join(x for x in (local_time(r["created_at"], True), clock(r["duration_ms"]), where) if x)
                selected = self.player_rec is not None and self.player_rec["id"] == r["id"]
                mark = f"<span style='color:{t['accent']};'>● </span>" if selected else ""
                parts.append(
                    f"<p style='margin-bottom:2px;'>{mark}<a href='rec:{r['id']}' style='text-decoration:none;'>"
                    f"<b style='font-size:large;'>{html.escape(r['title'])}</b></a></p>"
                    f"<p style='margin-top:0;margin-bottom:14px;color:{t['sub']};'>{html.escape(meta)}</p>")
            self.rec_list.setHtml("".join(parts))
        doc = self.rec_list.document()
        doc.setTextWidth(max(200, self.rec_list.viewport().width()))
        self.rec_list.setFixedHeight(int(doc.size().height()) + 8)

    def _recordings_link(self, url):
        value = url.toString()
        if value.startswith("rec:"):
            r = db.get_recording(int(value[4:]))
            if r:
                self._load_recording(r, play=True)

    def _ensure_player(self):
        if self.player:
            return True
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        except ImportError as e:
            self.show_text("Playback", f"<p>Playback isn't available: {html.escape(str(e))}</p>")
            return False
        self.player = QMediaPlayer(self)
        self.audio_out = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_out)
        self.player.durationChanged.connect(self._player_progress)
        self.player.positionChanged.connect(self._player_progress)
        self.player.playbackStateChanged.connect(self._player_progress)
        self.player.errorOccurred.connect(
            lambda _e, text: self.toast.show_message(f"Can't play this recording: {text}", 3500))
        return True

    def _load_recording(self, r, play=False):
        if not self._ensure_player():
            return
        self.rec_delete_pending = None
        self.player_rec = r
        self.player.setSource(QUrl.fromLocalFile(str(db.recordings_dir() / r["file_name"])))
        self.play_title.setText(r["title"])
        where = ""
        if r["book_number"] in self.books_by_number:
            ref = f"{self._book_name(r['book_number'])} {r['chapter']}"
            where = f" · <a href='open' style='color:{self.theme['accent']};'>{html.escape(ref)}</a>"
        self.play_info.setText(html.escape(local_time(r["created_at"], True)) + where)
        self.play_open_b.setVisible(bool(where))
        self.play_delete_b.setText("Delete")
        self.player_panel.show()
        self._player_progress()
        self._render_recordings()
        if play and not self.recorder.active:
            self.player.play()

    def _player_progress(self, *_):
        if not self.player:
            return
        from PySide6.QtMultimedia import QMediaPlayer
        playing = self.player.playbackState() == QMediaPlayer.PlayingState
        self.play_b.setIcon(self._icon("pause" if playing else "play"))
        self.play_b.setToolTip("Pause" if playing else "Play")
        total = self.player.duration() or (self.player_rec["duration_ms"] if self.player_rec else 0)
        pos = self.player.position()
        self.play_slider.setRange(0, max(0, total))
        if not self.play_slider.isSliderDown():
            self.play_slider.setValue(pos)
        self.play_time.setText(f"{clock(pos)} / {clock(total)}")

    def _toggle_play(self):
        if not self.player:
            return
        from PySide6.QtMultimedia import QMediaPlayer
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _skip(self, ms):
        if self.player:
            self.player.setPosition(max(0, min(self.player.duration(), self.player.position() + ms)))

    def _rename_recording(self):
        r = self.player_rec
        title = self.play_title.text().strip()
        if r and title and title != r["title"]:
            db.update_recording(r["id"], title=title)
            self.player_rec = db.get_recording(r["id"])
            self._render_recordings()

    def _open_recording_passage(self):
        r = self.player_rec
        if r and r["book_number"] in self.books_by_number:
            self._jump(r["book_number"], r["chapter"])

    def _save_recording_copy(self):
        r = self.player_rec
        if not r:
            return
        src = db.recordings_dir() / r["file_name"]
        name = re.sub(r'[\\/:*?"<>|]+', " ", r["title"]).strip() or "Sermon"

        def save(path):
            try:
                copy_file_to(src, path)
                self.toast.show_message("Recording saved")
            except OSError as e:
                self.show_text("Couldn't save the recording", f"<p>{html.escape(str(e))}</p>")

        self._file_dialog("Save recording", f"{name}.m4a", "Audio (*.m4a)", True, save)

    def _delete_recording(self):
        r = self.player_rec
        if not r:
            return
        if self.rec_delete_pending != r["id"]:
            # Recordings can't be recreated, so deleting takes a second tap.
            self.rec_delete_pending = r["id"]
            self.play_delete_b.setText("Tap to confirm")
            return
        self.player.stop()
        self.player.setSource(QUrl())
        db.delete_recording(r["id"])
        self.player_rec = None
        self.rec_delete_pending = None
        self.player_panel.hide()
        self._render_recordings()
        self.toast.show_message("Recording deleted")

    # ----- bookmarks and highlights -----

    def open_marks(self):
        t = self.theme
        bookmarks = db.all_bookmarks()
        highlights = db.all_highlights()
        parts = []

        def entry(r, swatch=""):
            book = self._book_name(r["book_number"])
            ref = f"{book} {r['chapter']}:{r['verse']}"
            rows = db.get_verses(r["book_number"], r["chapter"], r["verse"], r["verse"])
            text = self._scripture(rows[0]["text"]) if rows else ""
            return (f"<p style='margin-bottom:2px;'>{swatch}<a href='goto:{r['book_number']}:{r['chapter']}:{r['verse']}' "
                    f"style='text-decoration:none;'><b>{html.escape(ref)}</b></a></p>"
                    f"<p style='margin-top:0;margin-bottom:14px;'>{text}</p>")

        parts.append(f"<h3 style='color:{t['accent']};'>Bookmarks</h3>")
        if bookmarks:
            parts.extend(entry(r) for r in bookmarks)
        else:
            parts.append(f"<p style='color:{t['sub']};'>Tap the star beside a verse to bookmark it.</p>")
        parts.append(f"<h3 style='color:{t['accent']};'>Highlights</h3>")
        if highlights:
            for r in highlights:
                swatch = (f"<span style='background-color:{r['color']};'>&nbsp;&nbsp;&nbsp;&nbsp;</span>&nbsp; ")
                parts.append(entry(r, swatch))
        else:
            parts.append(f"<p style='color:{t['sub']};'>Tap a verse number, then a colour, to highlight it.</p>")
        self.marks_list.setHtml("".join(parts))
        self.show_page(self.MARKS)

    # ----- export, backup, restore -----

    def _notes_markdown(self):
        notes = sorted(db.all_notes(), key=lambda n: (n["book_number"], n["chapter"], n["verse_start"], n["verse_end"]))
        out = [f"# {APP_NAME} notes", "", f"{plural(len(notes), 'note')} · King James Version", ""]
        for n in notes:
            book = self._book_name(n["book_number"])
            out.append(f"## {verse_label(book, n['chapter'], n['verse_start'], n['verse_end'])}")
            out.append("")
            if n["verse_start"] != db.CHAPTER_NOTE:
                for r in db.get_verses(n["book_number"], n["chapter"], n["verse_start"], n["verse_end"]):
                    out.append(f"> **{r['verse']}** {scripture_plain(r['text'])}")
                out.append("")
            out.append(n["note_text"].strip())
            out.append("")
            out.append(f"*Last edited {local_time(n['updated_at'])}*")
            out.append("")
        return "\n".join(out)

    def _file_dialog(self, title, filename, filter_, save, on_chosen):
        """Open a file dialog without blocking and call on_chosen(path) with the result.

        On Android the dialog is the system document picker, which only reports its
        result asynchronously, and the path is a content:// URI (read and written
        through QFile).
        """
        start = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        dlg = QFileDialog(self, title, str(Path(start) / filename) if save else start, filter_)
        dlg.setAcceptMode(QFileDialog.AcceptSave if save else QFileDialog.AcceptOpen)
        dlg.setFileMode(QFileDialog.AnyFile if save else QFileDialog.ExistingFile)
        if save:
            dlg.selectFile(filename)
        self._dialog = dlg  # keep a reference until it finishes

        def chosen(*_):
            urls = dlg.selectedUrls()
            path = ""
            if urls:
                url = urls[0]
                path = url.toLocalFile() if url.isLocalFile() else url.toString()
            elif dlg.selectedFiles():
                path = dlg.selectedFiles()[0]
            print(f"VerseLens: file dialog chose {path!r}")
            self._dialog = None
            if path:
                on_chosen(path)

        dlg.accepted.connect(chosen)
        dlg.rejected.connect(lambda: setattr(self, "_dialog", None))
        dlg.open()

    def _write_file(self, path, text, ok_message, fail_title):
        try:
            write_text_file(path, text)
            self.toast.show_message(ok_message)
        except OSError as e:
            self.show_text(fail_title, f"<p>{html.escape(str(e))}</p>")

    def export_markdown(self):
        if not db.all_notes():
            self.toast.show_message("No notes to export yet")
            return
        self._file_dialog("Export notes", "VerseLens notes.md", "Markdown (*.md)", True,
                          lambda path: self._write_file(path, self._notes_markdown(), "Notes exported",
                                                        "Export failed"))

    def copy_all_notes(self):
        if not db.all_notes():
            self.toast.show_message("No notes to copy yet")
            return
        QGuiApplication.clipboard().setText(self._notes_markdown())
        self.toast.show_message("All notes copied")

    def backup(self):
        self._file_dialog("Back up", "VerseLens backup.json", "VerseLens backup (*.json)", True,
                          lambda path: self._write_file(path, db.export_json(), "Backup saved", "Backup failed"))

    def restore(self):
        self._file_dialog("Restore from a backup", "", "VerseLens backup (*.json);;All files (*)", False,
                          self._restore_from)

    def _restore_from(self, path):
        import json
        try:
            added = db.import_annotations(json.loads(read_text_file(path)))
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.show_text("Restore failed", f"<p>{html.escape(str(e))}</p>")
            return
        self.show_chapter(keep_scroll=True)
        if not any(added.values()):
            body = "<p>Nothing new to add: everything in this backup is already on this device.</p>"
        else:
            body = (f"<p>Added {plural(added['notes'], 'note')}, {plural(added['bookmarks'], 'bookmark')} and "
                    f"{plural(added['highlights'], 'highlight')}. Everything already on this device was kept.</p>")
        self.show_text("Backup restored", body)

    # ----- search -----

    def _quick_search(self):
        QGuiApplication.inputMethod().commit()
        q = self.quick_search.text().strip()
        if not q:
            return
        self.search.setText(q)
        self.search_text()
        self.show_page(self.SEARCH)

    def open_search(self):
        if not self.search_query:
            self._render_search()
        self.show_page(self.SEARCH)
        self.search.setFocus()
        self.search.selectAll()

    def search_text(self):
        QGuiApplication.inputMethod().commit()  # take the word still being typed on Android
        q = self.search.text().strip()
        self.search_query = q
        self.search_matches = db.search_verses(q) if q else []
        self.search_shown = min(SEARCH_PAGE_SIZE, len(self.search_matches))
        self._render_search()
        self.search_results.setFocus()

    def _render_search(self, keep_scroll=False):
        t = self.theme
        if not self.search_query:
            self.search_results.setHtml(
                f"<p style='color:{t['sub']};'>Words match their beginnings: <b>faith</b> also finds "
                "<i>faithful</i> and <i>faithfulness</i>. Put a phrase in \"quotes\" to find it exactly.</p>")
            return
        bar = self.search_results.verticalScrollBar()
        pos = bar.value()
        total, shown = len(self.search_matches), self.search_shown
        if total == 0:
            summary = "No verses found."
        elif shown < total:
            summary = f"Showing {shown} of {total} verses"
        else:
            summary = f"{total} verse{'s' if total != 1 else ''} found"
        parts = [f"<p style='color:{t['sub']};'>{summary}</p>"]
        for r in self.search_matches[:shown]:
            text = self._scripture(r["text_hl"])
            text = text.replace(db.HIT_OPEN, f"<span style='background-color:{t['hit']};font-weight:600;'>")
            text = text.replace(db.HIT_CLOSE, "</span>")
            parts.append(
                f"<p><a href='goto:{r['book_number']}:{r['chapter']}:{r['verse']}' style='text-decoration:none;'>"
                f"<b>{html.escape(r['book'])} {r['chapter']}:{r['verse']}</b></a><br>{text}</p>"
            )
        if shown < total:
            parts.append(f"<p align='center'><a href='more:'><b>Show {min(SEARCH_PAGE_SIZE, total - shown)} more</b></a></p>")
        self.search_results.setHtml("".join(parts))
        if keep_scroll:
            QTimer.singleShot(0, lambda: bar.setValue(pos))

    def _search_link(self, url):
        value = url.toString()
        if value.startswith("more:"):
            self.search_shown = min(self.search_shown + SEARCH_PAGE_SIZE, len(self.search_matches))
            self._render_search(keep_scroll=True)
        else:
            self._goto_link(url)

    # ----- info pages -----

    def _sync_controls(self):
        for box, on in ((self.dark_box, self.dark), (self.red_box, self.red_letter)):
            box.blockSignals(True)
            box.setChecked(on)
            box.blockSignals(False)
        self.size_label.setText(f"{self.font_size} pt")
        self._update_fields()

    def translation_info(self):
        t = self.translation
        e = lambda s: html.escape(str(s or ""))
        self.show_text(
            "About the King James text",
            f"<h2>{e(t['name'])}</h2>"
            f"<p>The King James Version (1611; this text follows the later standard edition) is in the "
            "public domain in most of the world.</p>"
            f"<h3>Rights</h3><p>{e(t['rights'])}</p>"
            "<h3>Words in italics</h3><p>Words the translators added to make the English read well, "
            "with no direct counterpart in the Hebrew or Greek, are shown in <i>italics</i>, as in "
            "printed King James Bibles.</p>"
            "<h3>Words of Jesus</h3><p>The words of Jesus are shown in <span style='color:"
            f"{self.theme['red']};'>red</span>, as in red-letter editions. Turn this off in Settings.</p>"
        )

    def show_about(self):
        icon = resource_path("verselens_icon.png")
        img = f"<p><img src='{icon}' width='96' height='96'></p>" if icon.exists() else ""
        self.show_text(f"About {APP_NAME}", f"""
        {img}
        <h2>{APP_NAME}</h2>
        <p>{APP_SUBTITLE}<br>Version {APP_VERSION}</p>
        <p><b>{APP_NAME}</b> is an offline King James Bible for reading and study:</p>
        <ul>
            <li>Chapter, single-verse and verse-range reading</li>
            <li>Notes on a verse, a passage or a whole chapter, with #tags</li>
            <li>Bookmarks and colour highlighting</li>
            <li>Fast full-text search</li>
            <li>Export and back up your notes</li>
        </ul>
        <h3>Your data</h3>
        <p>{APP_NAME} works fully offline and collects nothing. Notes, bookmarks and highlights are stored
        only on this device; use <b>Settings → Back up</b> to keep a copy.</p>
        """)

    def show_text(self, title, body):
        self.text_page.title.setText(title)
        self.text_browser.setHtml(body)
        self.show_page(self.TEXT)

    # ----- font and theme -----

    def _font(self, d):
        self.font_size = max(8, min(28, self.font_size + d))
        db.set_setting("font_size", self.font_size)
        self.size_label.setText(f"{self.font_size} pt")
        self._apply_font()

    def _apply_font(self):
        css = f"QTextBrowser{{font-size:{self.font_size}pt;}}"
        for b in (self.reader, self.search_results, self.text_browser, self.notes_list, self.marks_list,
                  self.note_editor.quote):
            b.setStyleSheet(css)
        self.note_editor.editor.setStyleSheet(f"QTextEdit{{font-size:{self.font_size}pt;}}")

    def _toggle_theme(self, on):
        self.dark = bool(on)
        db.set_setting("dark", "1" if self.dark else "0")
        self._apply_theme()
        self.book_columns = None
        self.show_chapter(keep_scroll=True)
        if self.note:
            self._refresh_note_header()

    def _toggle_red_letter(self, on):
        self.red_letter = bool(on)
        db.set_setting("red_letter", "1" if on else "0")
        self.show_chapter(keep_scroll=True)

    def closeEvent(self, e):
        if self.note:
            self._save_note()
        if self.recorder.active:
            # Let the recorder finish the file; an unfinished .m4a can't be played.
            self.recorder.shutdown()
            loop, timer = QEventLoop(), QElapsedTimer()
            timer.start()
            while self.recorder.active and timer.elapsed() < 5000:
                loop.processEvents(QEventLoop.AllEvents, 100)
        if self.player:
            self.player.stop()
        super().closeEvent(e)

def build_splash():
    """Start-up screen: the icon, the app name and what it is, in the user's theme.
    A card on the desktop; on Android the whole screen, since Android would otherwise
    show a plain light background around it."""
    saved_dark = db.get_setting("dark", None)
    t = THEMES["dark" if (system_prefers_dark() if saved_dark is None else saved_dark == "1") else "light"]
    screen = QGuiApplication.primaryScreen()
    dpr = screen.devicePixelRatio() if screen else 1.0
    avail = screen.geometry() if screen else None
    full = QGuiApplication.platformName() == "android" and avail is not None
    if full:
        width, height = avail.width(), avail.height()
    else:
        width, height = 620, 220
        if avail:  # fit narrow screens
            width = max(300, min(width, avail.width() - 32))

    icon_size = 120 if width < 560 else 140
    name_font = QFont()
    name_font.setPixelSize(36 if width < 560 else 44)
    name_font.setWeight(QFont.Bold)
    sub_font = QFont()
    sub_font.setPixelSize(16 if width < 560 else 19)
    name_m, sub_m = QFontMetrics(name_font), QFontMetrics(sub_font)
    gap = 24
    text_w = min(max(name_m.horizontalAdvance(APP_NAME), sub_m.horizontalAdvance(APP_SUBTITLE)) + 4,
                 width - icon_size - gap - 64)
    sub_lines = 1 if sub_m.horizontalAdvance(APP_SUBTITLE) <= text_w else 2
    text_h = name_m.height() + 8 + sub_m.height() * sub_lines
    block_w = icon_size + gap + text_w
    x = (width - block_w) / 2 if full else 32
    y_mid = height / 2

    pix = QPixmap(int(width * dpr), int(height * dpr))
    pix.setDevicePixelRatio(dpr)
    pix.fill(QColor(t["window"]) if full else Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    if not full:
        p.setPen(QPen(QColor(t["mid"]), 1))
        p.setBrush(QColor(t["base"]))
        p.drawRoundedRect(QRectF(0.5, 0.5, width - 1, height - 1), 22, 22)
    p.drawPixmap(int(x), int(y_mid - icon_size / 2), rounded_icon(icon_size, dpr))
    tx, top = x + icon_size + gap, y_mid - text_h / 2
    p.setFont(name_font)
    p.setPen(QColor(t["text"]))
    p.drawText(QRectF(tx, top, text_w, name_m.height()), Qt.AlignLeft | Qt.AlignVCenter, APP_NAME)
    p.setFont(sub_font)
    p.setPen(QColor(t["sub"]))
    p.drawText(QRectF(tx, top + name_m.height() + 8, text_w, sub_m.height() * sub_lines),
               Qt.AlignLeft | Qt.TextWordWrap, APP_SUBTITLE)
    p.end()

    splash = QSplashScreen(pix)
    if not full:
        splash.setAttribute(Qt.WA_TranslucentBackground)
    splash.setWindowFlag(Qt.WindowStaysOnTopHint)
    splash.setWindowIcon(app_icon())
    return splash

def main():
    app = QApplication(sys.argv)
    app.setOrganizationName(ORG_NAME)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(app_icon())
    app.setStyle("Fusion")

    splash = build_splash()
    splash.show()
    app.processEvents()

    w = MainWindow()
    QTimer.singleShot(900, splash.close)
    QTimer.singleShot(900, w.show)
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
