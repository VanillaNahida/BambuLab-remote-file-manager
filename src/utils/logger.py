"""日志总线：把 logging 记录同时送到文件与控制台，并广播给界面。"""

from __future__ import annotations

import logging
import os
import re
from datetime import date, datetime
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal


def log_dir() -> Path:
    base = os.environ.get('LOCALAPPDATA') or os.environ.get('XDG_DATA_HOME')
    root = Path(base) if base else Path.home() / '.local' / 'share'
    return root / 'BambuA1FileManager' / 'logs'


def log_file() -> Path:
    return log_dir() / 'app.log'


MAX_BYTES = 10 * 1024 * 1024
MAX_FILES = 100
_ARCHIVE = re.compile(r'app(?:-\d{4}-\d{2}-\d{2}\.\d+\.log|\.log\.\d+)')
_SERIAL = re.compile(
    r"""(?i)((?:序列号|\bserial(?:[ _-]?number)?\b|\bsn\b)["']?\s*[:：=]?\s*["']?|\bdevice/)[a-z0-9_-]{4,}"""
)


def mask_serials(text: str) -> str:
    return _SERIAL.sub(r'\g<1>***', text)


class DailySizeHandler(logging.Handler):
    """按本地日期和实际 UTF-8 字节数归档，app.log 始终为当前文件。"""

    def __init__(self, path: Path):
        super().__init__()
        self.path = path
        self._prune()

    def _prune(self) -> None:
        archives = [p for p in self.path.parent.iterdir() if _ARCHIVE.fullmatch(p.name) and p.is_file()]
        archives.sort(key=lambda p: p.stat().st_mtime_ns, reverse=True)
        for old in archives[MAX_FILES - 1:]:
            try:
                old.unlink(missing_ok=True)
            except OSError:
                continue

    def _rotate(self, day: date) -> None:
        index = 1
        while True:
            archive = self.path.with_name(f'app-{day}.{index:03d}.log')
            if not archive.exists():
                break
            index += 1
        self.path.rename(archive)
        self._prune()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            data = (self.format(record) + '\n').encode('utf-8', 'backslashreplace')
            while data:
                if self.path.exists():
                    stat = self.path.stat()
                    day = datetime.fromtimestamp(stat.st_mtime).date()
                    if stat.st_size and (day != date.today() or stat.st_size + len(data) > MAX_BYTES):
                        self._rotate(day)
                # 极长的单条消息按 UTF-8 字符边界拆分。
                end = min(len(data), MAX_BYTES)
                while end < len(data) and data[end] & 0xC0 == 0x80:
                    end -= 1
                with self.path.open('ab') as stream:
                    stream.write(data[:end])
                data = data[end:]
        except Exception:
            self.handleError(record)


class LogBus(QObject):
    """界面订阅该信号即可实时显示日志。跨线程 emit 由 Qt 自动排队到主线程。"""

    message = pyqtSignal(str, str)  # level, text


bus = LogBus()


class _QtLogHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            bus.message.emit(record.levelname, self.format(record))
        except Exception:  # 日志本身不能拖垮程序
            pass


_FORMAT = '%(asctime)s  %(levelname)-7s  %(message)s'


def setup_logging(debug: bool = False) -> logging.Logger:
    """初始化根 logger：滚动文件 + 控制台 + 界面总线。"""
    directory = log_dir()
    directory.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()

    file_handler = DailySizeHandler(log_file())
    file_handler.setFormatter(logging.Formatter(_FORMAT))
    root.addHandler(file_handler)

    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter(_FORMAT))
    root.addHandler(console)

    qt_handler = _QtLogHandler()
    qt_handler.setFormatter(logging.Formatter('%(asctime)s  %(message)s', datefmt='%H:%M:%S'))
    root.addHandler(qt_handler)

    # paho / urllib3 的调试日志过于嘈杂
    logging.getLogger('paho').setLevel(logging.WARNING)
    return root


def get_logger(name: str = 'bambu') -> logging.Logger:
    return logging.getLogger(name)
