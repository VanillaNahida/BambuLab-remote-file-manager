"""传输队列面板：进度、速率、取消。"""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    IconWidget,
    ProgressBar,
    SimpleCardWidget,
    TransparentPushButton,
    TransparentToolButton,
)
from qfluentwidgets import (
    FluentIcon as FIF,
)

from src.app.theme import TEXT_SECONDARY
from src.core.transfer import TransferManager
from src.utils.helpers import elide_text, human_size, human_speed
from src.widgets.common import ElidedLabel, install_tooltip

_KIND_ICONS = {'upload': FIF.UP, 'download': FIF.DOWN, 'delete': FIF.DELETE}
_BAR_COLORS = {
    'running': '#00AE42',
    'done': '#12B76A',
    'failed': '#F04438',
    'cancelled': '#8A8A8A',
    'queued': '#C8C8C8',
}


def _percent(snapshot: dict) -> int:
    total = snapshot.get('total') or 0
    done = snapshot.get('done') or 0
    if total <= 0:
        return 100 if snapshot.get('status') == 'done' else 0
    return max(0, min(100, int(done * 100 / total)))


def _meta_text(snapshot: dict) -> str:
    status = snapshot.get('status')
    items_total = snapshot.get('items_total') or 0
    items_done = snapshot.get('items_done') or 0
    if status == 'failed':
        return f'失败：{elide_text(str(snapshot.get("error") or "未知错误"), 46)}'
    if status == 'cancelled':
        return '已取消'
    if status == 'queued':
        return '排队中'
    if status == 'done':
        parts = ['已完成']
        if snapshot.get('kind') == 'delete':
            parts.append('已移除')
        elif snapshot.get('total'):
            parts.append(human_size(snapshot['total']))
        if snapshot.get('kind') != 'delete' and items_total > 1:
            parts.append(f'{items_total} 个文件')
        return ' · '.join(parts)

    done = human_size(snapshot.get('done'))
    if snapshot.get('kind') == 'delete':
        return '清理中…'
    if snapshot.get('total'):
        progress = f'{done} / {human_size(snapshot["total"])}'
    else:
        progress = f'{done} / …'
    if items_total > 1:
        progress = f'{items_done}/{items_total} 个文件 · {progress}'
    speed = human_speed(snapshot.get('speed'))
    return f'{progress} · {speed}' if speed != '—' else progress


class TransferItemWidget(QWidget):
    cancelClicked = pyqtSignal(int)

    def __init__(self, snapshot: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self._id = snapshot['id']
        self._build_ui()
        self.update_snapshot(snapshot)

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 6, 4, 6)
        layout.setSpacing(10)

        self.iconWidget = IconWidget(FIF.UP, self)
        self.iconWidget.setFixedSize(16, 16)
        layout.addWidget(self.iconWidget, 0, Qt.AlignmentFlag.AlignTop)

        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.titleLabel = ElidedLabel('', self)
        top.addWidget(self.titleLabel, 1)
        self.metaLabel = CaptionLabel('', self)
        self.metaLabel.setTextColor(*TEXT_SECONDARY)
        top.addWidget(self.metaLabel, 0, Qt.AlignmentFlag.AlignRight)

        self.cancelButton = TransparentToolButton(FIF.CLOSE, self)
        self.cancelButton.setFixedSize(20, 20)
        install_tooltip(self.cancelButton, '取消任务')
        self.cancelButton.clicked.connect(lambda: self.cancelClicked.emit(self._id))
        top.addWidget(self.cancelButton, 0, Qt.AlignmentFlag.AlignRight)
        body.addLayout(top)

        self.bar = ProgressBar(self)
        self.bar.setFixedHeight(4)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        body.addWidget(self.bar)

        layout.addLayout(body, 1)

    def update_snapshot(self, snapshot: dict) -> None:
        icon = _KIND_ICONS.get(snapshot.get('kind'), FIF.DOCUMENT)
        self.iconWidget.setIcon(icon)
        self.titleLabel.setText(snapshot.get('title') or '')
        self.metaLabel.setText(_meta_text(snapshot))

        color = QColor(_BAR_COLORS.get(snapshot.get('status'), '#00AE42'))
        self.bar.setCustomBarColor(color, color)
        self.bar.setValue(_percent(snapshot))

        active = snapshot.get('status') in ('queued', 'running')
        self.cancelButton.setVisible(active)
        if snapshot.get('status') == 'failed' and snapshot.get('error'):
            self.setToolTip(snapshot['error'])


class TransferPanel(SimpleCardWidget):
    """底部：传输队列列表，可折叠。"""

    def __init__(self, manager: TransferManager, parent: QWidget | None = None):
        super().__init__(parent)
        self.manager = manager
        self._collapsed = False
        self._items: dict[int, TransferItemWidget] = {}
        self._build_ui()

        manager.taskAdded.connect(self._on_task_added)
        manager.taskUpdated.connect(self._on_task_updated)
        manager.tasksRemoved.connect(self._on_tasks_removed)
        manager.queueLengthChanged.connect(self._on_queue_length)

    # ------------------------------------------------------------------ 构建

    def _build_ui(self) -> None:
        self.setObjectName('transferPanel')
        self.setMinimumHeight(132)
        self.setMaximumHeight(236)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(6)
        icon = IconWidget(FIF.SEND, self)
        icon.setFixedSize(16, 16)
        header.addWidget(icon)
        header.addWidget(BodyLabel('传输队列', self))
        self.countLabel = CaptionLabel('暂无任务', self)
        self.countLabel.setTextColor(*TEXT_SECONDARY)
        header.addWidget(self.countLabel)
        header.addStretch(1)

        self.btn_clear = TransparentPushButton('清空已完成', self)
        self.btn_clear.clicked.connect(self.manager.clear_finished)
        header.addWidget(self.btn_clear)

        self.btn_toggle = TransparentToolButton(FIF.CHEVRON_DOWN_MED, self)
        self.btn_toggle.setFixedSize(24, 24)
        install_tooltip(self.btn_toggle, '收起 / 展开')
        self.btn_toggle.clicked.connect(self._toggle_collapse)
        header.addWidget(self.btn_toggle)
        layout.addLayout(header)

        self.scroll = QScrollArea(self)
        self.scroll.setObjectName('transferScroll')
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(
            'QScrollArea#transferScroll{background: transparent; border: none;}'
            'QScrollArea#transferScroll > QWidget > QWidget{background: transparent;}'
        )

        self.container = QWidget()
        self.listLayout = QVBoxLayout(self.container)
        self.listLayout.setContentsMargins(0, 0, 0, 0)
        self.listLayout.setSpacing(0)
        self.listLayout.addStretch(1)
        self.scroll.setWidget(self.container)
        layout.addWidget(self.scroll, 1)

        self.emptyLabel = CaptionLabel('上传或下载的文件会显示在这里', self)
        self.emptyLabel.setTextColor(*TEXT_SECONDARY)
        self.emptyLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.emptyLabel, 1)
        self.scroll.setVisible(False)

    # ------------------------------------------------------------------ 列表维护

    def _on_task_added(self, snapshot: dict) -> None:
        widget = TransferItemWidget(snapshot, self.container)
        widget.cancelClicked.connect(self.manager.cancel)
        self.listLayout.insertWidget(self.listLayout.count() - 1, widget)
        self._items[snapshot['id']] = widget
        self._refresh_empty()
        self._refresh_count()

    def _on_task_updated(self, snapshot: dict) -> None:
        widget = self._items.get(snapshot['id'])
        if widget is not None:
            widget.update_snapshot(snapshot)

    def _on_tasks_removed(self, ids: list) -> None:
        for task_id in ids:
            widget = self._items.pop(task_id, None)
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._refresh_empty()
        self._refresh_count()

    def _refresh_empty(self) -> None:
        has_items = bool(self._items)
        self.scroll.setVisible(has_items and not self._collapsed)
        self.emptyLabel.setVisible(not has_items and not self._collapsed)

    def _on_queue_length(self, pending: int) -> None:
        self._refresh_count()

    def _refresh_count(self) -> None:
        pending = self.manager.pending_count()
        total = len(self._items)
        if pending:
            self.countLabel.setText(f'{pending} 个进行中 · 共 {total} 个')
        elif total:
            self.countLabel.setText(f'共 {total} 个任务')
        else:
            self.countLabel.setText('暂无任务')

    def _toggle_collapse(self) -> None:
        self._collapsed = not self._collapsed
        self._refresh_empty()
        padding = 2 if self._collapsed else 8
        self.layout().setContentsMargins(12, padding, 12, padding)
        if self._collapsed:
            self.setFixedHeight(self.layout().sizeHint().height())
        else:
            self.setMaximumHeight(236)
            self.setMinimumHeight(132)
        self.btn_toggle.setIcon(FIF.CHEVRON_RIGHT_MED if self._collapsed else FIF.CHEVRON_DOWN_MED)
        self.updateGeometry()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(600, self.layout().sizeHint().height() if self._collapsed else 180)
