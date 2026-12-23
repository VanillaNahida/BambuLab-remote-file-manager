"""文件管理主页面：连接栏 + 本地/打印机双栏 + 传输队列。"""

from __future__ import annotations

import os

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QSplitter, QVBoxLayout, QWidget
from qfluentwidgets import (
    CaptionLabel,
    IconWidget,
    InfoBar,
    InfoBarPosition,
    LineEdit,
    MessageBox,
    PasswordLineEdit,
    PrimaryPushButton,
    PushButton,
    SimpleCardWidget,
    SpinBox,
    StrongBodyLabel,
)
from qfluentwidgets import (
    FluentIcon as FIF,
)

from src.app.config import cfg, save_config
from src.app.theme import TEXT_SECONDARY
from src.core.ftp_session import FtpSession
from src.core.printer import PrinterMonitor
from src.core.transfer import TransferManager
from src.utils.helpers import default_download_dir, elide_text, human_size, open_in_explorer
from src.utils.logger import get_logger
from src.views.discovery_dialog import DiscoveryDialog
from src.widgets.common import StatusPill, TextInputDialog
from src.widgets.local_browser import LocalBrowserPane
from src.widgets.remote_browser import RemoteBrowserPane
from src.widgets.transfer_panel import TransferPanel

logger = get_logger('ui.files')


class FilesView(QWidget):
    def __init__(
        self,
        session: FtpSession,
        transfers: TransferManager,
        monitor: PrinterMonitor,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName('filesView')
        self.session = session
        self.transfers = transfers
        self.monitor = monitor

        self._connected = False
        self._remote_path = '/'
        self._serial = ''
        self._credentials: tuple[str, int, str] | None = None
        self._single_column = False
        # 载入配置期间不要反向写盘，否则会把还没回填的访问码清空
        self._restoring = True

        self._build_ui()
        self._connect_signals()
        self._restore_from_config()
        self._restoring = False
        self.apply_view_mode(cfg.get(cfg.paneMode))

    # ------------------------------------------------------------------ 构建

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 16)
        layout.setSpacing(12)

        layout.addWidget(self._build_connection_card())

        self.local = LocalBrowserPane(parent=self)
        self.remote = RemoteBrowserPane(parent=self)
        self.middle = self._build_middle()
        self.transfer_panel = TransferPanel(self.transfers, self)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(10)
        splitter.addWidget(self.local)
        splitter.addWidget(self.middle)
        splitter.addWidget(self.remote)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setStretchFactor(2, 1)
        splitter.setSizes([440, 128, 440])
        splitter.setStyleSheet('QSplitter::handle{background: transparent;}')
        self.splitter = splitter
        layout.addWidget(splitter, 1)
        layout.addWidget(self.transfer_panel, 0)

    def apply_view_mode(self, mode: int) -> None:
        """0 = 双列（本地 + 打印机），1 = 单列（只留打印机文件列表）。"""
        single = int(mode) == 1
        self._single_column = single
        self.local.setVisible(not single)
        self.middle.setVisible(not single)
        if single:
            self.splitter.setSizes([0, 0, 1])
        else:
            self.splitter.setSizes([440, 128, 440])
        self.remote.set_hint_mode(single)

    def _build_connection_card(self) -> SimpleCardWidget:
        card = SimpleCardWidget(self)
        card.setObjectName('connectionCard')
        outer = QVBoxLayout(card)
        outer.setContentsMargins(16, 12, 16, 12)
        outer.setSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(8)

        icon = IconWidget(FIF.IOT, card)
        icon.setFixedSize(20, 20)
        row.addWidget(icon)
        row.addWidget(StrongBodyLabel('拓竹打印机', card))
        row.addSpacing(6)

        self.hostEdit = LineEdit(card)
        self.hostEdit.setPlaceholderText('打印机 IP，例如 192.168.1.100')
        self.hostEdit.setFixedWidth(186)
        self.hostEdit.returnPressed.connect(self._connect)
        row.addWidget(self.hostEdit)

        self.codeEdit = PasswordLineEdit(card)
        self.codeEdit.setPlaceholderText('访问码')
        self.codeEdit.setFixedWidth(132)
        self.codeEdit.returnPressed.connect(self._connect)
        row.addWidget(self.codeEdit)

        self.portSpin = SpinBox(card)
        self.portSpin.setRange(1, 65535)
        self.portSpin.setValue(990)
        self.portSpin.setFixedWidth(148)
        self.portSpin.setToolTip('FTP 端口，拓竹打印机默认 990（隐式 FTPS）')
        row.addWidget(self.portSpin)

        self.btn_discover = PushButton(FIF.SEARCH, '搜索', card)
        self.btn_discover.setFixedSize(78, 33)
        self.btn_discover.setToolTip('自动搜索局域网内的拓竹打印机')
        self.btn_discover.clicked.connect(self._discover_printers)
        row.addWidget(self.btn_discover)

        self.btn_connect = PrimaryPushButton('连接', card)
        self.btn_connect.setFixedSize(88, 33)
        self.btn_connect.clicked.connect(self._toggle_connection)
        row.addWidget(self.btn_connect)

        self.pill = StatusPill('未连接', 'idle', card)
        row.addWidget(self.pill)
        row.addStretch(1)
        outer.addLayout(row)

        self.hintLabel = CaptionLabel(
            '访问码请在打印机「设置 → 局域网访问」中查看；把 .gcode、.3mf 上传到打印机后即可在打印机上直接打印',
            card,
        )
        self.hintLabel.setTextColor(*TEXT_SECONDARY)
        outer.addWidget(self.hintLabel)
        return card

    def _build_middle(self) -> QWidget:
        middle = QWidget(self)
        middle.setFixedWidth(128)
        layout = QVBoxLayout(middle)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(10)
        layout.addStretch(1)

        self.btn_upload = PrimaryPushButton(FIF.UP, '上传', middle)
        self.btn_upload.setFixedSize(110, 36)
        self.btn_upload.clicked.connect(lambda: self._upload_paths(self.local.selected_paths()))
        layout.addWidget(self.btn_upload, 0, Qt.AlignmentFlag.AlignHCenter)

        self.btn_download = PushButton(FIF.DOWN, '下载', middle)
        self.btn_download.setFixedSize(110, 36)
        self.btn_download.clicked.connect(lambda: self._download_entries(self.remote.selected_entries()))
        layout.addWidget(self.btn_download, 0, Qt.AlignmentFlag.AlignHCenter)

        self.btn_open_dir = PushButton(FIF.FOLDER, '下载目录', middle)
        self.btn_open_dir.setFixedSize(110, 30)
        self.btn_open_dir.clicked.connect(self._open_download_dir)
        layout.addWidget(self.btn_open_dir, 0, Qt.AlignmentFlag.AlignHCenter)

        layout.addStretch(1)
        self._set_actions_enabled(False)
        return middle

    def _connect_signals(self) -> None:
        self.monitor.retryFailed.connect(self._on_monitor_failed)
        self.session.connected.connect(self._on_connected)
        self.session.connectFailed.connect(self._on_connect_failed)
        self.session.disconnected.connect(self._on_disconnected)
        self.session.listed.connect(self._on_listed)
        self.session.listFailed.connect(self._on_list_failed)
        self.session.operationFinished.connect(self._on_operation_finished)
        self.session.operationFailed.connect(self._on_operation_failed)

        self.transfers.taskFinished.connect(self._on_transfer_finished)

        self.local.uploadRequested.connect(self._upload_paths)
        self.remote.enterRequested.connect(self._enter_remote)
        self.remote.refreshRequested.connect(self._refresh_remote)
        self.remote.downloadRequested.connect(self._download_entries)
        self.remote.deleteRequested.connect(self._delete_entries)
        self.remote.renameRequested.connect(self._rename_entry)
        self.remote.newFolderRequested.connect(self._new_folder)
        self.remote.uploadDropped.connect(self._upload_dropped)
        self.remote.uploadFilesRequested.connect(self._pick_files_to_upload)
        self.remote.uploadFolderRequested.connect(self._pick_folder_to_upload)
        self.remote.openDownloadDirRequested.connect(self._open_download_dir)

        self._shortcut_refresh = QShortcut(QKeySequence('F5'), self)
        self._shortcut_refresh.activated.connect(self._refresh_remote)

        # 改完输入框就落盘，避免「填了但没点连接」导致下次启动空白
        self.hostEdit.editingFinished.connect(self.persist_connection_state)
        self.codeEdit.editingFinished.connect(self.persist_connection_state)
        self.portSpin.valueChanged.connect(lambda _v: self.persist_connection_state())

    def _restore_from_config(self) -> None:
        """把上次的连接信息填回输入框（配置在 main 里已提前载入）。"""
        host = cfg.get(cfg.host) or ''
        port = int(cfg.get(cfg.port) or 990)
        self.hostEdit.setText(host)
        self.portSpin.setValue(port)
        if cfg.get(cfg.rememberCode):
            self.codeEdit.setText(cfg.get(cfg.accessCode) or '')
        if host:
            logger.info('已载入上次的连接信息：%s:%s', host, port)
            self.pill.setToolTip(f'上次连接：{host}:{port}')

    def persist_connection_state(self) -> None:
        """不点「连接」也把当前 IP / 端口 / 访问码写进配置，避免下次启动空白。"""
        if self._restoring:
            return
        host = self.hostEdit.text().strip()
        port = int(self.portSpin.value())
        if host:
            cfg.set(cfg.host, host)
        cfg.set(cfg.port, port)
        if cfg.get(cfg.rememberCode):
            cfg.set(cfg.accessCode, self.codeEdit.text().strip())
        else:
            cfg.set(cfg.accessCode, '')
        save_config()

    def auto_connect_on_startup(self) -> bool:
        """设置里开启「启动后自动连接」时，直接连上次的打印机。"""
        if not cfg.get(cfg.autoConnect) or self._connected:
            return False
        host = self.hostEdit.text().strip()
        code = self.codeEdit.text().strip()
        if not host:
            return False
        if not code:
            self._warn('已开启启动自动连接，但配置里没有访问码，请手动填写后连接')
            return False
        logger.info('启动后自动连接 %s', host)
        self._connect()
        return True

    # ------------------------------------------------------------------ 连接

    def _toggle_connection(self) -> None:
        if self._connected:
            self.session.disconnect()
        else:
            self._connect()

    def _connect(self) -> None:
        host = self.hostEdit.text().strip()
        access_code = self.codeEdit.text().strip()
        port = int(self.portSpin.value())
        if not host:
            self._warn('请填写打印机 IP 地址')
            self.hostEdit.setFocus()
            return
        if not access_code:
            self._warn('请填写 8 位访问码（打印机 设置 → 局域网）')
            self.codeEdit.setFocus()
            return

        cfg.set(cfg.host, host)
        cfg.set(cfg.port, port)
        cfg.set(cfg.accessCode, access_code if cfg.get(cfg.rememberCode) else '')
        save_config()

        self._credentials = (host, port, access_code)
        self.btn_connect.setEnabled(False)
        self.btn_connect.setText('连接中…')
        self.pill.set_status('连接中…', 'busy')
        self.session.connect_to(host, port, access_code)

    def _on_connected(self, info: dict) -> None:
        self._connected = True
        self._serial = info.get('serial') or ''
        if self._serial:
            cfg.set(cfg.serial, self._serial)
            save_config()

        self.btn_connect.setEnabled(True)
        self.btn_connect.setText('断开')
        self.pill.set_status('已连接', 'ok')
        self.pill.setToolTip(f'{info.get("host")}:{info.get("port")}')
        self.remote.set_connected(True)
        self._set_actions_enabled(True)

        if self._credentials:
            self.transfers.configure(*self._credentials)
            if cfg.get(cfg.mqttEnabled):
                self.monitor.start(self._credentials[0], self._serial, self._credentials[2])

        self.session.list_dir('/')
        content = f'{info.get("host")}:{info.get("port")}'
        self._toast('success', '连接成功', content)

    def _discover_printers(self) -> None:
        dialog = DiscoveryDialog(self.window(), preferred_host=self.hostEdit.text().strip())
        if not dialog.exec():
            return
        printer = dialog.selected_printer()
        if not printer:
            return
        host = printer.get('host') or ''
        self.hostEdit.setText(host)
        if printer.get('serial'):
            cfg.set(cfg.serial, printer['serial'])
            save_config()
        self.hintLabel.setText(f'已发现打印机（{host}），填写访问码后点击「连接」')
        self.codeEdit.setFocus()
        self._toast('success', '已填入打印机地址', host)

    def _on_monitor_failed(self, message: str) -> None:
        self._toast('warning', 'MQTT 连接失败', message, duration=6000)

    def _on_connect_failed(self, message: str) -> None:
        self._connected = False
        self.btn_connect.setEnabled(True)
        self.btn_connect.setText('连接')
        self.pill.set_status('连接失败', 'err')
        self._toast('error', '连接失败', message, duration=6000)

    def _on_disconnected(self) -> None:
        self._connected = False
        self.btn_connect.setEnabled(True)
        self.btn_connect.setText('连接')
        self.pill.set_status('未连接', 'idle')
        self.remote.set_connected(False)
        self._set_actions_enabled(False)
        self._remote_path = '/'
        self.monitor.stop()
        self.transfers.reset_connection()

    def _set_actions_enabled(self, enabled: bool) -> None:
        self.btn_upload.setEnabled(enabled)
        self.btn_download.setEnabled(enabled)

    # ------------------------------------------------------------------ 远程列表

    def _enter_remote(self, path: str) -> None:
        if not self._connected:
            return
        self.session.list_dir(path)

    def _refresh_remote(self) -> None:
        if self._connected:
            self.session.list_dir(self._remote_path)

    def _on_listed(self, path: str, entries: list) -> None:
        self._remote_path = path
        self.remote.set_entries(path, entries)

    def _on_list_failed(self, path: str, message: str) -> None:
        logger.warning('读取 %s 失败：%s', path, message)
        self._toast('error', '读取目录失败', message, duration=5000)

    # ------------------------------------------------------------------ 上传 / 下载

    def _upload_paths(self, paths: list, origin: str = 'local') -> None:
        if not self._connected:
            self._warn('请先连接打印机')
            return
        if not paths:
            if origin == 'local':
                self._warn('请先在左侧选择要上传的文件或文件夹')
            return

        remote_dir = self.remote.current_path() or '/'
        added = 0
        for path in paths:
            if self.transfers.enqueue_upload(path, remote_dir) is not None:
                added += 1
        if added:
            self._toast('success', '已加入上传队列', f'{added} 项 → {remote_dir}')
        else:
            self._warn('选中的路径不存在')

    def _upload_dropped(self, paths: list) -> None:
        """外部文件拖入打印机面板：先确认，再入队。"""
        if not self._connected:
            self._warn('请先连接打印机')
            return
        files = [path for path in paths if os.path.isfile(path)]
        folders = [path for path in paths if os.path.isdir(path)]
        if not files and not folders:
            return

        remote_dir = self.remote.current_path() or '/'
        if folders:
            parts = []
            if files:
                parts.append(f'{len(files)} 个文件')
            parts.append(f'{len(folders)} 个文件夹')
            desc = '、'.join(parts)
        else:
            desc = f'{len(files)} 个文件'

        box = MessageBox('确认上传', f'是否上传 {desc}到打印机 {remote_dir}？', self.window())
        box.yesButton.setText('上传')
        box.cancelButton.setText('取消')
        if not box.exec():
            return
        self._upload_paths(paths, origin='drop')

    def _pick_files_to_upload(self) -> None:
        if not self._connected:
            self._warn('请先连接打印机')
            return
        start_dir = self.local.current_dir() or os.path.expanduser('~')
        files, _ = QFileDialog.getOpenFileNames(self, '选择要上传的文件', start_dir)
        if files:
            self._upload_paths(files, origin='dialog')

    def _pick_folder_to_upload(self) -> None:
        if not self._connected:
            self._warn('请先连接打印机')
            return
        start_dir = self.local.current_dir() or os.path.expanduser('~')
        folder = QFileDialog.getExistingDirectory(self, '选择要上传的文件夹', start_dir)
        if folder:
            self._upload_paths([folder], origin='dialog')

    def _download_entries(self, entries: list) -> None:
        if not self._connected:
            self._warn('请先连接打印机')
            return
        if not entries:
            self._warn('请先在右侧选择要下载的文件或文件夹')
            return

        target_dir = cfg.get(cfg.downloadDir) or default_download_dir()
        try:
            os.makedirs(target_dir, exist_ok=True)
        except OSError as exc:
            self._toast('error', '下载目录不可用', str(exc))
            return

        added = 0
        total = 0
        for entry in entries:
            if self.transfers.enqueue_download(entry, target_dir) is not None:
                added += 1
                total += int(entry.get('size') or 0)
        if added:
            size_text = f' · {human_size(total)}' if total else ''
            folder_name = os.path.basename(target_dir) or target_dir
            self._toast('success', '已加入下载队列', f'{added} 项{size_text} → {folder_name}')

    def _open_download_dir(self) -> None:
        target_dir = cfg.get(cfg.downloadDir) or default_download_dir()
        os.makedirs(target_dir, exist_ok=True)
        open_in_explorer(target_dir)

    # ------------------------------------------------------------------ 远程操作

    def _delete_entries(self, entries: list) -> None:
        if not entries:
            return
        names = '、'.join(entry['name'] for entry in entries[:3])
        if len(entries) > 3:
            names += f' 等 {len(entries)} 项'
        box = MessageBox('删除确认', f'确定删除 {names} 吗？\n\n删除后无法恢复。', self.window())
        box.yesButton.setText('删除')
        box.cancelButton.setText('取消')
        if not box.exec():
            return
        if self.transfers.enqueue_delete(entries) is not None:
            self._toast('info', '正在删除', names)

    def _rename_entry(self, entry: dict) -> None:
        dialog = TextInputDialog(
            '重命名',
            placeholder='新的名称',
            default=entry['name'],
            hint='不能包含 / 和 \\ 字符',
            parent=self.window(),
        )
        if not dialog.exec():
            return
        new_name = dialog.value()
        if not new_name or new_name == entry['name']:
            return
        self.session.rename(entry['path'], new_name)

    def _new_folder(self) -> None:
        if not self._connected:
            return
        dialog = TextInputDialog(
            '新建文件夹',
            placeholder='文件夹名称',
            hint=f'将创建在 {self.remote.current_path()}',
            parent=self.window(),
        )
        if not dialog.exec():
            return
        name = dialog.value()
        if name:
            self.session.create_folder(self.remote.current_path(), name)

    def _on_operation_finished(self, kind: str, payload) -> None:
        if kind == 'mkdir':
            self._toast('success', '已创建文件夹', str(payload))
        elif kind == 'rename':
            self._toast('success', '已重命名', str(payload).rsplit('/', 1)[-1])
        elif kind == 'delete':
            self._toast('success', '已删除', f'{payload} 个文件')
        self._refresh_remote()

    def _on_operation_failed(self, kind: str, message: str) -> None:
        title = {'mkdir': '新建文件夹失败', 'rename': '重命名失败', 'delete': '删除失败'}.get(kind, '操作失败')
        self._toast('error', title, message, duration=5000)

    # ------------------------------------------------------------------ 传输回调

    def _on_transfer_finished(self, snapshot: dict) -> None:
        status = snapshot.get('status')
        kind = snapshot.get('kind')
        title = snapshot.get('title') or ''

        if status == 'failed':
            self._toast('error', '传输失败', f'{title}：{snapshot.get("error")}', duration=6000)
        elif status == 'done':
            if kind in ('upload', 'delete') and cfg.get(cfg.autoRefreshAfterUpload):
                self._refresh_remote()
            if self.transfers.pending_count() == 0 and kind == 'download':
                bar = self._toast('success', '下载完成', f'{elide_text(title, 26)} 已保存', duration=6000)
                if bar is not None:
                    button = PushButton('打开', self)
                    button.clicked.connect(lambda: open_in_explorer(snapshot.get('local') or ''))
                    if hasattr(bar, 'addWidget'):
                        bar.addWidget(button)

    # ------------------------------------------------------------------ 工具

    def _toast(self, level: str, title: str, content: str, duration: int = 3000):
        parent = self.window()
        factory = {
            'success': InfoBar.success,
            'error': InfoBar.error,
            'warning': InfoBar.warning,
            'info': InfoBar.info,
        }.get(level, InfoBar.info)
        return factory(
            title=title,
            content=content,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=duration,
            parent=parent,
        )

    def _warn(self, message: str) -> None:
        self._toast('warning', '提示', message)

    # ------------------------------------------------------------------ 生命周期

    def restart_monitor(self) -> None:
        if self._connected and self._credentials and self._serial and cfg.get(cfg.mqttEnabled):
            self.monitor.start(self._credentials[0], self._serial, self._credentials[2])

    def shutdown(self) -> None:
        self.monitor.stop()
        self.session.shutdown()
        self.transfers.shutdown()
