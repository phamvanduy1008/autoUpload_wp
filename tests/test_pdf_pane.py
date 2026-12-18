import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
from auto_upload.ui.pdf_pane import PdfPane
from tests.test_engine import draw, pdf


class PdfPaneTest(unittest.TestCase):
    def test_choose_then_cut(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/"input.pdf"
            with pdf.open() as doc:
                draw(doc.new_page(width=400,height=200), [1,3])
                doc.save(source)
            pane = PdfPane()
            self.addCleanup(pane.close)
            self.assertEqual(len(pane.findChildren(QPushButton)), 2)
            self.assertFalse(pane.cut.isEnabled())
            pane.load(source)
            self.assertFalse(pane.root.exists())
            self.assertEqual(pane.list.count(), 1)
            loop = QEventLoop()
            saved = []
            pane.saved.connect(saved.append)
            pane.saved.connect(loop.quit)
            timer = QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(loop.quit)
            with patch.object(QMessageBox, "warning", side_effect=lambda *_: loop.quit()) as warn:
                timer.start(30000)
                pane.cut.click()
                self.assertFalse(pane.pick.isEnabled())
                loop.exec()
                timer.stop()
                warn.assert_not_called()
            self.assertEqual(saved, [pane.root/"metadata.json"])
            self.assertEqual(pane.list.count(), 2)
            self.assertTrue((pane.root/pane.rows[1]["path"]).exists())
            pane.search.setText("3")
            self.assertTrue(pane.list.item(0).isHidden())
            self.assertEqual(pane.list.currentRow(), 1)
            pane.search.setText("missing")
            self.assertEqual(pane.list.currentRow(), -1)
            pane.mode.setCurrentIndex(0)
            self.assertEqual(pane.list.count(), 1)
            pane.close()
            app.processEvents()
