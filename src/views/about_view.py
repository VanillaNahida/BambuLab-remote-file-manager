"""关于页。"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    SimpleCardWidget,
    StrongBodyLabel,
    TitleLabel,
)

from src import __app_name__, __version__
from src.app.icon import app_pixmap
from src.app.theme import TEXT_SECONDARY

_FEATURES = [
    ('上传 / 下载', '支持单文件与整个文件夹递归传输，队列带进度、速率与取消'),
    ('双栏浏览', '左侧本机、右侧打印机存储，支持把文件直接拖到打印机面板'),
    ('远程管理', '新建文件夹、重命名、递归删除，路径栏可直接跳转'),
    ('状态监控', 'MQTT 实时读取打印进度、喷嘴与热床温度、层数、告警'),
]

_PREREQUISITES = [
    '打印机与电脑处于同一局域网',
    '需打印机已开启「局域网模式」，并在屏幕上查看 8 位访问码',
    '具体开启教程请查阅官方 Wiki'
]


class AboutView(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('aboutView')
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)

        column = QVBoxLayout()
        column.setSpacing(10)
        column.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        icon_label = QLabel(self)
        icon_label.setPixmap(app_pixmap(88))
        icon_label.setFixedSize(88, 88)
        icon_label.setScaledContents(True)
        column.addWidget(icon_label, 0, Qt.AlignmentFlag.AlignHCenter)

        title = TitleLabel(__app_name__, self)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(title)

        version = CaptionLabel(f'版本 {__version__} · 局域网 FTP 文件管理工具', self)
        version.setTextColor(*TEXT_SECONDARY)
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(version)
        column.addSpacing(8)

        description = BodyLabel(
            '面向拓竹 3D 打印机的局域网文件管理器：填上 IP 和访问码，就能像本地文件夹一样\n'
            '浏览管理打印机存储，快速上传文件、批量下载视频与日志。',
            self,
        )
        description.setAlignment(Qt.AlignmentFlag.AlignCenter)
        description.setWordWrap(True)
        column.addWidget(description)
        column.addSpacing(12)

        features = SimpleCardWidget(self)
        features.setFixedWidth(620)
        feature_layout = QVBoxLayout(features)
        feature_layout.setContentsMargins(20, 16, 20, 16)
        feature_layout.setSpacing(10)
        feature_layout.addWidget(StrongBodyLabel('主要功能', features))
        for name, detail in _FEATURES:
            row = BodyLabel(f'· {name}：{detail}', features)
            row.setWordWrap(True)
            feature_layout.addWidget(row)
        column.addWidget(features, 0, Qt.AlignmentFlag.AlignHCenter)

        prereq = SimpleCardWidget(self)
        prereq.setFixedWidth(620)
        prereq_layout = QVBoxLayout(prereq)
        prereq_layout.setContentsMargins(20, 16, 20, 16)
        prereq_layout.setSpacing(8)
        prereq_layout.addWidget(StrongBodyLabel('使用前提', prereq))
        for item in _PREREQUISITES:
            label = CaptionLabel(f'· {item}', prereq)
            label.setTextColor('#6A6A6A', '#B0B0B0')
            label.setWordWrap(True)
            prereq_layout.addWidget(label)
        column.addWidget(prereq, 0, Qt.AlignmentFlag.AlignHCenter)

        column.addSpacing(10)
        footer = CaptionLabel(
            '非官方工具，与 Bambu Lab 无关 · GPL v3 License\n'
            '协议参考 OpenBambuAPI 社区逆向成果，仅用于自己设备的局域网访问。',
            self,
        )
        footer.setTextColor(*TEXT_SECONDARY)
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(footer)

        outer.addStretch(1)
        outer.addLayout(column)
        outer.addStretch(1)
