"""通用小控件：省略号标签、状态胶囊、文本输入对话框、图标映射。"""

from __future__ import annotations

import os

from PyQt6.QtCore import QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PyQt6.QtWidgets import QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    LineEdit,
    MessageBoxBase,
    SubtitleLabel,
    TransparentToolButton,
    isDarkTheme,
)
from qfluentwidgets import FluentIcon as FIF

from src.app.theme import TEXT_SECONDARY

_TONE_COLORS = {
    'idle': '#8A8A8A',
    'ok': '#12B76A',
    'busy': '#2E90FA',
    'warn': '#F79009',
    'err': '#F04438',
}


class SerialEye(TransparentToolButton):
    """选中时显示原始序列号。"""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(26, 26)
        self.setIconSize(QSize(16, 16))
        self.toggled.connect(self._update_icon)
        self._update_icon(False)

    def _update_icon(self, visible: bool) -> None:
        self.setIcon(FIF.HIDE if visible else FIF.VIEW)
        action = '隐藏序列号' if visible else '显示序列号'
        self.setToolTip(action)
        self.setAccessibleName(action)


class ElidedLabel(BodyLabel):
    """宽度不够时中间省略的标签，完整文本放在 tooltip 里。"""

    def __init__(self, text: str = '', parent: QWidget | None = None):
        super().__init__(parent=parent)
        self._full_text = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setToolTip(text)
        self._apply_elide()

    def setText(self, text: str) -> None:  # noqa: N802 - Qt 命名
        self._full_text = text
        self.setToolTip(text)
        self._apply_elide()

    def fullText(self) -> str:  # noqa: N802 - 与 setText 对应
        return self._full_text

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_elide()

    def _apply_elide(self) -> None:
        width = max(0, self.width() - 4)
        if width <= 0 or not self._full_text:
            super().setText(self._full_text)
            return
        elided = QFontMetrics(self.font()).elidedText(self._full_text, Qt.TextElideMode.ElideMiddle, width)
        super().setText(elided)


class StatusPill(QWidget):
    """圆角状态标签：一个圆点 + 一行小字。"""

    def __init__(self, text: str = '未连接', tone: str = 'idle', parent: QWidget | None = None):
        super().__init__(parent)
        self._text = text
        self._tone = tone
        self._font = QFont(self.font())
        self._font.setPixelSize(12)
        self.setFixedHeight(24)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_status(self, text: str, tone: str = 'idle') -> None:
        if text == self._text and tone == self._tone:
            return
        self._text, self._tone = text, tone
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        metrics = QFontMetrics(self._font)
        return QSize(metrics.horizontalAdvance(self._text) + 32, 24)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(_TONE_COLORS.get(self._tone, _TONE_COLORS['idle']))
        background = QColor(color)
        background.setAlpha(34 if not isDarkTheme() else 58)

        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)

        painter.setBrush(color)
        painter.drawEllipse(QRectF(11, rect.height() / 2 - 2.5, 5, 5))

        painter.setFont(self._font)
        text_color = color.darker(115) if not isDarkTheme() else color.lighter(120)
        painter.setPen(text_color)
        painter.drawText(
            QRectF(22, 0, rect.width() - 26, rect.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self._text,
        )


class TextInputDialog(MessageBoxBase):
    """带单行输入框的对话框，用于新建文件夹 / 重命名。"""

    def __init__(
        self,
        title: str,
        placeholder: str = '',
        default: str = '',
        hint: str = '',
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.titleLabel = SubtitleLabel(title, self)
        self.lineEdit = LineEdit(self)
        self.lineEdit.setPlaceholderText(placeholder)
        self.lineEdit.setText(default)
        self.lineEdit.setClearButtonEnabled(True)

        self.viewLayout.addWidget(self.titleLabel)
        self.viewLayout.addWidget(self.lineEdit)
        if hint:
            self.hintLabel = CaptionLabel(hint, self)
            self.hintLabel.setTextColor(*TEXT_SECONDARY)
            self.viewLayout.addWidget(self.hintLabel)

        self.yesButton.setText('确定')
        self.cancelButton.setText('取消')
        self.widget.setMinimumWidth(420)
        self.lineEdit.setFocus()
        self.lineEdit.selectAll()

    def validate(self) -> bool:
        text = self.lineEdit.text().strip()
        return bool(text) and '/' not in text and '\\' not in text

    def value(self) -> str:
        return self.lineEdit.text().strip()


_FILE_ICONS = {
    '.3mf': FIF.PRINT,
    '.gcode': FIF.PRINT,
    '.gco': FIF.PRINT,
    '.png': FIF.PHOTO,
    '.jpg': FIF.PHOTO,
    '.jpeg': FIF.PHOTO,
    '.bmp': FIF.PHOTO,
    '.gif': FIF.PHOTO,
    '.webp': FIF.PHOTO,
    '.mp4': FIF.VIDEO,
    '.avi': FIF.VIDEO,
    '.mov': FIF.VIDEO,
    '.zip': FIF.ZIP_FOLDER,
    '.7z': FIF.ZIP_FOLDER,
    '.rar': FIF.ZIP_FOLDER,
    '.json': FIF.DOCUMENT,
    '.txt': FIF.DOCUMENT,
    '.log': FIF.DOCUMENT,
    '.cfg': FIF.DOCUMENT,
    '.ini': FIF.DOCUMENT,
    '.xml': FIF.DOCUMENT,
}


def file_icon(name: str, is_dir: bool = False):
    if is_dir:
        return FIF.FOLDER.qicon()
    _, ext = os.path.splitext(name.lower())
    return _FILE_ICONS.get(ext, FIF.DOCUMENT).qicon()


def install_tooltip(widget: QWidget, text: str) -> None:
    """qfluentwidgets 的 tooltip 需要显式安装过滤器才会带延迟显示。"""
    from qfluentwidgets import ToolTipFilter

    widget.setToolTip(text)
    widget.installEventFilter(ToolTipFilter(widget, showDelay=400))


class Placeholder(QWidget):
    """空状态占位：大图标 + 一行说明。"""

    def __init__(self, icon, title: str, hint: str = '', parent: QWidget | None = None):
        super().__init__(parent)
        from qfluentwidgets import IconWidget

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(10)
        layout.addStretch(1)

        self.iconWidget = IconWidget(icon, self)
        self.iconWidget.setFixedSize(42, 42)
        layout.addWidget(self.iconWidget, 0, Qt.AlignmentFlag.AlignHCenter)

        self.titleLabel = BodyLabel(title, self)
        self.titleLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.titleLabel)

        self.hintLabel = CaptionLabel(hint, self)
        self.hintLabel.setTextColor(*TEXT_SECONDARY)
        self.hintLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hintLabel.setWordWrap(True)
        layout.addWidget(self.hintLabel)
        layout.addStretch(1)

    def set_text(self, title: str, hint: str = '') -> None:
        self.titleLabel.setText(title)
        self.hintLabel.setText(hint)
