"""应用配置：统一走 qfluentwidgets 的 QConfig，落地到本机配置文件。"""

from __future__ import annotations

import os
from pathlib import Path

from qfluentwidgets import ConfigItem, OptionsConfigItem, OptionsValidator, QConfig, Theme, qconfig

from src.utils.helpers import default_download_dir


def config_dir() -> Path:
    base = os.environ.get('LOCALAPPDATA') or os.environ.get('XDG_CONFIG_HOME')
    root = Path(base) if base else Path.home() / '.config'
    return root / 'BambuA1FileManager'


def config_file() -> Path:
    return config_dir() / 'config.json'


class Config(QConfig):
    """打印机连接信息 + 本地偏好。"""

    host = ConfigItem('Printer', 'Host', '')
    accessCode = ConfigItem('Printer', 'AccessCode', '')
    port = ConfigItem('Printer', 'Port', 990)
    serial = ConfigItem('Printer', 'Serial', '')
    rememberCode = ConfigItem('Printer', 'RememberCode', True)
    mqttEnabled = ConfigItem('Printer', 'MqttEnabled', True)
    # 启动后自动用上次的 IP / 访问码连接
    autoConnect = ConfigItem('Printer', 'AutoConnect', False)

    downloadDir = ConfigItem('Local', 'DownloadDir', '')
    autoRefreshAfterUpload = ConfigItem('View', 'AutoRefreshAfterUpload', True)

    # 0 = 双列（本地 + 打印机），1 = 单列（仅打印机）
    paneMode = OptionsConfigItem('View', 'PaneMode', 0, OptionsValidator([0, 1]))

    # 主题沿用 QConfig 自带的 themeMode（不能覆盖，否则 setTheme 找不到同一个配置项）


cfg = Config()


def load_config() -> Config:
    """载入配置；文件损坏时静默回到默认值。"""
    config_dir().mkdir(parents=True, exist_ok=True)
    # 先设置缺省值，已有配置中的显式选择会在加载时覆盖它。
    cfg.set(cfg.themeMode, Theme.AUTO, save=False)
    try:
        qconfig.load(str(config_file()), cfg)
    except Exception:
        pass
    if not cfg.get(cfg.downloadDir):
        cfg.set(cfg.downloadDir, default_download_dir())
    return cfg


def save_config() -> None:
    try:
        config_dir().mkdir(parents=True, exist_ok=True)
        qconfig.save()
    except Exception:
        pass
