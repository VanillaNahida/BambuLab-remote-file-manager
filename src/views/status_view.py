"""打印机状态页：MQTT 实时数据展示。"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    IconWidget,
    ProgressBar,
    PushButton,
    SimpleCardWidget,
    StrongBodyLabel,
    SubtitleLabel,
)
from qfluentwidgets import (
    FluentIcon as FIF,
)

from src.app.theme import TEXT_SECONDARY
from src.core.printer import PrinterMonitor
from src.widgets.common import ElidedLabel, StatusPill

_STATE_TONES = {
    'IDLE': 'idle',
    'RUNNING': 'ok',
    'PAUSE': 'warn',
    'FINISH': 'busy',
    'FAILED': 'err',
    'PREPARE': 'busy',
    'SLICING': 'busy',
}


def _format_remaining(minutes: int) -> str:
    if not minutes:
        return '—'
    hours, mins = divmod(int(minutes), 60)
    if hours and mins:
        return f'{hours} 小时 {mins} 分'
    if hours:
        return f'{hours} 小时'
    return f'{mins} 分钟'


class MetricTile(SimpleCardWidget):
    """单个指标卡：标题 + 大号读数 + 说明。"""

    def __init__(self, title: str, bar_max: int = 0, bar_color: str = '#00AE42', parent: QWidget | None = None):
        super().__init__(parent)
        self._bar_max = bar_max
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(4)

        self.titleLabel = CaptionLabel(title, self)
        self.titleLabel.setTextColor(*TEXT_SECONDARY)
        layout.addWidget(self.titleLabel)

        self.valueLabel = QLabel('—', self)
        font = QFont(self.font())
        font.setPixelSize(26)
        font.setBold(True)
        self.valueLabel.setFont(font)
        layout.addWidget(self.valueLabel)

        self.subLabel = CaptionLabel('—', self)
        self.subLabel.setTextColor(*TEXT_SECONDARY)
        layout.addWidget(self.subLabel)

        self.bar = None
        if bar_max:
            self.bar = ProgressBar(self)
            self.bar.setFixedHeight(4)
            self.bar.setRange(0, bar_max)
            self.bar.setValue(0)
            self.bar.setCustomBarColor(QColor(bar_color), QColor(bar_color))
            layout.addWidget(self.bar)
        layout.addStretch(1)

    def set_value(self, value: str, sub: str = '', percent: int | None = None) -> None:
        self.valueLabel.setText(value)
        self.subLabel.setText(sub)
        if self.bar is not None and percent is not None:
            self.bar.setValue(max(0, min(self._bar_max, percent)))


class StatusView(QWidget):
    def __init__(self, monitor: PrinterMonitor, retry_callback=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('statusView')
        self.monitor = monitor
        self._retry_callback = retry_callback
        self._has_data = False
        self._build_ui()

        monitor.stateChanged.connect(self.update_state)
        monitor.statusChanged.connect(self.update_channel_status)

    # ------------------------------------------------------------------ 构建

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 20)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.addWidget(SubtitleLabel('打印机状态', self))
        header.addSpacing(8)
        channel_hint = CaptionLabel('数据经 MQTT 从打印机实时推送', self)
        channel_hint.setTextColor(*TEXT_SECONDARY)
        header.addWidget(channel_hint)
        header.addStretch(1)
        self.btn_refresh = PushButton(FIF.SYNC, '刷新', self)
        self.btn_refresh.clicked.connect(self._refresh)
        header.addWidget(self.btn_refresh)
        layout.addLayout(header)

        self.stack = QStackedWidget(self)
        self.stack.addWidget(self._build_placeholder_page())
        self.stack.addWidget(self._build_content_page())
        layout.addWidget(self.stack, 1)
        self.stack.setCurrentIndex(0)

    def _build_placeholder_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addStretch(1)

        self.emptyIcon = IconWidget(FIF.IOT, page)
        self.emptyIcon.setFixedSize(48, 48)
        layout.addWidget(self.emptyIcon, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(4)

        self.emptyTitle = BodyLabel('暂无打印机数据', page)
        empty_font = QFont(self.font())
        empty_font.setPixelSize(15)
        empty_font.setBold(True)
        self.emptyTitle.setFont(empty_font)
        layout.addWidget(self.emptyTitle, 0, Qt.AlignmentFlag.AlignHCenter)

        self.emptyHint = CaptionLabel('先在「文件管理」页连接打印机，状态会自动出现', page)
        self.emptyHint.setTextColor(*TEXT_SECONDARY)
        self.emptyHint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.emptyHint.setFixedWidth(520)
        self.emptyHint.setWordWrap(True)
        layout.addWidget(self.emptyHint, 0, Qt.AlignmentFlag.AlignHCenter)

        layout.addSpacing(14)
        self.btn_retry = PushButton(FIF.SYNC, '重新连接状态通道', page)
        self.btn_retry.setFixedWidth(180)
        self.btn_retry.clicked.connect(self._retry)
        layout.addWidget(self.btn_retry, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)
        return page

    def _build_content_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        # 当前任务
        self.jobCard = SimpleCardWidget(page)
        job_layout = QVBoxLayout(self.jobCard)
        job_layout.setContentsMargins(16, 12, 16, 14)
        job_layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        icon = IconWidget(FIF.PRINT, self.jobCard)
        icon.setFixedSize(16, 16)
        top.addWidget(icon)
        self.jobLabel = ElidedLabel('等待任务', self.jobCard)
        job_font = QFont(self.font())
        job_font.setPixelSize(15)
        job_font.setBold(True)
        self.jobLabel.setFont(job_font)
        top.addWidget(self.jobLabel, 1)
        self.statePill = StatusPill('未知', 'idle', self.jobCard)
        top.addWidget(self.statePill)
        job_layout.addLayout(top)

        progress_row = QHBoxLayout()
        progress_row.setSpacing(10)
        self.progressBar = ProgressBar(self.jobCard)
        self.progressBar.setFixedHeight(6)
        self.progressBar.setRange(0, 100)
        self.progressBar.setValue(0)
        progress_row.addWidget(self.progressBar, 1)
        self.percentLabel = BodyLabel('0%', self.jobCard)
        self.percentLabel.setFixedWidth(46)
        self.percentLabel.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        progress_row.addWidget(self.percentLabel)
        job_layout.addLayout(progress_row)

        stats = QHBoxLayout()
        stats.setSpacing(26)
        self.remainingValue = self._add_inline_stat(stats, '剩余时间')
        self.layerValue = self._add_inline_stat(stats, '当前层')
        self.stageValue = self._add_inline_stat(stats, '阶段')
        stats.addStretch(1)
        job_layout.addLayout(stats)
        layout.addWidget(self.jobCard)

        # 温度
        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        self.nozzleTile = MetricTile('喷嘴温度', bar_max=300, bar_color='#F2994A', parent=page)
        self.bedTile = MetricTile('热床温度', bar_max=120, bar_color='#2E90FA', parent=page)
        self.speedTile = MetricTile('告警', parent=page)
        tiles.addWidget(self.nozzleTile, 1)
        tiles.addWidget(self.bedTile, 1)
        tiles.addWidget(self.speedTile, 1)
        layout.addLayout(tiles)

        # 设备信息
        device_card = SimpleCardWidget(page)
        device_layout = QVBoxLayout(device_card)
        device_layout.setContentsMargins(16, 12, 16, 14)
        device_layout.setSpacing(8)
        device_layout.addWidget(StrongBodyLabel('设备信息', device_card))

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)
        self.serialValue = self._add_grid_row(grid, 0, '序列号')
        self.addressValue = self._add_grid_row(grid, 1, '打印机地址')
        self.wifiValue = self._add_grid_row(grid, 2, 'WiFi 信号')
        self.channelValue = self._add_grid_row(grid, 3, '状态通道')
        device_layout.addLayout(grid)
        layout.addWidget(device_card)

        footer = CaptionLabel(
            '数据来自打印机 MQTT 的 push_status 上报；A1 / P1 只推送变化字段，界面会自动与上一份状态合并。',
            page,
        )
        footer.setTextColor(*TEXT_SECONDARY)
        footer.setWordWrap(True)
        layout.addWidget(footer)
        layout.addStretch(1)
        return page

    def _add_inline_stat(self, layout: QHBoxLayout, title: str) -> QLabel:
        caption = CaptionLabel(title, self)
        caption.setTextColor(*TEXT_SECONDARY)
        value = BodyLabel('—', self)
        layout.addWidget(caption)
        layout.addWidget(value)
        return value

    def _add_grid_row(self, grid: QGridLayout, row: int, title: str) -> ElidedLabel:
        caption = CaptionLabel(title, self)
        caption.setTextColor(*TEXT_SECONDARY)
        caption.setFixedWidth(76)
        value = ElidedLabel('—', self)
        grid.addWidget(caption, row, 0)
        grid.addWidget(value, row, 1)
        grid.setColumnStretch(1, 1)
        return value

    # ------------------------------------------------------------------ 数据更新

    def update_state(self, state: dict) -> None:
        if not state:
            return
        self._has_data = True
        self.stack.setCurrentIndex(1)

        job = state.get('job') or '等待任务'
        self.jobLabel.setText(job)
        gcode_state = state.get('gcode_state', 'UNKNOWN')
        self.statePill.set_status(state.get('state_text') or gcode_state, _STATE_TONES.get(gcode_state, 'idle'))

        progress = int(state.get('progress') or 0)
        self.progressBar.setValue(progress)
        self.percentLabel.setText(f'{progress}%')

        self.remainingValue.setText(_format_remaining(state.get('remaining') or 0))
        layers = state.get('layers') or 0
        layer = state.get('layer') or 0
        self.layerValue.setText(f'{layer} / {layers}' if layers else '—')
        self.stageValue.setText(state.get('stage_text') or '—')

        nozzle = state.get('nozzle') or 0
        nozzle_target = state.get('nozzle_target') or 0
        self.nozzleTile.set_value(
            f'{nozzle:.0f}°C',
            f'目标 {nozzle_target:.0f}°C' if nozzle_target else '未加热',
            percent=int(nozzle) if nozzle_target else 0,
        )
        bed = state.get('bed') or 0
        bed_target = state.get('bed_target') or 0
        self.bedTile.set_value(
            f'{bed:.0f}°C',
            f'目标 {bed_target:.0f}°C' if bed_target else '未加热',
            percent=int(bed) if bed_target else 0,
        )

        hms_count = int(state.get('hms_count') or 0)
        error_code = int(state.get('error_code') or 0)
        if error_code or hms_count:
            parts = []
            if error_code:
                parts.append(f'错误码 {error_code}')
            if hms_count:
                parts.append(f'HMS {hms_count} 条')
            self.speedTile.set_value('有告警', ' · '.join(parts))
        else:
            self.speedTile.set_value('正常', '无错误码 / HMS')

        self.wifiValue.setText(state.get('wifi') or '—')

    def update_channel_status(self, status: str, message: str) -> None:
        self.channelValue.setText(message)
        if status == 'unavailable':
            self._show_unavailable(message)
        elif status == 'offline' and not self._has_data:
            self._show_unavailable(message)
        elif status == 'online':
            self.btn_retry.setEnabled(True)

    def set_printer_info(self, address: str, serial: str) -> None:
        self.addressValue.setText(address or '—')
        self.serialValue.setText(serial or '—')

    def reset(self) -> None:
        self._has_data = False
        self.stack.setCurrentIndex(0)

    def _show_unavailable(self, reason: str) -> None:
        if self._has_data:
            return
        self.emptyTitle.setText('状态通道不可用')
        self.emptyHint.setText(reason)
        self.stack.setCurrentIndex(0)

    # ------------------------------------------------------------------ 按钮

    def _refresh(self) -> None:
        self.monitor.refresh()

    def _retry(self) -> None:
        if self._retry_callback:
            self._retry_callback()
        else:
            self.monitor.refresh()
