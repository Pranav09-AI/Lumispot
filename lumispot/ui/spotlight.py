"""The floating Spotlight-style search window."""

from PySide6.QtCore import QEvent, QEasingCurve, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from lumispot.config import MAX_RESULTS
from lumispot.core.calculator import evaluate
from lumispot.core.db import IndexDB, format_size, parse_size_filter
from lumispot.core.filetypes import CODE_EXTENSIONS, category, extension
from lumispot.core.launcher import open_path
from lumispot.core.settings_catalog import search_pages
from lumispot.core.weburl import detect_url, display_url
from lumispot.ui.icons import IconProvider
from lumispot.ui.win_focus import force_foreground

WINDOW_WIDTH = 440
COLLAPSED_HEIGHT = 76
EXPANDED_HEIGHT = 460  # cap - the window shrinks to fit fewer results
ANIMATION_MS = 180
PILL_RADIUS = 38  # half of COLLAPSED_HEIGHT = full pill (frame corner radius)
SEARCH_BUTTON_SIZE = 56  # the round button at the bar's right end
SHADOW_MARGIN = 30  # transparent room around the frame for its painted shadow

GROUP_TITLES = [
    ("calc", "Calculator"),
    ("url", "Open"),
    ("app", "Applications"),
    ("setting", "Settings"),
    ("media", "Media"),
    ("document", "Documents"),
    ("folder", "Folders"),
    ("code", "Code"),
    ("other", "Other files"),
]
HIDDEN_GROUPS = {"code", "other"}
PER_GROUP = 4
MIN_VISIBLE = 3  # show code/other only when there are fewer good results than this

STYLE = """
#container {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(255, 255, 255, 0.92), stop:0.55 rgba(243, 250, 240, 0.94),
        stop:1 rgba(228, 243, 225, 0.95));
    border: 1px solid rgba(110, 140, 115, 0.38);
    border-radius: 38px;
}
QLineEdit {
    background: transparent;
    border: none;
    color: #14231a;
    font-size: 20px;
    font-weight: 500;
    padding: 6px 4px;
    selection-background-color: rgba(21, 128, 61, 0.75);
}
QListWidget {
    background: transparent;
    border: none;
    color: #21332a;
    font-size: 13px;
    outline: none;
}
QListWidget::item {
    padding: 6px 10px;
    border-radius: 10px;
}
QListWidget::item:hover {
    background: rgba(21, 128, 61, 0.10);
}
QListWidget::item:selected {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 rgba(18, 101, 58, 0.96), stop:1 rgba(8, 52, 30, 0.96));
    color: #ffffff;
}
QFrame#separator {
    background-color: rgba(20, 46, 32, 0.12);
    border: none;
    max-height: 1px;
}
QLabel#path {
    color: rgba(20, 46, 32, 0.58);
    font-size: 11px;
    padding: 2px 8px;
}
QScrollBar:vertical {
    background: transparent;
    border: none;
    width: 10px;
    margin: 6px 2px;
}
QScrollBar::handle:vertical {
    background: rgba(20, 46, 32, 0.28);
    border-radius: 4px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(21, 128, 61, 0.8);
}
QScrollBar::groove:vertical,
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical,
QScrollBar::sub-page:vertical {
    background: transparent;
    border: none;
    height: 0;
    width: 0;
}
"""


def _search_button_pixmap(size: int = SEARCH_BUTTON_SIZE) -> QPixmap:
    """Dark circular search button with a green glow, for the bar's right end.

    Drawn in a 36-unit space and scaled to ``size`` logical pixels (2x
    supersampled, then downscaled so the glyph stays crisp).
    """
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.scale(2.0 * size / 36.0, 2.0 * size / 36.0)
    cx = cy = 18.0
    # soft green glow bleeding into the pill
    painter.setPen(Qt.NoPen)
    for radius, alpha in ((17.0, 24), (15.5, 38), (14.0, 60)):
        painter.setBrush(QColor(46, 204, 113, alpha))
        painter.drawEllipse(QPointF(cx, cy), radius, radius)
    # dark core
    painter.setBrush(QColor("#0A2B1B"))
    painter.drawEllipse(QPointF(cx, cy), 13.5, 13.5)
    # magnifier glyph
    pen = QPen(QColor("#FFFFFF"), 2.4)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawEllipse(QPointF(cx - 1.4, cy - 1.4), 4.2, 4.2)
    painter.drawLine(QPointF(cx + 1.6, cy + 1.6), QPointF(cx + 5.4, cy + 5.4))
    painter.end()
    # Drawn at 2x and downscaled so the glyph stays crisp at display size.
    return pixmap.scaled(size, size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


class ResultList(QListWidget):
    """A result list that reports its real height.

    QListWidget::sizeHint() answers a fixed 256x192 no matter how many rows
    it holds, which would keep the window from ever shrinking to fit.
    """

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt naming
        rows = sum(self.sizeHintForRow(row) for row in range(self.count()))
        return QSize(super().sizeHint().width(), max(rows, 0))


class SpotlightWindow(QWidget):
    def __init__(self, db: IndexDB):
        super().__init__(
            None,
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool,
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Lumispot")
        self.db = db
        self.icons = IconProvider()
        self._expanded = False
        self._height = COLLAPSED_HEIGHT
        self.show_all_types = False
        self._selectable: list[QListWidgetItem] = []
        self._trim_timer = QTimer(self)
        self._trim_timer.setSingleShot(True)
        self._trim_timer.setInterval(30_000)
        self._trim_timer.timeout.connect(self._trim_memory)
        self.setFixedWidth(WINDOW_WIDTH + 2 * SHADOW_MARGIN)
        self.setFixedHeight(COLLAPSED_HEIGHT + 2 * SHADOW_MARGIN)
        self._build_ui()
        self._build_animations()

    # -- construction -------------------------------------------------------
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(
            SHADOW_MARGIN, SHADOW_MARGIN, SHADOW_MARGIN, SHADOW_MARGIN
        )

        self.frame = QFrame(self)
        self.frame.setObjectName("container")
        outer.addWidget(self.frame)

        lay = QVBoxLayout(self.frame)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(6)

        self.search = QLineEdit(self.frame)
        self.search.setPlaceholderText("Lumispot search\u2026")
        palette = self.search.palette()
        palette.setColor(QPalette.PlaceholderText, QColor(20, 46, 32, 105))
        self.search.setPalette(palette)
        self.search.textChanged.connect(self._on_text)
        self.search.installEventFilter(self)

        # round search button at the bar's right end (acts like Enter);
        # a real button, not a line-edit action - those render tiny (~16px)
        self.search_button = QPushButton(self.frame)
        self.search_button.setFixedSize(SEARCH_BUTTON_SIZE, SEARCH_BUTTON_SIZE)
        self.search_button.setFocusPolicy(Qt.NoFocus)
        self.search_button.setCursor(Qt.PointingHandCursor)
        self.search_button.setToolTip("Open the selected result")
        self.search_button.setIcon(QIcon(_search_button_pixmap()))
        self.search_button.setIconSize(QSize(SEARCH_BUTTON_SIZE, SEARCH_BUTTON_SIZE))
        self.search_button.setFlat(True)
        self.search_button.clicked.connect(self._open_current)

        search_row = QWidget(self.frame)
        row_layout = QHBoxLayout(search_row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(8)
        row_layout.addWidget(self.search, 1)
        row_layout.addWidget(self.search_button, 0, Qt.AlignVCenter)
        lay.addWidget(search_row)

        self.separator = QFrame(self.frame)
        self.separator.setObjectName("separator")
        self.separator.hide()
        lay.addWidget(self.separator)

        self.list = ResultList(self.frame)
        self.list.setIconSize(QSize(18, 18))
        # the search box keeps the keyboard no matter where the mouse is
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.setMouseTracking(True)
        self.list.viewport().setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.list.itemActivated.connect(self._open_item)
        self.list.itemClicked.connect(self._open_item)
        self.list.entered.connect(self._on_hover)
        self.list.currentItemChanged.connect(self._on_current_changed)
        self.list.hide()
        lay.addWidget(self.list, 1)

        self.path_label = QLabel("", self.frame)
        self.path_label.setObjectName("path")
        self.path_label.hide()
        lay.addWidget(self.path_label)

        self._opacity = QGraphicsOpacityEffect(self.list)
        self._opacity.setOpacity(0.0)
        self.list.setGraphicsEffect(self._opacity)

        self.setStyleSheet(STYLE)

    def _build_animations(self) -> None:
        self._height_anim = QVariantAnimation(self)
        self._height_anim.setDuration(ANIMATION_MS)
        self._height_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._height_anim.valueChanged.connect(
            lambda value: self.setFixedHeight(int(value))
        )
        self._height_anim.finished.connect(self._on_height_animation_done)

        self._fade_anim = QVariantAnimation(self)
        self._fade_anim.setDuration(ANIMATION_MS)
        self._fade_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._fade_anim.valueChanged.connect(self._opacity.setOpacity)

    # -- expand / collapse --------------------------------------------------
    def _animate_height(self, target: int) -> None:
        # target is the pill height; the window adds the shadow margins
        self._height_anim.stop()
        self._height_anim.setStartValue(self.height())
        self._height_anim.setEndValue(target + 2 * SHADOW_MARGIN)
        self._height_anim.start()

    def _animate_fade(self, target: float) -> None:
        self._fade_anim.stop()
        self._fade_anim.setStartValue(self._opacity.opacity())
        self._fade_anim.setEndValue(target)
        self._fade_anim.start()

    def _content_height(self) -> int:
        """Pill height that fits the current results, up to the cap.

        Computed from the children directly: QLayout caches its size hint
        (per layout and per item) and never notices the list growing or
        shrinking between queries.
        """
        lay = self.frame.layout()
        children = (
            # the search row is as tall as the round button, not the text field
            max(self.search.sizeHint().height(), SEARCH_BUTTON_SIZE)
            + max(self.separator.sizeHint().height(), 1)
            + self.list.sizeHint().height()  # ResultList: the real height
            + self.path_label.sizeHint().height()
        )
        hint = (
            lay.contentsMargins().top()
            + lay.contentsMargins().bottom()
            + children
            + lay.spacing() * 3  # gaps between the four children
        )
        return max(COLLAPSED_HEIGHT, min(EXPANDED_HEIGHT, hint))

    def _expand(self) -> None:
        self.list.show()
        self.separator.show()
        self.path_label.show()
        target = self._content_height()
        if not self._expanded:
            self._expanded = True
            self._animate_fade(1.0)
        if self.height() != target + 2 * SHADOW_MARGIN:
            self._animate_height(target)

    def _collapse(self) -> None:
        if not self._expanded:
            return
        self._expanded = False
        self._animate_height(COLLAPSED_HEIGHT)
        self._animate_fade(0.0)
        self.path_label.hide()
        self.separator.hide()

    def _reset_compact(self) -> None:
        """Snap back to the slim bar without animation (used when hiding)."""
        self._height_anim.stop()
        self._fade_anim.stop()
        self._expanded = False
        self.setFixedHeight(COLLAPSED_HEIGHT + 2 * SHADOW_MARGIN)
        self._opacity.setOpacity(0.0)
        self.list.hide()
        self.separator.hide()
        self.path_label.hide()

    def _on_height_animation_done(self) -> None:
        if not self._expanded:
            self.list.hide()

    # -- showing / hiding ---------------------------------------------------
    def toggle(self) -> None:
        if self.isVisible() and self.isActiveWindow():
            self.hide()
        else:
            self.show_centered()

    def show_centered(self) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        self._reset_compact()
        self.move(
            geo.center().x() - self.width() // 2,
            geo.top() + int(geo.height() * 0.22),
        )
        self.show()
        self.raise_()
        handle = self.windowHandle()
        if handle is not None:
            handle.requestActivate()
        else:
            self.activateWindow()
        self.search.setFocus()
        self.search.selectAll()
        # Windows may grant foreground activation a moment after show(),
        # which silently drops the focus above - re-assert it once settled.
        QTimer.singleShot(15, self._focus_search)

    def _focus_search(self) -> None:
        if not self.isVisible():
            return
        self.raise_()
        force_foreground(int(self.winId()))
        self.search.setFocus(Qt.ActiveWindowFocusReason)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        """Soft shadow around the pill, painted in the window margin.

        Hand-painted because a QGraphicsDropShadowEffect on the frame
        composites the whole subtree offset, spilling rows past the pill.
        """
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        base = QRectF(self.frame.geometry()).translated(0, 6)
        for layer in range(12, 0, -1):
            grow = layer * 2.0
            radius = PILL_RADIUS + grow
            painter.setBrush(QColor(0, 0, 0, 9))
            painter.drawRoundedRect(
                base.adjusted(-grow, -grow, grow, grow), radius, radius
            )
        painter.end()

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self.search.clear()
        self.list.clear()
        self.path_label.clear()
        self._selectable = []
        self._reset_compact()
        self._trim_timer.start()  # give memory back once we're idle
        super().hideEvent(event)

    def _trim_memory(self) -> None:
        """Push unused pages out of RAM after the bar has been idle."""
        if self.isVisible():
            return
        import gc

        gc.collect()
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            process = ctypes.c_void_p(kernel32.GetCurrentProcess())
            psapi = ctypes.windll.psapi
            psapi.EmptyWorkingSet.argtypes = [ctypes.c_void_p]
            psapi.EmptyWorkingSet.restype = ctypes.c_int
            psapi.EmptyWorkingSet(process)
        except (AttributeError, OSError):
            pass

    # -- search results -----------------------------------------------------
    def set_show_all_types(self, enabled: bool) -> None:
        self.show_all_types = enabled
        if self.search.text().strip():
            self._on_text(self.search.text())

    def _on_text(self, text: str) -> None:
        self.list.clear()
        self.path_label.clear()
        self._selectable = []
        if not text.strip():
            self._collapse()
            return

        rows = self.db.search(text, MAX_RESULTS)
        remaining, size_filter = parse_size_filter(text)
        if size_filter is not None and not remaining.strip():
            # pure size query: one flat list, biggest file first
            if rows:
                self._add_group("Largest files", rows)
                self._expand()
            else:
                self._collapse()
            return

        grouped: dict[str, list[tuple[str, str, str, int | None]]] = {}
        for path, name, kind, size in rows:
            grouped.setdefault(category(path, kind), []).append((path, name, kind, size))
        calc_query = remaining if size_filter is not None else text
        result = evaluate(calc_query)
        if result is not None:
            grouped["calc"] = [
                (f"calc:{result}", f"{calc_query.strip()} = {result}", "calc", None)
            ]
        settings = search_pages(text, PER_GROUP)
        if settings:
            grouped["setting"] = [(uri, name, kind, None) for uri, name, kind in settings]

        url = detect_url(text)
        # a real file with that exact name always wins over opening a browser
        same_name = text.strip().lower()
        if url and not any(name.lower() == same_name for _p, name, _k, _s in rows):
            grouped["url"] = [
                (f"url:{url}", f"Open {display_url(url)}", "url", None)
            ]

        query = text.strip().lower()
        explicit = extension(query) in CODE_EXTENSIONS or any(
            name.lower() == query for _p, name, _k, _s in rows
        )
        visible_core = sum(
            len(grouped.get(key, []))
            for key, _title in GROUP_TITLES
            if key not in HIDDEN_GROUPS
        )
        show_special = self.show_all_types or explicit or visible_core < MIN_VISIBLE

        for key, title in GROUP_TITLES:
            entries = grouped.get(key, [])
            if not entries:
                continue
            if key in HIDDEN_GROUPS and not show_special:
                continue
            self._add_group(title, entries[:PER_GROUP])

        if self._selectable:
            self.list.setCurrentItem(self._selectable[0])
            self._expand()
            # selecting while the list was still collapsed can leave it
            # scrolled past the group header
            self.list.scrollToTop()
        else:
            self._collapse()

    def _add_group(self, title: str, entries: list[tuple[str, str, str, int | None]]) -> None:
        header = QListWidgetItem(title.upper())
        header.setFlags(Qt.NoItemFlags)
        font = header.font()
        font.setPointSize(8)
        font.setBold(True)
        header.setFont(font)
        header.setForeground(QColor(96, 118, 102))
        self.list.addItem(header)
        for path, name, kind, size in entries:
            label = name if size is None else f"{name}   \u00b7   {format_size(size)}"
            item = QListWidgetItem(label)
            item.setIcon(self.icons.for_result(path, kind, name))
            item.setData(Qt.UserRole, path)
            if path.startswith("url:"):
                item.setToolTip(path[4:])
            elif path.startswith("calc:"):
                item.setToolTip("Press Enter or Ctrl+C to copy the result")
            else:
                item.setToolTip(f"{path}\nCtrl+C to copy the path")
            self.list.addItem(item)
            self._selectable.append(item)

    def _on_current_changed(self, current, _previous) -> None:
        if current is None or not current.flags() & Qt.ItemIsSelectable:
            self.path_label.clear()
            return
        self.path_label.setText(self._path_of(current))

    def _path_of(self, item: QListWidgetItem) -> str:
        path = item.data(Qt.UserRole) or ""
        if path.startswith("calc:"):
            return "Press Enter or Ctrl+C to copy the result"
        if path.startswith("url:"):
            return f"{path[4:]}  \u00b7  Press Enter to open in your browser"
        if path.startswith(("ms-settings:", "windowsdefender:")):
            return "Windows Settings"
        # show the parent folder, more useful than the full path for a file
        return path.rsplit("\\", 1)[0] if "\\" in path else path

    def _open_current(self) -> None:
        """The search button acts like Enter on the selected row."""
        current = self.list.currentItem()
        if current is not None:
            self._open_item(current)

    def _open_item(self, item: QListWidgetItem) -> None:
        if item is None or not item.flags() & Qt.ItemIsSelectable:
            return
        path = item.data(Qt.UserRole)
        if path and path.startswith("calc:"):
            QGuiApplication.clipboard().setText(path.split(":", 1)[1])
        elif path and path.startswith("url:"):
            open_path(path[4:])
        elif path:
            open_path(path)
        self.hide()

    def _move_selection(self, delta: int) -> None:
        count = self.list.count()
        if not count:
            return
        row = self.list.currentRow()
        for _ in range(count):
            row = (row + delta) % count
            item = self.list.item(row)
            if item is not None and item.flags() & Qt.ItemIsSelectable:
                self.list.setCurrentRow(row)
                return

    def _on_hover(self, index) -> None:
        """Selection follows the mouse, the way Spotlight does it."""
        if not index.isValid():
            return
        item = self.list.itemFromIndex(index)
        if item is not None and item.flags() & Qt.ItemIsSelectable:
            self.list.setCurrentItem(item)

    def _copy_current(self) -> bool:
        """Ctrl+C: put the selected row's path (or result) on the clipboard."""
        item = self.list.currentItem()
        if item is None or not item.flags() & Qt.ItemIsSelectable:
            return False
        raw = item.data(Qt.UserRole) or ""
        if raw.startswith("calc:"):
            text = raw.split(":", 1)[1]
        elif raw.startswith("url:"):
            text = raw[4:]
        else:
            text = raw
        QGuiApplication.clipboard().setText(text)
        self.path_label.setText("Copied to clipboard")
        QTimer.singleShot(1200, self._restore_path_label)
        return True

    def _restore_path_label(self) -> None:
        if not self.isVisible():
            return
        current = self.list.currentItem()
        if current is not None and current.flags() & Qt.ItemIsSelectable:
            self.path_label.setText(self._path_of(current))

    # -- event handling -----------------------------------------------------
    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt naming
        if obj is self.search and event.type() == QEvent.KeyPress:
            key = event.key()
            if key == Qt.Key_Escape:
                self.hide()
                return True
            if (
                key == Qt.Key_C
                and event.modifiers() & Qt.ControlModifier
                # leave Ctrl+C alone when the query itself is selected
                and not self.search.hasSelectedText()
                and self._copy_current()
            ):
                return True
            if key == Qt.Key_Down:
                self._move_selection(1)
                return True
            if key == Qt.Key_Up:
                self._move_selection(-1)
                return True
            if key in (Qt.Key_Return, Qt.Key_Enter):
                current = self.list.currentItem()
                if current:
                    self._open_item(current)
                return True
        return super().eventFilter(obj, event)

    def event(self, event) -> bool:  # noqa: N802 - Qt naming
        if event.type() == QEvent.WindowDeactivate:
            self.hide()
        return super().event(event)
