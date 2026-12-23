"""设置页。"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFileDialog, QFrame, QVBoxLayout, QWidget
from qfluentwidgets import (
    ComboBoxSettingCard,
    InfoBar,
    InfoBarPosition,
    PushSettingCard,
    ScrollArea,
    SettingCardGroup,
    SubtitleLabel,
    SwitchSettingCard,
    Theme,
)
from qfluentwidgets import (
    FluentIcon as FIF,
)

from src.app.config import cfg, save_config
from src.app.theme import apply_theme


class ThemeSettingCard(ComboBoxSettingCard):
    def _onCurrentIndexChanged(self, index: int) -> None:
        # setTheme 先更新实际配色，再刷新样式。标题栏同步下拉框时无需再次应用。
        mode = self.comboBox.itemData(index)
        if isinstance(mode, Theme) and mode != cfg.get(cfg.themeMode):
            apply_theme(mode)


class SettingView(QWidget):
    def __init__(self, on_mqtt_toggle=None, on_view_mode_changed=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName('settingView')
        self._on_mqtt_toggle = on_mqtt_toggle
        self._on_view_mode_changed = on_view_mode_changed
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 18, 24, 16)
        outer.setSpacing(10)
        outer.addWidget(SubtitleLabel('设置', self))

        scroll = ScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 12, 12)
        layout.setSpacing(14)

        # 外观
        appearance = SettingCardGroup('外观', container)
        self.themeCard = ThemeSettingCard(
            cfg.themeMode,
            FIF.PALETTE,
            '主题',
            '切换后立即生效',
            texts=['浅色', '深色', '跟随系统'],
            parent=appearance,
        )
        appearance.addSettingCard(self.themeCard)

        self.paneCard = ComboBoxSettingCard(
            cfg.paneMode,
            FIF.LAYOUT,
            '显示模式',
            '双列同时显示本机与打印机；单列只保留打印机文件列表，方便批量管理',
            texts=['双列（本地 + 打印机）', '单列（仅打印机）'],
            parent=appearance,
        )
        appearance.addSettingCard(self.paneCard)
        layout.addWidget(appearance)

        # 连接
        connection = SettingCardGroup('连接与安全', container)
        self.rememberCard = SwitchSettingCard(
            FIF.FINGERPRINT,
            '记住访问码',
            '访问码会保存到本机配置文件中（明文），公用电脑请关闭',
            cfg.rememberCode,
            parent=connection,
        )
        connection.addSettingCard(self.rememberCard)

        self.autoConnectCard = SwitchSettingCard(
            FIF.LINK,
            '启动后自动连接打印机',
            '打开应用时自动用上次的 IP 与访问码连接，无需每次点「连接」；需要已保存访问码',
            cfg.autoConnect,
            parent=connection,
        )
        connection.addSettingCard(self.autoConnectCard)

        self.mqttCard = SwitchSettingCard(
            FIF.IOT,
            '打印机状态监控',
            '通过 MQTT（8883）读取进度、温度等实时数据，需要打印机开启局域网模式',
            cfg.mqttEnabled,
            parent=connection,
        )
        connection.addSettingCard(self.mqttCard)
        layout.addWidget(connection)

        for card in (self.rememberCard, self.autoConnectCard, self.mqttCard):
            card.switchButton.setOnText('开')
            card.switchButton.setOffText('关')

        # 传输
        transfer = SettingCardGroup('传输', container)
        self.downloadCard = PushSettingCard(
            '选择文件夹',
            FIF.FOLDER,
            '默认下载目录',
            cfg.get(cfg.downloadDir),
            parent=transfer,
        )
        self.downloadCard.clicked.connect(self._choose_download_dir)
        transfer.addSettingCard(self.downloadCard)

        self.autoRefreshCard = SwitchSettingCard(
            FIF.SYNC,
            '上传后自动刷新远程列表',
            '上传或删除完成后重新读取当前目录',
            cfg.autoRefreshAfterUpload,
            parent=transfer,
        )
        self.autoRefreshCard.switchButton.setOnText('开')
        self.autoRefreshCard.switchButton.setOffText('关')
        transfer.addSettingCard(self.autoRefreshCard)
        layout.addWidget(transfer)

        # 其它
        others = SettingCardGroup('其它', container)
        self.resetCard = PushSettingCard(
            '恢复默认',
            FIF.UPDATE,
            '重置所有设置',
            '清空连接信息与偏好设置，不会删除已下载的文件',
            parent=others,
        )
        self.resetCard.clicked.connect(self._reset_settings)
        others.addSettingCard(self.resetCard)
        layout.addWidget(others)
        layout.addStretch(1)

        scroll.setWidget(container)
        # 透明背景必须用官方方法，手写 QScrollArea 样式会让 viewport 退回浅色底，深色模式下卡片发白
        scroll.enableTransparentBackground()
        outer.addWidget(scroll, 1)

        cfg.mqttEnabled.valueChanged.connect(self._on_mqtt_changed)
        cfg.paneMode.valueChanged.connect(self._on_pane_mode_changed)
        cfg.autoConnect.valueChanged.connect(self._on_auto_connect_changed)
        cfg.rememberCode.valueChanged.connect(self._on_remember_changed)

    # ------------------------------------------------------------------ 事件

    def _on_mqtt_changed(self, enabled: bool) -> None:
        save_config()
        if self._on_mqtt_toggle:
            self._on_mqtt_toggle(enabled)

    def _on_pane_mode_changed(self, mode: int) -> None:
        save_config()
        if self._on_view_mode_changed:
            self._on_view_mode_changed(mode)

    def _on_remember_changed(self, enabled: bool) -> None:
        """关闭「记住访问码」时立刻清掉已保存的明文访问码。"""
        if not enabled:
            cfg.set(cfg.accessCode, '')
        save_config()

    def _on_auto_connect_changed(self, enabled: bool) -> None:
        save_config()
        if not enabled:
            return
        if not cfg.get(cfg.host):
            InfoBar.warning(
                title='还没有保存打印机地址',
                content='先在「文件管理」页连接一次打印机，地址才会被记住',
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP_RIGHT,
                duration=4000,
                parent=self.window(),
            )
        elif not cfg.get(cfg.rememberCode) or not cfg.get(cfg.accessCode):
            InfoBar.warning(
                title='缺少访问码',
                content='「记住访问码」关闭时无法自动连接，请重新打开并连接一次',
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP_RIGHT,
                duration=4000,
                parent=self.window(),
            )

    def _choose_download_dir(self) -> None:
        current = cfg.get(cfg.downloadDir)
        folder = QFileDialog.getExistingDirectory(self, '选择默认下载目录', current)
        if not folder:
            return
        cfg.set(cfg.downloadDir, folder)
        self.downloadCard.setContent(folder)
        save_config()

    def _reset_settings(self) -> None:
        cfg.set(cfg.host, '')
        cfg.set(cfg.accessCode, '')
        cfg.set(cfg.serial, '')
        cfg.set(cfg.port, 990)
        cfg.set(cfg.rememberCode, True)
        cfg.set(cfg.autoConnect, False)
        cfg.set(cfg.mqttEnabled, True)
        cfg.set(cfg.autoRefreshAfterUpload, True)
        apply_theme(Theme.AUTO)
        save_config()
        self.downloadCard.setContent(cfg.get(cfg.downloadDir))
        InfoBar.success(
            title='已恢复默认',
            content='连接信息与偏好设置已重置',
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=2500,
            parent=self.window(),
        )
