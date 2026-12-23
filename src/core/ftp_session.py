"""浏览用的 FTP 会话：所有阻塞操作都在独立线程里串行执行，界面不被卡住。"""

from __future__ import annotations

from threading import Event

from PyQt6.QtCore import QMetaObject, QObject, Qt, QThread, QTimer, pyqtSignal, pyqtSlot

from src.core.ftp_client import (
    BambuFtpClient,
    BambuFtpError,
    RetryExhausted,
    TransferCancelled,
    is_disconnect,
    join_remote,
    normalize_remote,
)
from src.utils.logger import get_logger

logger = get_logger('ftp.session')


class FtpSession(QObject):
    """界面层通过 emit 内部信号把任务投递到会话线程，结果再以信号回到界面线程。"""

    # 对界面公开的结果信号
    connected = pyqtSignal(dict)  # {host, port, serial}
    connectFailed = pyqtSignal(str)
    disconnected = pyqtSignal()
    listed = pyqtSignal(str, list)  # path, [entry dict]
    listFailed = pyqtSignal(str, str)
    operationFinished = pyqtSignal(str, object)  # kind, payload
    operationFailed = pyqtSignal(str, str)
    busyChanged = pyqtSignal(bool)

    # 内部任务信号（跨线程排队）
    _connectRequested = pyqtSignal(str, int, str)
    _disconnectRequested = pyqtSignal()
    _listRequested = pyqtSignal(str)
    _mkdirRequested = pyqtSignal(str, str)
    _renameRequested = pyqtSignal(str, str)
    _deleteRequested = pyqtSignal(list)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._client: BambuFtpClient | None = None
        self.host = ''
        self.port = 990

        self._cancel = Event()
        self._heartbeat = QTimer(self)
        self._heartbeat.setInterval(30000)
        self._heartbeat.timeout.connect(self._check_connection)
        self._thread = QThread()
        self._thread.setObjectName('bambu-ftp-browse')
        self.moveToThread(self._thread)

        self._connectRequested.connect(self._on_connect)
        self._disconnectRequested.connect(self._on_disconnect)
        self._listRequested.connect(self._on_list)
        self._mkdirRequested.connect(self._on_mkdir)
        self._renameRequested.connect(self._on_rename)
        self._deleteRequested.connect(self._on_delete)

        self._thread.start()

    # ------------------------------------------------------------ 界面调用入口

    def connect_to(self, host: str, port: int, access_code: str) -> None:
        self._connectRequested.emit(host.strip(), int(port), access_code.strip())

    def disconnect(self) -> None:
        self._cancel.set()
        self._disconnectRequested.emit()

    def list_dir(self, path: str) -> None:
        self._listRequested.emit(normalize_remote(path))

    def create_folder(self, parent: str, name: str) -> None:
        self._mkdirRequested.emit(normalize_remote(parent), name)

    def rename(self, path: str, new_name: str) -> None:
        self._renameRequested.emit(normalize_remote(path), new_name)

    def delete(self, entries: list[dict]) -> None:
        self._deleteRequested.emit(list(entries))

    def shutdown(self) -> None:
        self._cancel.set()
        if not self._thread.isRunning():
            return
        try:
            QMetaObject.invokeMethod(self, '_close_client', Qt.ConnectionType.BlockingQueuedConnection)
        except Exception:
            pass
        self._thread.quit()
        self._thread.wait(3000)

    # ------------------------------------------------------------ 线程内实现

    @pyqtSlot()
    def _close_client(self) -> None:
        self._heartbeat.stop()
        if self._client is not None:
            self._client.close()
            self._client = None

    @pyqtSlot(str, int, str)
    def _on_connect(self, host: str, port: int, access_code: str) -> None:
        self.busyChanged.emit(True)
        self._close_client()
        logger.info('正在连接打印机 %s:%s ...', host, port)
        client = BambuFtpClient(host, access_code, port)
        client.cancel = self._cancel
        try:
            client.connect()
        except TransferCancelled:
            self.busyChanged.emit(False)
            return
        except BambuFtpError as exc:
            logger.warning('连接失败：%s', exc)
            self.connectFailed.emit(str(exc))
            self.busyChanged.emit(False)
            return
        except Exception as exc:  # 兜底，避免线程静默退出
            logger.exception('连接异常')
            self.connectFailed.emit(f'连接异常：{exc}')
            self.busyChanged.emit(False)
            return

        self._client = client
        self._heartbeat.start()
        self.host, self.port = host, port
        logger.info('已连接 %s，设备序列号 %s', host, client.serial or '未知')
        self.connected.emit({'host': host, 'port': port, 'serial': client.serial})
        self.busyChanged.emit(False)

    @pyqtSlot()
    def _on_disconnect(self) -> None:
        if self._client is not None:
            logger.info('断开打印机连接')
        self._close_client()
        self._cancel.clear()
        self.disconnected.emit()

    @pyqtSlot(str)
    def _on_list(self, path: str) -> None:
        if self._client is None:
            return
        try:
            entries = self._client.list_dir(path)
        except TransferCancelled:
            return
        except BambuFtpError as exc:
            logger.warning('读取目录 %s 失败：%s', path, exc)
            self._handle_broken(exc)
            self.listFailed.emit(path, str(exc))
            return
        except Exception as exc:
            logger.exception('读取目录异常')
            self.listFailed.emit(path, f'读取目录失败：{exc}')
            return
        self.listed.emit(path, [entry.as_dict() for entry in entries])

    @pyqtSlot(str, str)
    def _on_mkdir(self, parent: str, name: str) -> None:
        if self._client is None:
            self.operationFailed.emit('mkdir', '尚未连接打印机')
            return
        target = join_remote(parent, name)
        try:
            self._client.mkdir(target)
        except Exception as exc:
            if isinstance(exc, TransferCancelled):
                return
            self._handle_broken(exc)
            self.operationFailed.emit('mkdir', str(exc) or '连接中断，请刷新目录确认操作结果')
            return
        logger.info('新建目录 %s', target)
        self.operationFinished.emit('mkdir', target)

    @pyqtSlot(str, str)
    def _on_rename(self, path: str, new_name: str) -> None:
        if self._client is None:
            self.operationFailed.emit('rename', '尚未连接打印机')
            return
        parent = path.rsplit('/', 1)[0] or '/'
        target = join_remote(parent, new_name)
        try:
            self._client.rename(path, target)
        except Exception as exc:
            if isinstance(exc, TransferCancelled):
                return
            self._handle_broken(exc)
            self.operationFailed.emit('rename', str(exc) or '连接中断，请刷新目录确认操作结果')
            return
        logger.info('重命名 %s → %s', path, target)
        self.operationFinished.emit('rename', target)

    @pyqtSlot(list)
    def _on_delete(self, entries: list) -> None:
        if self._client is None:
            self.operationFailed.emit('delete', '尚未连接打印机')
            return
        removed = 0
        try:
            for entry in entries:
                removed += self._client.remove_path(entry['path'], bool(entry.get('is_dir')))
        except Exception as exc:
            logger.warning('删除失败：%s', exc)
            if isinstance(exc, TransferCancelled):
                return
            self._handle_broken(exc)
            self.operationFailed.emit('delete', str(exc) or '连接中断，请刷新目录确认操作结果')
            return
        logger.info('已删除 %s 项（含 %s 个文件）', len(entries), removed)
        self.operationFinished.emit('delete', removed)

    @pyqtSlot()
    def _check_connection(self) -> None:
        if self._client is None:
            return
        try:
            self._client.check_connection()
        except TransferCancelled:
            return
        except Exception as exc:
            logger.warning('FTPS 心跳失败：%s', exc)
            self._close_client()
            self.disconnected.emit()
            self.connectFailed.emit(str(exc))

    def _handle_broken(self, exc: Exception) -> None:
        if isinstance(exc, RetryExhausted):
            self._close_client()
            self.disconnected.emit()
        elif is_disconnect(exc) and self._client:
            # 删除、改名的执行结果未知，丢弃旧连接，避免重复执行。
            self._client.close()
