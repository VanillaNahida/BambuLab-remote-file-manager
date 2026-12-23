import logging
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PyQt6.QtWidgets import QApplication

from src.core.printer import PrinterMonitor
from src.utils.logger import DailySizeHandler
from src.views.log_view import LogView
from src.views.status_view import StatusView

SERIAL = 'ABC123456789XYZ'


class LogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / 'app.log'

    def test_status(self):
        page = StatusView(PrinterMonitor())
        page.set_printer_info('printer', SERIAL)
        self.assertEqual(page.serialValue.toolTip(), '***')
        page.eye.click()
        self.assertEqual(page.serialValue.toolTip(), SERIAL)
        page.eye.click()
        self.assertEqual(page.serialValue.toolTip(), '***')

    def test_privacy(self):
        handler = DailySizeHandler(self.path)
        handler.emit(logging.makeLogRecord({'msg': f'设备序列号 {SERIAL}'}))
        with patch('src.views.log_view.log_file', return_value=self.path):
            page = LogView()
        page._append('INFO', f'MQTT device/{SERIAL}/report')
        page.editor.selectAll()
        copied = page.editor.createMimeDataFromSelection().text()
        self.assertNotIn(SERIAL, copied)
        self.assertEqual(copied.count('***'), 2)
        page.eye.click()
        self.assertEqual(page.editor.toPlainText().count(SERIAL), 2)
        out = self.root / 'export.log'
        with patch('src.views.log_view.QFileDialog') as dialog, patch('src.views.log_view.InfoBar'):
            dialog.return_value.selectedFiles.return_value = [str(out)]
            page._export()
            filename = dialog.return_value.selectFile.call_args.args[0]
            self.assertRegex(filename, r'^打印机日志-\d{8}-\d{6}\.log$')
            self.assertEqual(out.read_text('utf8').count('***'), 2)
            filters = dialog.return_value.setNameFilters.call_args.args[0]
            dialog.return_value.selectedNameFilter.return_value = filters[1]
            page._export()
            self.assertEqual(out.read_text('utf8').count(SERIAL), 2)
        page.eye.click()
        self.assertNotIn(SERIAL, page.editor.toPlainText())
        self.assertIn(SERIAL, self.path.read_text('utf8'))

    @patch('src.utils.logger.MAX_BYTES', 16)
    def test_rotate(self):
        handler = DailySizeHandler(self.path)
        self.path.write_text('old')
        yesterday = time.time() - 86400 * 2
        os.utime(self.path, (yesterday, yesterday))
        handler.emit(logging.makeLogRecord({'msg': 'new'}))
        self.assertEqual(self.path.read_text(), 'new\n')
        handler.emit(logging.makeLogRecord({'msg': '音乐' * 10}))
        files = list(self.root.glob('*.log'))
        self.assertTrue(all(p.stat().st_size <= 16 for p in files))
        self.assertEqual(sum(p.read_text('utf8').count('音') for p in files), 10)

    def test_retention(self):
        extra = self.root / 'personal.log'
        extra.touch()
        for i in range(105):
            (self.root / f'app-2025-01-01.{i}.log').touch()
        handler = DailySizeHandler(self.path)
        handler.emit(logging.makeLogRecord({'msg': 'new'}))
        self.assertTrue(extra.exists())
        self.assertEqual(len(list(self.root.glob('app*.log'))), 100)
