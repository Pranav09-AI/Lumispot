"""The floating Spotlight-style search window."""

from PySide6.QtCore import QEvent, QEasingCurve, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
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
from lumispot.ui.branding import draw_logo
from lumispot.ui.icons import IconProvider
from lumispot.ui.win_focus import force_foreground

WINDOW_WIDTH = 640
COLLAPSED_HEIGHT = 60
EXPANDED_HEIGHT = 420
ANIMATION_MS = 180
PILL_RADIUS = 30  # half of COLLAPSED_HEIGHT = full pill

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
    background-color: rgba(28, 28, 32, 0.98);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 30px;
}
QLineEdit {
    background: transparent;
    border: none;
    color: #f2f2f7;
    font-size: 18px;
    padding: 6px 4px;
    selection-background-color: rgba(10, 132, 255, 0.6);
}
QListWidget {
    background: transparent;
    border: none;
    color: #e5e5ea;
    font-size: 13px;
    outline: none;
}
QListWidget::item {
    padding: 6px 10px;
    border-radius: 8px;
}
QListWidget::item:selected {
    background: rgba(10, 132, 255, 0.35);
    color: #ffffff;
}
QFrame#separator {
    background-color: rgba(255, 255, 255, 0.08);
    border: none;
    max-height: 1px;
}
QLabel#path {
    color: rgba(235, 235, 245, 0.45);
    font-size: 11px;
    padding: 2px 8px;
}
"""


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
        self.setFixedWidth(WINDOW_WIDTH)
        self.setFixedHeight(COLLAPSED_HEIGHT)
        self._build_ui()
        self._build_animations()

    # -- construction -------------------------------------------------------
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.frame = QFrame(self)
        self.frame.setObjectName("container")
        outer.addWidget(self.frame)

        lay = QVBoxLayout(self.frame)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(6)

        self.search = QLineEdit(self.frame)
        self.search.setPlaceholderText("Lumispot search\u2026")
        logo = QPixmap.fromImage(draw_logo(64)).scaled(
            20, 20, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.search.addAction(QIcon(logo), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self._on_text)
        self.search.installEventFilter(self)
        lay.addWidget(self.search)

        self.separator = QFrame(self.frame)
        self.separator.setObjectName("separator")
        self.separator.hide()
        lay.addWidget(self.separator)

        self.list = QListWidget(self.frame)
        self.list.setIconSize(QSize(18, 18))
        self.list.itemActivated.connect(self._open_item)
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
        self._height_anim.stop()
        self._height_anim.setStartValue(self.height())
        self._height_anim.setEndValue(target)
        self._height_anim.start()

    def _animate_fade(self, target: float) -> None:
        self._fade_anim.stop()
        self._fade_anim.setStartValue(self._opacity.opacity())
        self._fade_anim.setEndValue(target)
        self._fade_anim.start()

    def _expand(self) -> None:
        if self._expanded:
            return
        self._expanded = True
        self.list.show()
        self.separator.show()
        self.path_label.show()
        self._animate_height(EXPANDED_HEIGHT)
        self._animate_fade(1.0)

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
        self.setFixedHeight(COLLAPSED_HEIGHT)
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

    def _add_group(self, title: str, entries: list[tuple[str, str, str, int | None]]) -> None:
        header = QListWidgetItem(title.upper())
        header.setFlags(Qt.NoItemFlags)
        font = header.font()
        font.setPointSize(8)
        font.setBold(True)
        header.setFont(font)
        header.setForeground(QColor(150, 150, 160))
        self.list.addItem(header)
        for path, name, kind, size in entries:
            label = name if size is None else f"{name}   \u00b7   {format_size(size)}"
            item = QListWidgetItem(label)
            item.setIcon(self.icons.for_result(path, kind, name))
            item.setData(Qt.UserRole, path)
            if path.startswith("url:"):
                item.setToolTip(path[4:])
            elif path.startswith("calc:"):
                item.setToolTip("Press Enter to copy the result")
            else:
                item.setToolTip(path)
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
            return "Press Enter to copy the result"
        if path.startswith("url:"):
            return f"{path[4:]}  \u00b7  Press Enter to open in your browser"
        if path.startswith(("ms-settings:", "windowsdefender:")):
            return "Windows Settings"
        # show the parent folder, more useful than the full path for a file
        return path.rsplit("\\", 1)[0] if "\\" in path else path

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

    # -- event handling -----------------------------------------------------
    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt naming
        if obj is self.search and event.type() == QEvent.KeyPress:
            key = event.key()
            if key == Qt.Key_Escape:
                self.hide()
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
