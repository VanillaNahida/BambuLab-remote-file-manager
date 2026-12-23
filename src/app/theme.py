"""主题：拓竹绿作为品牌色。"""

from __future__ import annotations

from PyQt6.QtWidgets import QHeaderView
from qfluentwidgets import Theme, isDarkTheme, setTheme, setThemeColor

from src.app.config import cfg

# 拓竹官方主色
BRAND_COLOR = '#00AE42'

# 次级文字颜色（浅色, 深色）。深色下必须接近白字，否则黑底上看不清。
TEXT_SECONDARY = ('#5F5F5F', '#E2E2E2')
TEXT_TERTIARY = ('#8A8A8A', '#C4C4C4')


def secondary_color() -> str:
    return TEXT_SECONDARY[1] if isDarkTheme() else TEXT_SECONDARY[0]


def apply_table_header_style(header: QHeaderView) -> None:
    """表头文字跟随主题：深色模式用白字，否则 qss 默认的灰字对比度不够。"""
    color = '#FFFFFF' if isDarkTheme() else '#1A1A1A'
    header.setStyleSheet(
        'QHeaderView{background: transparent;}'
        f'QHeaderView::section{{background: transparent; color: {color};'
        ' border: none; padding-left: 8px;}'
    )


def apply_brand_color(color: str = BRAND_COLOR) -> None:
    setThemeColor(color)


def apply_theme(theme: Theme | None = None) -> None:
    """保存并应用用户选择；启动时省略参数，只读取现有配置。"""
    target = theme if theme is not None else cfg.get(cfg.themeMode)
    setTheme(target, save=theme is not None, lazy=True)
