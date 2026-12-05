"""一键打包 Windows exe（PyInstaller）。

用法：
    uv run python packaging/build.py             # 单文件 exe（默认）
    uv run python packaging/build.py --onedir    # 目录版，启动更快
    uv run python packaging/build.py --console   # 保留控制台，方便看报错

产物：dist/拓竹文件管理器.exe
版本资源：packaging/version_info.txt（作者 VanillaNahida，版本 1.0.0.0）
图标：packaging/app.ico（由 src.app.icon 运行时绘制导出，缺失时自动生成）
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGING = ROOT / 'packaging'
APP_NAME = '拓竹文件管理器'


def ensure_icon() -> Path:
    icon = PACKAGING / 'app.ico'
    if icon.exists() and icon.stat().st_size > 0:
        return icon
    subprocess.run([sys.executable, str(PACKAGING / 'make_icon.py'), str(icon)], check=True, cwd=ROOT)
    return icon


def build(onedir: bool, console: bool) -> Path:
    if shutil.which('pyinstaller') is None and not _has_module('PyInstaller'):
        raise SystemExit('未安装 PyInstaller，请先执行：uv add --dev pyinstaller')

    icon = ensure_icon()
    args = [
        sys.executable,
        '-m',
        'PyInstaller',
        '--noconfirm',
        '--clean',
        # 不压 UPX：本机 PATH 里带 UPX 时，PyInstaller 会压缩 libssl 等 DLL，
        # 压过的 OpenSSL 会签名失效 / 初始化失败（实测报 _ssl DLL load failed）
        '--noupx',
        '--onefile' if not onedir else '--onedir',
        '--console' if console else '--windowed',
        '--name',
        APP_NAME,
        '--icon',
        str(icon),
        '--version-file',
        str(PACKAGING / 'version_info.txt'),
        # qfluentwidgets 的 qss / 图片资源不在 .py 里，必须整包收集
        '--collect-all',
        'qfluentwidgets',
        '--hidden-import',
        'paho.mqtt.client',
        '--exclude-module',
        'tkinter',
        'run.py',
    ]
    print('正在打包：', ' '.join(args[3:]))
    # 关键：把当前 Python 自带的 DLLs 目录放到 PATH 最前面。
    # 本机 PATH 里有 Git / Anaconda / PHP / MySQL 各自的 libssl-3-x64.dll，
    # PyInstaller 按 PATH 找依赖，会错误收进这些版本，运行时报
    # "ImportError: DLL load failed while importing _ssl: 找不到指定的程序"。
    env = os.environ.copy()
    python_dlls = Path(sys.base_prefix) / 'DLLs'
    if python_dlls.is_dir():
        env['PATH'] = str(python_dlls) + os.pathsep + env.get('PATH', '')
    subprocess.run(args, check=True, cwd=ROOT, env=env)

    target = ROOT / 'dist' / (APP_NAME if onedir else f'{APP_NAME}.exe')
    if not target.exists():
        raise SystemExit(f'打包结束但没有找到产物：{target}')
    return target


def _has_module(name: str) -> bool:
    try:
        __import__(name)
    except ImportError:
        return False
    return True


def main() -> int:
    onedir = '--onedir' in sys.argv
    console = '--console' in sys.argv
    target = build(onedir, console)
    if target.is_dir():
        size = sum(p.stat().st_size for p in target.rglob('*') if p.is_file())
        print(f'✅ 打包完成：{target}（目录合计 {size / 1024 / 1024:.1f} MB）')
    else:
        print(f'✅ 打包完成：{target}（{target.stat().st_size / 1024 / 1024:.1f} MB）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
