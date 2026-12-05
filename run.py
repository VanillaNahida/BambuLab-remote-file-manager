"""便捷启动入口（也供 PyInstaller 打包使用）。

运行：uv run python run.py
"""

from __future__ import annotations

import sys

from src.main import main

if __name__ == '__main__':
    sys.exit(main())
