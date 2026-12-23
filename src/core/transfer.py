"""传输队列：单线程串行执行上传 / 下载 / 删除，带进度、速率与取消。"""

from __future__ import annotations

import itertools
import os
import posixpath
import queue
import threading
import time
from dataclasses import dataclass, field

from PyQt6.QtCore import QObject, pyqtSignal

from src.core.ftp_client import (
    BambuFtpClient,
    BambuFtpError,
    TransferCancelled,
    join_remote,
    normalize_remote,
)
from src.utils.helpers import ensure_unique_path
from src.utils.logger import get_logger

logger = get_logger('ftp.transfer')

KIND_UPLOAD = 'upload'
KIND_DOWNLOAD = 'download'
KIND_DELETE = 'delete'

STATUS_QUEUED = 'queued'
STATUS_RUNNING = 'running'
STATUS_DONE = 'done'
STATUS_FAILED = 'failed'
STATUS_CANCELLED = 'cancelled'


@dataclass
class TransferTask:
    id: int
    kind: str
    title: str
    remote: str
    local: str
    is_dir: bool = False
    total: int = 0
    done: int = 0
    status: str = STATUS_QUEUED
    phase: str = '排队中'
    error: str = ''
    speed: float = 0.0
    items_done: int = 0
    items_total: int = 0
    started_at: float = 0.0
    finished_at: float = 0.0
    cancel: threading.Event = field(default_factory=threading.Event, repr=False)
    _last_emit: float = field(default=0.0, repr=False)
    _last_time: float = field(default=0.0, repr=False)
    _last_done: int = field(default=0, repr=False)

    def snapshot(self) -> dict:
        return {
            'id': self.id,
            'kind': self.kind,
            'title': self.title,
            'remote': self.remote,
            'local': self.local,
            'is_dir': self.is_dir,
            'total': self.total,
            'done': self.done,
            'status': self.status,
            'phase': self.phase,
            'error': self.error,
            'speed': self.speed,
            'items_done': self.items_done,
            'items_total': self.items_total,
        }


class TransferManager(QObject):
    taskAdded = pyqtSignal(dict)
    taskUpdated = pyqtSignal(dict)
    taskFinished = pyqtSignal(dict)
    tasksRemoved = pyqtSignal(list)
    queueLengthChanged = pyqtSignal(int)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._tasks: dict[int, TransferTask] = {}
        self._order: list[int] = []
        self._seq = itertools.count(1)
        self._queue: queue.Queue = queue.Queue()
        self._stop = object()
        self._reset = object()
        self._cfg_lock = threading.Lock()
        self._cfg: tuple[str, int, str] | None = None
        self._ftp: BambuFtpClient | None = None
        self._thread = threading.Thread(target=self._worker, name='bambu-transfer', daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------ 配置

    def configure(self, host: str, port: int, access_code: str) -> None:
        with self._cfg_lock:
            self._cfg = (host.strip(), int(port), access_code.strip())

    def reset_connection(self) -> None:
        """断开打印机后清空连接信息，并让工作线程关掉自用的 FTP 连接。"""
        with self._cfg_lock:
            self._cfg = None
        for task_id in self.active_ids():
            self.cancel(task_id)
        self._queue.put(self._reset)

    # ------------------------------------------------------------------ 入队

    def enqueue_upload(self, local_path: str, remote_dir: str) -> int | None:
        local_path = os.path.abspath(local_path)
        if not os.path.exists(local_path):
            return None
        task = self._new_task(
            KIND_UPLOAD,
            title=os.path.basename(local_path.rstrip('\\/')) or local_path,
            remote=normalize_remote(remote_dir),
            local=local_path,
            is_dir=os.path.isdir(local_path),
        )
        self._submit(task)
        return task.id

    def enqueue_download(self, entry: dict, local_dir: str) -> int | None:
        name = entry.get('name') or posixpath.basename(entry.get('path', ''))
        if not name:
            return None
        remote = normalize_remote(entry.get('path', ''))
        target = os.path.join(local_dir, name)
        is_dir = bool(entry.get('is_dir'))
        if not is_dir:
            target = ensure_unique_path(target)
        task = self._new_task(
            KIND_DOWNLOAD,
            title=name,
            remote=remote,
            local=target,
            is_dir=is_dir,
            total=int(entry.get('size') or 0),
        )
        self._submit(task)
        return task.id

    def enqueue_delete(self, entries: list[dict]) -> int | None:
        if not entries:
            return None
        if len(entries) == 1:
            title = entries[0].get('name') or '删除'
        else:
            title = f'{len(entries)} 个项目'
        task = self._new_task(
            KIND_DELETE,
            title=title,
            remote=normalize_remote(entries[0].get('path', '/')),
            local='',
            is_dir=bool(entries[0].get('is_dir')),
        )
        task.phase = '删除中'
        task._entries = list(entries)
        self._submit(task)
        return task.id

    def _new_task(self, kind: str, **kwargs) -> TransferTask:
        task = TransferTask(id=next(self._seq), kind=kind, **kwargs)
        self._tasks[task.id] = task
        self._order.append(task.id)
        return task

    def _submit(self, task: TransferTask) -> None:
        self.taskAdded.emit(task.snapshot())
        self._queue.put(task)
        self.queueLengthChanged.emit(self.pending_count())

    # ------------------------------------------------------------------ 控制

    def cancel(self, task_id: int) -> None:
        task = self._tasks.get(task_id)
        if task is None or task.status in (STATUS_DONE, STATUS_FAILED, STATUS_CANCELLED):
            return
        task.cancel.set()
        if task.status == STATUS_QUEUED:
            task.status = STATUS_CANCELLED
            task.phase = '已取消'
            self.taskUpdated.emit(task.snapshot())
            self.taskFinished.emit(task.snapshot())

    def clear_finished(self) -> None:
        finished = [
            task_id for task_id in self._order if self._tasks[task_id].status not in (STATUS_QUEUED, STATUS_RUNNING)
        ]
        if not finished:
            return
        for task_id in finished:
            self._tasks.pop(task_id, None)
            if task_id in self._order:
                self._order.remove(task_id)
        self.tasksRemoved.emit(finished)

    def pending_count(self) -> int:
        return sum(1 for task in self._tasks.values() if task.status in (STATUS_QUEUED, STATUS_RUNNING))

    def active_ids(self) -> list[int]:
        return [task.id for task in self._tasks.values() if task.status in (STATUS_QUEUED, STATUS_RUNNING)]

    def shutdown(self) -> None:
        for task in self._tasks.values():
            task.cancel.set()
        self._queue.put(self._stop)
        self._thread.join(timeout=2.0)
        self._close_client()

    # ------------------------------------------------------------------ 工作线程

    def _worker(self) -> None:
        while True:
            task = self._queue.get()
            if task is self._stop:
                break
            if task is self._reset:
                self._close_client()
                continue
            if task.cancel.is_set():
                if task.status != STATUS_CANCELLED:
                    task.status = STATUS_CANCELLED
                    task.phase = '已取消'
                    self.taskUpdated.emit(task.snapshot())
                    self.taskFinished.emit(task.snapshot())
                self.queueLengthChanged.emit(self.pending_count())
                continue
            try:
                self._run_task(task)
            except TransferCancelled:
                task.status = STATUS_CANCELLED
                task.phase = '已取消'
                logger.info('任务已取消：%s', task.title)
                self._close_client()
            except BambuFtpError as exc:
                task.status = STATUS_FAILED
                task.error = str(exc)
                task.phase = '失败'
                logger.warning('传输失败（%s）：%s', task.title, exc)
                self._close_client()
            except Exception as exc:
                task.status = STATUS_FAILED
                task.error = f'{type(exc).__name__}: {exc}'
                task.phase = '失败'
                logger.exception('传输异常：%s', task.title)
                self._close_client()
            else:
                task.status = STATUS_DONE
                task.phase = '已完成'
                task.done = task.total or task.done
                logger.info('任务完成：%s', task.title)
            finally:
                task.finished_at = time.monotonic()
                task.cancel.set()  # 让仍在回调里的进度停止推进
                self.taskUpdated.emit(task.snapshot())
                self.taskFinished.emit(task.snapshot())
                self.queueLengthChanged.emit(self.pending_count())

    def _run_task(self, task: TransferTask) -> None:
        task.status = STATUS_RUNNING
        task.started_at = time.monotonic()
        task._last_time = task.started_at
        task._last_done = 0
        task.phase = '准备中'
        self._emit(task, force=True)

        if task.kind == KIND_UPLOAD:
            self._do_upload(task)
        elif task.kind == KIND_DOWNLOAD:
            self._do_download(task)
        elif task.kind == KIND_DELETE:
            self._do_delete(task)
        else:
            raise BambuFtpError(f'未知任务类型：{task.kind}')

    # ------------------------------------------------------------- 客户端管理

    def _client(self, task: TransferTask) -> BambuFtpClient:
        with self._cfg_lock:
            cfg = self._cfg
        if cfg is None:
            raise BambuFtpError('尚未连接打印机')
        if self._ftp is not None:
            current = (self._ftp.host, self._ftp.port, self._ftp.access_code)
            if current != cfg:
                self._close_client()
        if self._ftp is None:
            host, port, access_code = cfg
            client = BambuFtpClient(host, access_code, port)
            client.cancel = task.cancel
            client.connect()
            self._ftp = client
        self._ftp.cancel = task.cancel
        return self._ftp

    def _close_client(self) -> None:
        if self._ftp is not None:
            self._ftp.close()
            self._ftp = None

    # ------------------------------------------------------------------ 上传

    def _do_upload(self, task: TransferTask) -> None:
        client = self._client(task)
        remote_dir = normalize_remote(task.remote)
        if not task.is_dir:
            task.phase = '上传中'
            task.total = os.path.getsize(task.local)
            task.items_total = 1
            self._emit(task, force=True)
            remote_path = join_remote(remote_dir, os.path.basename(task.local))
            client.upload_file(task.local, remote_path, self._progress_cb(task))
            task.items_done = 1
            task.done = task.total
            return

        task.phase = '扫描目录'
        self._emit(task, force=True)
        files: list[tuple[str, str, int]] = []  # local, relative, size
        dirs: list[str] = []
        for root, _dirnames, filenames in os.walk(task.local):
            rel_root = os.path.relpath(root, task.local)
            if rel_root != '.':
                dirs.append(rel_root)
            for filename in filenames:
                full = os.path.join(root, filename)
                try:
                    size = os.path.getsize(full)
                except OSError:
                    size = 0
                files.append((full, os.path.join(rel_root, filename), size))
            if task.cancel.is_set():
                raise TransferCancelled

        task.total = sum(item[2] for item in files)
        task.items_total = len(files)
        task.phase = '上传中'
        self._emit(task, force=True)

        base = join_remote(remote_dir, os.path.basename(task.local.rstrip('\\/')))
        client.ensure_remote_dir(base)
        for rel in dirs:
            client.ensure_remote_dir(join_remote(base, rel.replace('\\', '/')))

        for local_file, rel_file, _size in files:
            if task.cancel.is_set():
                raise TransferCancelled
            remote_file = join_remote(base, rel_file.replace('\\', '/'))
            client.upload_file(local_file, remote_file, self._progress_cb(task))
            task.items_done += 1
            self._emit(task, force=True)

    # ------------------------------------------------------------------ 下载

    def _do_download(self, task: TransferTask) -> None:
        client = self._client(task)
        if not task.is_dir:
            task.phase = '下载中'
            task.items_total = 1
            task.total = task.total or (client.size_of(task.remote) or 0)
            self._emit(task, force=True)
            client.download_file(task.remote, task.local, self._progress_cb(task), task.total)
            task.items_done = 1
            return

        task.phase = '统计文件'
        self._emit(task, force=True)
        remote_files = client.walk_remote(task.remote)
        task.total = sum(entry.size for entry in remote_files)
        task.items_total = len(remote_files)
        task.phase = '下载中'
        self._emit(task, force=True)

        base_local = task.local
        os.makedirs(base_local, exist_ok=True)
        for entry in remote_files:
            if task.cancel.is_set():
                raise TransferCancelled
            rel = entry.path[len(normalize_remote(task.remote)) :].lstrip('/')
            local_file = os.path.join(base_local, *rel.split('/'))
            client.download_file(entry.path, local_file, self._progress_cb(task), entry.size)
            task.items_done += 1
            self._emit(task, force=True)

    # ------------------------------------------------------------------ 删除

    def _do_delete(self, task: TransferTask) -> None:
        client = self._client(task)
        entries: list[dict] = getattr(task, '_entries', [])
        task.items_total = len(entries)
        task.phase = '删除中'
        task.total = 0
        self._emit(task, force=True)

        def on_item(count: int) -> None:
            if task.cancel.is_set():
                raise TransferCancelled
            task.items_done = count

        for entry in entries:
            if task.cancel.is_set():
                raise TransferCancelled
            client.remove_path(entry['path'], bool(entry.get('is_dir')), on_item)
            task.done += 1
            self._emit(task, force=True)
        task.phase = '已删除'

    # ------------------------------------------------------------------ 进度

    def _progress_cb(self, task: TransferTask):
        base = task.done

        def callback(chunk: int, done: int, total: int) -> None:
            if task.cancel.is_set():
                raise TransferCancelled
            task.done = base + done
            if total:
                task.total = max(task.total, total)
            self._emit(task, force=False)

        return callback

    def _emit(self, task: TransferTask, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - task._last_emit < 0.12:
            return
        elapsed = now - task._last_time
        if elapsed > 0.2:
            delta = max(0, task.done - task._last_done)
            instant = delta / elapsed
            task.speed = instant if task.speed <= 0 else task.speed * 0.6 + instant * 0.4
            task._last_done = task.done
            task._last_time = now
        task._last_emit = now
        self.taskUpdated.emit(task.snapshot())
