"""日志总线：把 logging 记录同时送到文件与控制台，并广播给界面。"""

from __future__ import annotations

import logging
import logging.handlers
import os
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal


def log_dir() -> Path:
    base = os.environ.get('LOCALAPPDATA') or os.environ.get('XDG_DATA_HOME')
    root = Path(base) if base else Path.home() / '.local' / 'share'
    return root / 'BambuA1FileManager' / 'logs'


def log_file() -> Path:
    return log_dir() / 'app.log'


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

    file_handler = logging.handlers.RotatingFileHandler(
        log_file(), maxBytes=2 * 1024 * 1024, backupCount=3, encoding='utf-8'
    )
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
