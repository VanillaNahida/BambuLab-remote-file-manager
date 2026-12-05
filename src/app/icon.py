"""应用图标：用 QPainter 画一个拓竹绿底 + 白色打印机，免去打包资源。"""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap


def _draw(size: int) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    scale = size / 256.0
    painter.scale(scale, scale)

    gradient = QLinearGradient(0, 0, 256, 256)
    gradient.setColorAt(0.0, QColor('#1FBF63'))
    gradient.setColorAt(1.0, QColor('#00963A'))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(gradient)
    painter.drawRoundedRect(QRectF(6, 6, 244, 244), 56, 56)

    white = QColor('#FFFFFF')
    paper_gray = QColor('#CFE9DA')

    # 上方待打印的纸张
    painter.setBrush(white)
    painter.drawRoundedRect(QRectF(74, 36, 108, 84), 10, 10)
    painter.setBrush(paper_gray)
    painter.drawRoundedRect(QRectF(90, 56, 76, 8), 4, 4)
    painter.drawRoundedRect(QRectF(90, 76, 56, 8), 4, 4)

    # 打印机主体
    painter.setBrush(white)
    painter.drawRoundedRect(QRectF(38, 96, 180, 96), 18, 18)

    # 出纸口
    painter.setBrush(QColor('#00AE42'))
    painter.drawRoundedRect(QRectF(60, 120, 136, 14), 7, 7)

    # 打印出来的成品
    painter.setBrush(white)
    painter.drawRoundedRect(QRectF(80, 164, 96, 58), 10, 10)
    painter.setBrush(paper_gray)
    painter.drawRoundedRect(QRectF(96, 180, 64, 8), 4, 4)
    painter.drawRoundedRect(QRectF(96, 196, 44, 8), 4, 4)

    painter.end()
    return pixmap


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(_draw(size))
    return icon


def app_pixmap(size: int = 96) -> QPixmap:
    return _draw(size)
