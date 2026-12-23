"""运行日志页。"""

from __future__ import annotations

import html
import os
from collections import deque
from datetime import datetime
from pathlib import Path

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget
from qfluentwidgets import (
    CaptionLabel,
    InfoBar,
    PushButton,
    SubtitleLabel,
    TransparentPushButton,
    isDarkTheme,
    qconfig,
)
from qfluentwidgets import (
    FluentIcon as FIF,
)

from src.app.theme import TEXT_SECONDARY
from src.utils.helpers import open_in_explorer
from src.utils.logger import bus, log_dir, log_file, mask_serials
from src.widgets.common import SerialEye

# 浅色 / 深色主题下各用一套可读的颜色
_LEVEL_COLORS_LIGHT = {
    'DEBUG': '#8A8A8A',
    'INFO': '#3A3A3A',
    'WARNING': '#B26A00',
    'ERROR': '#C42B1C',
    'CRITICAL': '#C42B1C',
}
_LEVEL_COLORS_DARK = {
    'DEBUG': '#9A9A9A',
    'INFO': '#D8D8D8',
    'WARNING': '#F0B90B',
    'ERROR': '#FF6B6B',
    'CRITICAL': '#FF6B6B',
}


class LogView(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('logView')
        self._records: list[tuple[str, str]] = []
        self._build_ui()
        bus.message.connect(self._append)
        qconfig.themeChanged.connect(self._on_theme_changed)
        self._load_history()

    # ------------------------------------------------------------------ 构建

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 20)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(SubtitleLabel('运行日志', self))
        self.eye = SerialEye(self)
        self.eye.toggled.connect(self._redraw)
        header.addWidget(self.eye)
        path_label = CaptionLabel('序列号已隐藏', self)
        self.eye.toggled.connect(lambda visible: path_label.setText('序列号已显示' if visible else '序列号已隐藏'))
        path_label.setTextColor(*TEXT_SECONDARY)
        header.addWidget(path_label)
        header.addStretch(1)
        self.btn_open = TransparentPushButton(FIF.FOLDER, '打开日志目录', self)
        self.btn_open.clicked.connect(self._open_dir)
        self.btn_open.setToolTip(str(log_dir()))
        header.addWidget(self.btn_open)
        self.btn_export = PushButton(FIF.SAVE_AS, '导出日志', self)
        self.btn_export.setToolTip('导出当前页面的日志，默认隐藏序列号')
        self.btn_export.clicked.connect(self._export)
        header.addWidget(self.btn_export)
        self.btn_clear = PushButton(FIF.BROOM, '清空', self)
        self.btn_clear.clicked.connect(self._clear)
        header.addWidget(self.btn_clear)
        layout.addLayout(header)

        self.editor = QPlainTextEdit(self)
        self.editor.setReadOnly(True)
        self.editor.setMaximumBlockCount(4000)
        self.editor.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        font = QFont('Consolas')
        font.setPixelSize(12)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.editor.setFont(font)
        layout.addWidget(self.editor, 1)
        self._apply_editor_style()

    def _apply_editor_style(self) -> None:
        border = 'rgba(255, 255, 255, 0.08)' if isDarkTheme() else 'rgba(0, 0, 0, 0.06)'
        self.editor.setStyleSheet(
            f'QPlainTextEdit{{background: transparent; border: 1px solid {border}; border-radius: 8px; padding: 8px;}}'
        )

    # ------------------------------------------------------------------ 内容

    def _load_history(self) -> None:
        """启动时把日志文件尾部读进来，避免页面空白。"""
        path = log_file()
        try:
            if not path.exists():
                return
            with open(path, encoding='utf-8', errors='ignore') as handle:
                lines = deque(handle, maxlen=200)
        except OSError:
            return
        for line in lines:
            text = line.rstrip('\n')
            if not text:
                continue
            level = 'INFO'
            for candidate in ('ERROR', 'WARNING', 'DEBUG'):
                if f' {candidate} ' in text:
                    level = candidate
                    break
            self._append(level, text)

    def _append(self, level: str, text: str) -> None:
        self._records.append((level, text))
        if len(self._records) > 1200:
            del self._records[:200]
            self._redraw()
            return
        self._append_html(level, text)

    def _append_html(self, level: str, text: str) -> None:
        colors = _LEVEL_COLORS_DARK if isDarkTheme() else _LEVEL_COLORS_LIGHT
        color = colors.get(level, colors['INFO'])
        bar = self.editor.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 4
        if not self.eye.isChecked():
            text = mask_serials(text)
        self.editor.appendHtml(f'<span style="color:{color};white-space:pre-wrap">{html.escape(text)}</span>')
        if at_bottom:
            bar.setValue(bar.maximum())

    def _on_theme_changed(self) -> None:
        """主题切换后按新配色重绘已有日志，否则深色下会变成黑字黑底。"""
        self._apply_editor_style()
        self._redraw()

    def _redraw(self) -> None:
        self.editor.clear()
        for level, text in self._records:
            self._append_html(level, text)
        bar = self.editor.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _export(self) -> None:
        raw = '原始日志（包含序列号） (*.log)'
        # Windows 的 strftime 可能使用不支持中文的区域编码。
        timestamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        name = f'打印机日志-{timestamp}.log'
        dialog = QFileDialog(self, '导出当前日志')
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setDefaultSuffix('log')
        dialog.setNameFilters(['脱敏日志 (*.log)', raw])
        dialog.selectFile(name)
        if not dialog.exec():
            return
        target = Path(dialog.selectedFiles()[0])
        selected = dialog.selectedNameFilter()
        content = '\n'.join(text for _, text in self._records)
        if selected != raw:
            content = mask_serials(content)
        try:
            if target.resolve() == log_file().resolve():
                raise OSError('请另选文件，不能覆盖正在写入的日志。')
            target.write_text(content, encoding='utf-8')
        except OSError as exc:
            InfoBar.error('导出失败', str(exc), parent=self.window())
            return
        InfoBar.success('日志已导出', target.name, parent=self.window())

    def _clear(self) -> None:
        self._records.clear()
        self.editor.clear()

    def _open_dir(self) -> None:
        path = str(log_dir())
        os.makedirs(path, exist_ok=True)
        open_in_explorer(path)
