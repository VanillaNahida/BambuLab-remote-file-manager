import os
import unittest

from PyQt6.QtWidgets import QApplication
from qfluentwidgets import Theme, qconfig, setTheme

from src.core.printer import PrinterMonitor
from src.views.status_view import StatusView
from src.widgets.common import file_icon


class ThemeColorTests(unittest.TestCase):
    def test_existing_icons_and_status_text(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        app = QApplication.instance() or QApplication([])
        type(self).app = app
        original = qconfig.themeMode.value
        setTheme(Theme.DARK, save=False)
        page = StatusView(PrinterMonitor())
        page.update_state({'wifi': '-43dBm'})
        page.show()
        labels = [
            page.jobLabel,
            page.wifiValue,
            page.addressValue,
            page.channelValue,
            page.serialValue,
            page.nozzleTile.valueLabel,
            page.bedTile.valueLabel,
            page.speedTile.valueLabel,
        ]
        icons = [file_icon('folder', True), file_icon('test.gcode')]
        try:
            for theme in (Theme.DARK, Theme.LIGHT, Theme.DARK):
                setTheme(theme, save=False, lazy=True)
                app.processEvents()
                expected = 255 if theme == Theme.DARK else 0
                for label in labels:
                    self.assertEqual(label.palette().windowText().color().lightness(), expected)
                for icon in icons:
                    image = icon.pixmap(20, 20).toImage()
                    pixels = [image.pixelColor(x, y) for x in range(20) for y in range(20)]
                    self.assertEqual(max(pixels, key=lambda pixel: pixel.alpha()).lightness(), expected)
        finally:
            page.close()
            setTheme(original, save=False)
