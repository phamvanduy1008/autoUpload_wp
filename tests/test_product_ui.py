import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from auto_upload.ui import catalogue_app as ui


class ProductViewTest(unittest.TestCase):
    def test_groups_preview_and_publish_boundary(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        app=QApplication.instance() or QApplication([])
        with patch.object(ui,"APP",Path("nonexistent-test-root")), patch.object(ui,"HOME",Path("nonexistent-test-root")), patch.object(ui,"QMessageBox"), patch.object(ui,"Registry"), patch.object(ui,"QSettings") as settings, \
             patch.object(ui,"records") as records, patch.object(ui,"read",return_value={}), \
             patch.object(ui,"render_preview",return_value=("Generated article","SEO report")), \
             patch.object(ui,"article_for",return_value={"content":{"requires_review":False}}), \
             patch.object(ui,"audit",return_value={"checks":{"title":True},"main_words":1060}):
            settings.return_value.value.return_value=""
            ui.Registry.return_value.remote.return_value={}
            ui.Registry.return_value.prices.return_value={}
            ui.Registry.return_value.indexed_products.side_effect=lambda *_:iter(records.return_value)
            records.return_value=[(Path(f"test-{i}.json"),{"Mã sản phẩm":str(i),
                "Tiêu đề bảng":group,"Nhóm hàng":"Small","Tên sản phẩm":"Name"})
                for i,group in enumerate(["A","B","A"])]
            w=ui.Manager()
            try:
                w.index=Path("test.json")
                w.reload()
                w.page(1)
                self.assertTrue(all(b.isHidden() for b in w.web_buttons))
                self.assertEqual(len(w.cards),3)
                w.cards[1][1].click()
                self.assertEqual(w.visible,[0,2])
                w.mark(True)
                w.cards[2][1].click()
                w.mark(True)
                self.assertEqual([r["sku"] for r in w.picked()],["1"])
                self.assertEqual(len(w.selected),3)
                w.job=SimpleNamespace(job="Viết AI")
                w.first_written=None
                w.update_status(1,"1","Đã viết")
                w.job=None
                self.assertIn("Generated article",w.info.toPlainText())
                with patch.object(w,"launch") as launch:
                    w.action("Đồng bộ")
                    launch.assert_not_called()
                    w.page(2)
                    self.assertEqual(len(w.visible),1)
                    w.action("Đồng bộ")
                    self.assertEqual(len(launch.call_args.args[1]),1)
                    launch.reset_mock()
                    w.public_button.click()
                    launch.assert_not_called()
                    row=w.picked()[0]
                    row.update(pid=12,remote="draft")
                    ui.QMessageBox.return_value.exec.return_value=ui.QMessageBox.No
                    w.public_button.click()
                    launch.assert_not_called()
                    ui.QMessageBox.return_value.exec.return_value=ui.QMessageBox.Yes
                    w.public_button.click()
                    launch.assert_called_once_with("Đăng ngay",[row])
                    launch.reset_mock()
                    row.update(pid=None,remote="",price=100,valid=True)
                    ui.QMessageBox.question.return_value=ui.QMessageBox.Yes
                    w.draft_button.click()
                    launch.assert_called_once_with("Lưu nháp",[row])
                w.page(1)
                self.assertEqual(w.visible,[1])
                w.mark(False)
                self.assertFalse(w.picked())
            finally:
                w.job=None
                w.close()
                app.processEvents()
