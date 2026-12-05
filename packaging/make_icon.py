"""把运行时绘制的应用图标导出成 .ico，供 PyInstaller 使用。

用法：uv run python packaging/make_icon.py [输出路径]
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PyQt6.QtGui import QImage  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from src.app.icon import app_pixmap  # noqa: E402

SIZES = (16, 24, 32, 48, 64, 128, 256)


def png_bytes(size: int) -> bytes:
    """把指定尺寸的图标渲染成 PNG 字节（ICO 允许直接内嵌 PNG）。"""
    image: QImage = app_pixmap(size).toImage()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, 'PNG')
    return bytes(QByteArray(buffer.data()))


def build_ico(path: Path) -> None:
    images = [(size, png_bytes(size)) for size in SIZES]
    header = struct.pack('<HHH', 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b''
    payload = b''
    for size, data in images:
        wh = 0 if size >= 256 else size
        entries += struct.pack('<BBBBHHII', wh, wh, 0, 0, 1, 32, len(data), offset)
        payload += data
        offset += len(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + entries + payload)


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / 'app.ico'
    app = QApplication.instance() or QApplication([])
    build_ico(out)
    print(f'已生成图标 {out}（{out.stat().st_size} 字节）')
    del app
    return 0


if __name__ == '__main__':
    sys.exit(main())
