"""应用入口。

运行：uv run python -m src.main
"""

from __future__ import annotations

import sys

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication
from qfluentwidgets import setFontFamilies

from src import __app_name__
from src.app.config import load_config
from src.app.main_window import MainWindow
from src.app.theme import apply_brand_color, apply_theme
from src.utils.logger import get_logger, setup_logging


def _apply_ui_font() -> None:
    """优先中文界面字体，缺失字形时回退。"""
    families = ['Microsoft YaHei UI', 'Microsoft YaHei', 'PingFang SC', 'Segoe UI']
    setFontFamilies(families, save=False)

    font = QApplication.font()
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    QApplication.setFont(font)


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setOrganizationName('BambuA1FileManager')

    setup_logging()
    logger = get_logger('app')
    logger.info('启动 %s', __app_name__)

    _apply_ui_font()
    load_config()
    apply_brand_color()
    apply_theme()

    window = MainWindow()
    window.show()
    # 等首帧画完再连，避免「连接中」状态卡在窗口出现之前
    QTimer.singleShot(300, window.files_view.auto_connect_on_startup)
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
