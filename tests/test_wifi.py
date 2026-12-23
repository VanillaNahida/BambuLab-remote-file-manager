import os
import unittest

from PyQt6.QtWidgets import QApplication
from qfluentwidgets import Theme, qconfig, setTheme

from src.core.printer import PrinterMonitor
from src.views.status_view import StatusView


class WifiTests(unittest.TestCase):
    def test_live_signal(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        app = QApplication.instance() or QApplication([])
        page = StatusView(PrinterMonitor())
        page.resize(960, 720)
        page.show()
        original = qconfig.themeMode.value
        try:
            for theme in (Theme.LIGHT, Theme.DARK):
                setTheme(theme, save=False)
                images = []
                for raw, level in [('-43dBm', 4), ('-65 dBm', 3), ('-75', 2), ('−85dBm', 1), ('', 0)]:
                    page.update_state({'wifi': raw})
                    app.processEvents()
                    self.assertEqual(page.wifiIcon.level, level)
                    self.assertEqual(page.wifiValue.text(), raw or '—')
                    image = page.wifiIcon.grab().toImage()
                    self.assertFalse(image.isNull())
                    self.assertNotIn(image, images)
                    images.append(image)
                page.update_state({'wifi': '-55dBm'})
                page.update_channel_status('offline', '已断开')
                self.assertEqual(page.wifiIcon.level, 0)
                self.assertEqual(page.wifiValue.fullText(), '—')
        finally:
            page.close()
            setTheme(original, save=False)
