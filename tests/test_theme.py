import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PyQt6.QtTest import QSignalSpy
from PyQt6.QtWidgets import QApplication
from qfluentwidgets import SystemThemeListener, Theme, qconfig

from src.app.config import load_config
from src.app.main_window import MainWindow
from src.app.theme import apply_theme
from src.views.setting_view import SettingView


class ThemeTests(unittest.TestCase):
    def test_theme_switching(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        app = QApplication.instance() or QApplication([])
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch('src.app.config.config_dir', return_value=Path(tmp)),
            patch('qfluentwidgets.common.config.darkdetect.theme', return_value='Dark') as system,
            patch('src.views.setting_view.InfoBar'),
        ):
            load_config()
            apply_theme()
            page = SettingView()
            page.show()
            app.processEvents()
            combo = page.themeCard.comboBox
            self.assertEqual(combo.currentText(), '跟随系统')
            self.assertIs(qconfig.theme, Theme.DARK)
            dark = combo.styleSheet().strip()
            finished = QSignalSpy(qconfig.themeChangedFinished)
            combo.setCurrentText('浅色')
            app.processEvents()
            self.assertEqual(len(finished), 1)
            self.assertIs(qconfig.theme, Theme.LIGHT)
            self.assertNotEqual(combo.styleSheet().strip(), dark)
            MainWindow._on_theme_button_clicked(Mock())
            app.processEvents()
            self.assertEqual(len(finished), 2)
            self.assertEqual(combo.currentText(), '深色')
            self.assertEqual(combo.styleSheet().strip(), dark)
            path = Path(tmp) / 'config.json'
            self.assertEqual(json.loads(path.read_text('utf8'))['QFluentWidgets']['ThemeMode'], 'Dark')
            combo.setCurrentText('跟随系统')
            listener = SystemThemeListener()
            listener.systemThemeChanged.connect(lambda: MainWindow._on_system_theme_changed(Mock()))
            system.return_value = 'Light'
            listener._onThemeChanged('Light')
            app.processEvents()
            self.assertIs(qconfig.theme, Theme.LIGHT)
            self.assertNotEqual(combo.styleSheet().strip(), dark)
            combo.setCurrentText('深色')
            self.assertEqual(combo.styleSheet().strip(), dark)
            page._reset_settings()
            self.assertEqual(combo.currentText(), '跟随系统')
            self.assertIs(qconfig.theme, Theme.LIGHT)
            self.assertEqual(json.loads(path.read_text('utf8'))['QFluentWidgets']['ThemeMode'], 'Auto')
            page.close()
