import os
import unittest
from unittest.mock import Mock

from PyQt6.QtWidgets import QApplication, QVBoxLayout, QWidget

from src.widgets.transfer_panel import TransferPanel


class TransferPanelTests(unittest.TestCase):
    def test_toggle_reclaims_space(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        app = QApplication.instance() or QApplication([])
        self.app = app
        window = QWidget()
        window.resize(840, 620)
        layout = QVBoxLayout(window)
        browser = QWidget()
        panel = TransferPanel(Mock())
        layout.addWidget(browser, 1)
        layout.addWidget(panel)
        window.show()
        self.addCleanup(window.close)
        app.processEvents()
        expanded = panel.height()
        initial = browser.height()
        for i in range(4):
            panel.btn_toggle.click()
            if i % 2:
                panel._on_tasks_removed([1])
            else:
                panel._on_task_added({'id': 1, 'title': 'test', 'status': 'queued', 'kind': 'upload'})
            app.processEvents()
            self.assertTrue(panel.scroll.isHidden() and panel.emptyLabel.isHidden())
            self.assertEqual(panel.height(), panel.btn_clear.sizeHint().height() + 4)
            self.assertEqual(browser.height() - initial, expanded - panel.height())
            self.assertEqual(panel.y() - browser.geometry().bottom() - 1, layout.spacing())
            panel.btn_toggle.click()
            app.processEvents()
            self.assertEqual(panel.height(), expanded)
            self.assertEqual(panel.scroll.isVisible(), i % 2 == 0)
            self.assertEqual(panel.emptyLabel.isVisible(), i % 2 == 1)
