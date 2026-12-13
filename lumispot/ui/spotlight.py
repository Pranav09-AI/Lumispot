"""The floating Spotlight-style search window."""

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from lumispot.config import MAX_RESULTS
from lumispot.core.db import IndexDB
from lumispot.core.launcher import open_path
from lumispot.ui.icons import IconProvider

STYLE = """
#container {
    background-color: rgba(28, 28, 30, 0.97);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 16px;
}
QLineEdit {
    background: transparent;
    border: none;
    color: #f2f2f7;
    font-size: 21px;
    padding: 8px 6px;
    selection-background-color: rgba(10, 132, 255, 0.6);
}
QListWidget {
    background: transparent;
    border: none;
    color: #e5e5ea;
    font-size: 14px;
    outline: none;
}
QListWidget::item {
    padding: 7px 10px;
    border-radius: 8px;
}
QListWidget::item:selected {
    background: rgba(10, 132, 255, 0.38);
    color: #ffffff;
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
        self.resize(680, 430)
        self._build_ui()

    # -- construction -------------------------------------------------------
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.frame = QFrame(self)
        self.frame.setObjectName("container")
        outer.addWidget(self.frame)

        lay = QVBoxLayout(self.frame)
        lay.setContentsMargins(14, 12, 14, 10)
        lay.setSpacing(6)

        self.search = QLineEdit(self.frame)
        self.search.setPlaceholderText("Search files, folders, apps\u2026")
        self.search.textChanged.connect(self._on_text)
        self.search.installEventFilter(self)
        lay.addWidget(self.search)

        self.list = QListWidget(self.frame)
        self.list.setIconSize(QSize(18, 18))
        self.list.itemActivated.connect(self._open_item)
        self.list.currentItemChanged.connect(self._on_current_changed)
        lay.addWidget(self.list, 1)

        self.path_label = QLabel("", self.frame)
        self.path_label.setObjectName("path")
        lay.addWidget(self.path_label)

        self.setStyleSheet(STYLE)

    # -- showing / hiding ---------------------------------------------------
    def toggle(self) -> None:
        if self.isVisible() and self.isActiveWindow():
            self.hide()
        else:
            self.show_centered()

    def show_centered(self) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        self.move(
            geo.center().x() - self.width() // 2,
            geo.top() + int(geo.height() * 0.22),
        )
        self.show()
        self.raise_()
        self.activateWindow()
        self.search.setFocus()
        self.search.selectAll()

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self.search.clear()
        self.list.clear()
        self.path_label.clear()
        super().hideEvent(event)

    # -- search results -----------------------------------------------------
    def _on_text(self, text: str) -> None:
        self.list.clear()
        self.path_label.clear()
        if not text.strip():
            return
        for path, name, kind in self.db.search(text, MAX_RESULTS):
            item = QListWidgetItem(name)
            item.setIcon(self.icons.for_result(path, kind, name))
            item.setData(Qt.UserRole, path)
            item.setToolTip(path)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _on_current_changed(self, current, _previous) -> None:
        self.path_label.setText(self._path_of(current) if current else "")

    def _path_of(self, item: QListWidgetItem) -> str:
        path = item.data(Qt.UserRole) or ""
        # show the parent folder, more useful than the full path for a file
        return path.rsplit("\\", 1)[0] if "\\" in path else path

    def _open_item(self, item: QListWidgetItem) -> None:
        path = item.data(Qt.UserRole)
        if path:
            open_path(path)
        self.hide()

    def _move_selection(self, delta: int) -> None:
        count = self.list.count()
        if not count:
            return
        row = (self.list.currentRow() + delta) % count
        self.list.setCurrentRow(row)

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
