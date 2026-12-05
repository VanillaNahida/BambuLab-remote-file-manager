"""通用小工具：体积/时间格式化、路径处理、本地打开。"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime


def human_size(size: int | float | None) -> str:
    """把字节数格式化成易读字符串。"""
    if size is None:
        return '—'
    try:
        value = float(size)
    except (TypeError, ValueError):
        return '—'
    if value < 0:
        return '—'
    units = ('B', 'KB', 'MB', 'GB', 'TB')
    index = 0
    while value >= 1024 and index < len(units) - 1:
        value /= 1024.0
        index += 1
    if index == 0:
        return f'{int(value)} B'
    return f'{value:.2f} {units[index]}' if value < 100 else f'{value:.1f} {units[index]}'


def human_speed(bytes_per_second: float | None) -> str:
    if not bytes_per_second or bytes_per_second <= 0:
        return '—'
    return human_size(bytes_per_second) + '/s'


def format_timestamp(timestamp: float | None) -> str:
    if not timestamp:
        return '—'
    try:
        return datetime.fromtimestamp(timestamp).strftime('%Y-%m-%d %H:%M')
    except (OverflowError, OSError, ValueError):
        return '—'


def format_duration(seconds: float | int | None) -> str:
    """把秒数格式化为 1:02:03 / 12:34。"""
    if seconds is None:
        return '—'
    total = max(0, int(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f'{hours}:{minutes:02d}:{secs:02d}'
    return f'{minutes}:{secs:02d}'


def open_in_explorer(path: str) -> None:
    """用系统文件管理器打开目录 / 选中文件。"""
    path = os.path.normpath(path)
    if sys.platform.startswith('win'):
        if os.path.isdir(path):
            os.startfile(path)  # noqa: S606 - 打开本地目录，路径来自用户选择
        elif os.path.exists(path):
            subprocess.Popen(['explorer', '/select,', path])
        else:
            os.startfile(os.path.dirname(path) or '.')
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', path if os.path.isdir(path) else os.path.dirname(path)])
    else:
        subprocess.Popen(['xdg-open', path if os.path.isdir(path) else os.path.dirname(path)])


def default_download_dir() -> str:
    """默认下载目录：~/Downloads（不存在则退回用户主目录）。"""
    home = os.path.expanduser('~')
    downloads = os.path.join(home, 'Downloads')
    if os.path.isdir(downloads):
        return downloads
    return home


def ensure_unique_path(path: str) -> str:
    """本地目标重名时追加 (1)、(2)……"""
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    index = 1
    while True:
        candidate = f'{stem} ({index}){ext}'
        if not os.path.exists(candidate):
            return candidate
        index += 1


def elide_text(text: str, max_chars: int = 48) -> str:
    if len(text) <= max_chars:
        return text
    keep = max(8, max_chars // 2)
    return f'{text[:keep]}…{text[-keep:]}'
