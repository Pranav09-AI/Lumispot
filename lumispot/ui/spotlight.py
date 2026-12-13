"""The floating Spotlight-style search window."""

from PySide6.QtCore import QEvent, QEasingCurve, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QCursor, QGuiApplication, QIcon, QPixmap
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
from lumispot.core.db import IndexDB
from lumispot.core.launcher import open_path
from lumispot.ui.acrylic import enable_acrylic, set_rounded_region
from lumispot.ui.branding import draw_logo
from lumispot.ui.icons import IconProvider

WINDOW_WIDTH = 640
COLLAPSED_HEIGHT = 60
EXPANDED_HEIGHT = 420
ANIMATION_MS = 180
CARD_RADIUS = 28  # keep in sync with #container in STYLE

STYLE = """
#container {
    background-color: rgba(18, 18, 24, 0.55);
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 28px;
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
        self._acrylic_applied = False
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
        self.activateWindow()
        self.search.setFocus()
        self.search.selectAll()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        if not self._acrylic_applied:
            self._acrylic_applied = enable_acrylic(int(self.winId()))
            self._apply_rounded_region()
        super().showEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self._apply_rounded_region()
        super().resizeEvent(event)

    def _apply_rounded_region(self) -> None:
        if self._acrylic_applied:
            set_rounded_region(
                int(self.winId()), self.width(), self.height(), CARD_RADIUS
            )

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self.search.clear()
        self.list.clear()
        self.path_label.clear()
        self._reset_compact()
        super().hideEvent(event)

    # -- search results -----------------------------------------------------
    def _on_text(self, text: str) -> None:
        self.list.clear()
        self.path_label.clear()
        if not text.strip():
            self._collapse()
            return
        for path, name, kind in self.db.search(text, MAX_RESULTS):
            item = QListWidgetItem(name)
            item.setIcon(self.icons.for_result(path, kind, name))
            item.setData(Qt.UserRole, path)
            item.setToolTip(path)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
            self._expand()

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
