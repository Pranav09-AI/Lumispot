"""The Lumispot logo, drawn in code so it scales to any size."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)


def draw_logo(size: int = 512) -> QImage:
    """Render the logo (dark tile, glowing magnifier lens) at any resolution."""
    image = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    s = float(size)

    # Dark rounded tile with a soft diagonal gradient.
    tile = QRectF(s * 0.02, s * 0.02, s * 0.96, s * 0.96)
    radius = s * 0.22
    background = QLinearGradient(tile.topLeft(), tile.bottomRight())
    background.setColorAt(0.0, QColor("#26262B"))
    background.setColorAt(1.0, QColor("#0B0B0D"))
    painter.setPen(Qt.NoPen)
    painter.setBrush(background)
    painter.drawRoundedRect(tile, radius, radius)

    # Subtle inner border.
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor(255, 255, 255, 30), max(1.0, s * 0.006)))
    inner = tile.adjusted(s * 0.005, s * 0.005, -s * 0.005, -s * 0.005)
    painter.drawRoundedRect(inner, radius, radius)

    cx, cy = s * 0.44, s * 0.42
    lens_radius = s * 0.19

    # Warm glow behind the lens.
    glow = QRadialGradient(QPointF(cx, cy), s * 0.40)
    glow.setColorAt(0.0, QColor(255, 184, 76, 170))
    glow.setColorAt(1.0, QColor(255, 184, 76, 0))
    painter.setPen(Qt.NoPen)
    painter.setBrush(glow)
    painter.drawEllipse(QPointF(cx, cy), s * 0.40, s * 0.40)

    # Glass of the lens.
    glass = QRadialGradient(
        QPointF(cx - lens_radius * 0.3, cy - lens_radius * 0.35), lens_radius * 1.4
    )
    glass.setColorAt(0.0, QColor(255, 226, 160, 235))
    glass.setColorAt(1.0, QColor(255, 138, 40, 150))
    painter.setBrush(glass)
    painter.drawEllipse(QPointF(cx, cy), lens_radius * 0.82, lens_radius * 0.82)

    # White ring around the lens.
    pen = QPen(QColor("#FFFFFF"), s * 0.075)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawEllipse(QPointF(cx, cy), lens_radius, lens_radius)

    # Highlight on the glass.
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(255, 255, 255, 210))
    painter.drawEllipse(
        QPointF(cx - lens_radius * 0.42, cy - lens_radius * 0.42),
        s * 0.042,
        s * 0.042,
    )

    # Handle.
    pen = QPen(QColor("#FFFFFF"), s * 0.085)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    painter.drawLine(
        QPointF(cx + lens_radius * 0.78, cy + lens_radius * 0.78),
        QPointF(s * 0.76, s * 0.74),
    )

    # Little sparkle.
    sx, sy, spark = s * 0.76, s * 0.24, s * 0.055
    pen = QPen(QColor(255, 208, 138, 230), s * 0.018)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    painter.drawLine(QPointF(sx - spark, sy), QPointF(sx + spark, sy))
    painter.drawLine(QPointF(sx, sy - spark), QPointF(sx, sy + spark))

    painter.end()
    return image
