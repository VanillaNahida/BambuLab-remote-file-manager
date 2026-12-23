"""自动搜索局域网打印机的对话框。"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QAbstractItemView, QHBoxLayout, QHeaderView, QTableWidgetItem, QWidget
from qfluentwidgets import (
    CaptionLabel,
    MessageBoxBase,
    SubtitleLabel,
    TableWidget,
    TransparentPushButton,
)
from qfluentwidgets import (
    FluentIcon as FIF,
)

from src.app.theme import TEXT_SECONDARY, apply_table_header_style
from src.core.discovery import DiscoveryThread
from src.utils.logger import get_logger

logger = get_logger('ui.discovery')


class DiscoveryDialog(MessageBoxBase):
    """实时显示已识别的打印机。"""

    HEADERS = ['打印机地址', '序列号']

    def __init__(self, parent: QWidget | None = None, preferred_host: str = ''):
        super().__init__(parent)
        self._preferred_host = preferred_host
        self._printers: dict[str, dict] = {}
        self._thread: DiscoveryThread | None = None
        self._build_ui()
        self._start_scan()

    # ------------------------------------------------------------------ 构建

    def _build_ui(self) -> None:
        self.titleLabel = SubtitleLabel('发现局域网打印机', self)
        self.viewLayout.addWidget(self.titleLabel)

        hint = CaptionLabel('通过局域网 FTPS 端口（990）查找打印机。发现后可直接双击使用。', self)
        hint.setTextColor(*TEXT_SECONDARY)
        hint.setWordWrap(True)
        self.viewLayout.addWidget(hint)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.statusLabel = CaptionLabel('正在搜索…', self)
        status_row.addWidget(self.statusLabel, 1)
        self.btn_rescan = TransparentPushButton(FIF.SYNC, '重新搜索', self)
        self.btn_rescan.clicked.connect(self._start_scan)
        status_row.addWidget(self.btn_rescan)
        self.viewLayout.addLayout(status_row)

        self.table = TableWidget(self)
        self.table.setColumnCount(len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.verticalHeader().setVisible(False)
        self.table.setBorderVisible(False)
        self.table.setBorderRadius(6)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        apply_table_header_style(header)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.doubleClicked.connect(self._on_double_clicked)
        self.viewLayout.addWidget(self.table, 1)

        self.yesButton.setText('使用选中')
        self.yesButton.setEnabled(False)
        self.cancelButton.setText('取消')
        self.widget.setMinimumSize(680, 440)

    # ------------------------------------------------------------------ 搜索

    def _start_scan(self) -> None:
        if self._thread is not None and self._thread.isRunning():
            self._thread.cancel()
            self._thread.wait(1500)

        self._printers.clear()
        self.table.setRowCount(0)
        self.yesButton.setEnabled(False)
        self.statusLabel.setText('正在搜索…')
        self.btn_rescan.setEnabled(False)

        thread = DiscoveryThread(preferred_host=self._preferred_host, parent=self)
        thread.found.connect(self._on_found)
        thread.progress.connect(self.statusLabel.setText)
        thread.completed.connect(self._on_completed)
        thread.finished.connect(thread.deleteLater)
        self._thread = thread
        thread.start()

    def _on_found(self, data: dict) -> None:
        host = data.get('host') or ''
        if not host:
            return
        self._printers[host] = data
        self._refresh_table()
        self.statusLabel.setText(f'已发现 {len(self._printers)} 台，继续搜索…')

    def _on_completed(self, result: dict) -> None:
        if result:
            self._printers = dict(result)
            self._refresh_table()
            self.statusLabel.setText(f'共发现 {len(self._printers)} 台打印机，选中后点击「使用选中」')
        else:
            self.statusLabel.setText('没有发现打印机：请确认与打印机在同一网段，且已开启局域网模式')
        self.btn_rescan.setEnabled(True)
        self._thread = None

    def _refresh_table(self) -> None:
        current_host = ''
        row = self.table.currentRow()
        if row >= 0 and self.table.item(row, 0) is not None:
            current_host = self.table.item(row, 0).text()

        rows = list(self._printers.values())
        self.table.setRowCount(len(rows))
        for index, data in enumerate(rows):
            values = [data['host'], data['serial']]
            for column, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, data.get('host'))
                self.table.setItem(index, column, item)
            if data.get('host') == current_host:
                self.table.selectRow(index)

    # ------------------------------------------------------------------ 选择

    def _on_selection_changed(self) -> None:
        self.yesButton.setEnabled(self.selected_printer() is not None)

    def _on_double_clicked(self) -> None:
        if self.selected_printer() is not None:
            self.accept()

    def selected_printer(self) -> dict | None:
        row = self.table.currentRow()
        if row < 0 or self.table.item(row, 0) is None:
            return None
        host = self.table.item(row, 0).text()
        return self._printers.get(host)

    def validate(self) -> bool:
        return self.selected_printer() is not None

    # ------------------------------------------------------------------ 生命周期

    def done(self, result: int) -> None:
        if self._thread is not None and self._thread.isRunning():
            self._thread.cancel()
            self._thread.wait(2000)
        self._thread = None
        super().done(result)
