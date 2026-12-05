"""主窗口：FluentWindow + 导航 + 标题栏主题按钮。"""

from __future__ import annotations

from PyQt6.QtGui import QGuiApplication
from qfluentwidgets import (
    FluentIcon as FIF,
)
from qfluentwidgets import (
    FluentTitleBarButton,
    FluentWindow,
    NavigationItemPosition,
    SystemThemeListener,
    Theme,
    qconfig,
    setTheme,
    toggleTheme,
)

from src import __app_name__
from src.app.config import cfg
from src.app.icon import app_icon
from src.core.ftp_session import FtpSession
from src.core.printer import PrinterMonitor
from src.core.transfer import TransferManager
from src.utils.logger import get_logger
from src.views.about_view import AboutView
from src.views.files_view import FilesView
from src.views.log_view import LogView
from src.views.setting_view import SettingView
from src.views.status_view import StatusView
from src.widgets.common import StatusPill

logger = get_logger('ui.main')


class MainWindow(FluentWindow):
    def __init__(self):
        super().__init__()
        self.session = FtpSession(self)
        self.transfers = TransferManager(self)
        self.monitor = PrinterMonitor(self)

        self.files_view = FilesView(self.session, self.transfers, self.monitor, self)
        self.status_view = StatusView(self.monitor, self.files_view.restart_monitor, self)
        self.log_view = LogView(self)
        self.setting_view = SettingView(
            on_mqtt_toggle=self._on_mqtt_switch,
            on_view_mode_changed=self._on_view_mode_changed,
            parent=self,
        )
        self.about_view = AboutView(self)

        self._init_window()
        self._init_navigation()
        self._init_title_bar()
        self._connect_signals()

        self._theme_listener = SystemThemeListener(self)
        self._theme_listener.systemThemeChanged.connect(self._on_system_theme_changed)
        self._theme_listener.start()
        qconfig.themeChanged.connect(self._refresh_custom_widgets)

        self.status_view.btn_retry.setEnabled(True)

    # ------------------------------------------------------------------ 初始化

    def _init_window(self) -> None:
        self.setWindowTitle(__app_name__)
        self.setWindowIcon(app_icon())
        self.setMinimumSize(1120, 700)
        self.resize(1280, 820)
        # 关闭云母效果：远程桌面 / 显卡合成受限时 mica 会渲染成黑块，纯色背景更稳
        self.setMicaEffectEnabled(False)
        self._center_on_screen()

    def _init_navigation(self) -> None:
        self.addSubInterface(self.files_view, FIF.FOLDER, '文件管理')
        self.addSubInterface(self.status_view, FIF.IOT, '打印机状态')
        self.addSubInterface(self.log_view, FIF.DOCUMENT, '日志', NavigationItemPosition.SCROLL)
        self.addSubInterface(self.setting_view, FIF.SETTING, '设置', NavigationItemPosition.BOTTOM)
        self.addSubInterface(self.about_view, FIF.INFO, '关于', NavigationItemPosition.BOTTOM)

        self.navigationInterface.setExpandWidth(186)
        self.navigationInterface.setMinimumExpandWidth(1000)
        self.navigationInterface.expand(useAni=False)

    def _init_title_bar(self) -> None:
        self.theme_button = FluentTitleBarButton(FIF.BRIGHTNESS, self.titleBar)
        self.theme_button.setFixedSize(46, 32)
        self.theme_button.setToolTip('切换深浅色主题')
        self.theme_button.clicked.connect(self._on_theme_button_clicked)
        self.titleBar.buttonLayout.insertWidget(0, self.theme_button)

    def _connect_signals(self) -> None:
        self.session.connected.connect(self._on_printer_connected)
        self.session.disconnected.connect(self.status_view.reset)
        self.session.connectFailed.connect(lambda _msg: self.status_view.reset())

    # ------------------------------------------------------------------ 事件

    def _on_printer_connected(self, info: dict) -> None:
        address = f'{info.get("host")}:{info.get("port")}'
        self.status_view.set_printer_info(address, info.get('serial') or '')

    def _on_theme_button_clicked(self) -> None:
        toggleTheme(save=False, lazy=True)
        self._sync_theme_config()
        is_dark = cfg.get(cfg.themeMode) is Theme.DARK
        self.theme_button.setToolTip('切换为浅色主题' if is_dark else '切换为深色主题')

    def _sync_theme_config(self) -> None:
        from qfluentwidgets import isDarkTheme

        from src.app.config import save_config

        cfg.set(cfg.themeMode, Theme.DARK if isDarkTheme() else Theme.LIGHT)
        save_config()

    def _on_system_theme_changed(self) -> None:
        if cfg.get(cfg.themeMode) is Theme.AUTO:
            setTheme(Theme.AUTO, lazy=True)

    def _refresh_custom_widgets(self) -> None:
        for pill in self.findChildren(StatusPill):
            pill.update()

    def _on_mqtt_switch(self, enabled: bool) -> None:
        if enabled:
            self.files_view.restart_monitor()
        else:
            self.monitor.stop()
            self.status_view.reset()

    def _on_view_mode_changed(self, mode: int) -> None:
        self.files_view.apply_view_mode(mode)

    # ------------------------------------------------------------------ 布局

    def _center_on_screen(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        self.resize(min(1280, available.width()), min(820, available.height()))
        frame = self.frameGeometry()
        frame.moveCenter(available.center())
        self.move(frame.topLeft())

    # ------------------------------------------------------------------ 退出

    def closeEvent(self, event) -> None:
        try:
            self.files_view.persist_connection_state()
        except Exception:
            logger.exception('退出前保存连接信息失败')
        try:
            self.files_view.shutdown()
        except Exception:
            logger.exception('关闭时停止后台任务失败')
        try:
            self._theme_listener.terminate()
            self._theme_listener.deleteLater()
        except Exception:
            pass
        super().closeEvent(event)
