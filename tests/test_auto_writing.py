import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from auto_upload.automation import digest, reuse, save, sidecar
from auto_upload.job_queue import AUTO_WRITE, WritingQueue, auto_write_rows
from auto_upload.ui.desktop_worker import Jobs
from tests.test_automation import example


class AutoWritingTest(unittest.TestCase):
    def test_selects_in_order_and_protects_approved_articles(self):
        base = dict(valid=False, ok=False, error="", duplicate=False, group="Nhóm A")
        rows = [
            dict(base, sku="1"),
            dict(base, sku="2", valid=True, error="Lỗi API", group="Nhóm B"),
            dict(base, sku="3", valid=True),
            dict(base, sku="4", valid=True, error="Lỗi API", ok=True),
            dict(base, sku="5", duplicate=True),
            dict(base, sku=""),
        ]
        selected = auto_write_rows(rows)
        self.assertEqual([(row["sku"],row["retry_article"]) for row in selected],
                         [("1",False),("2",True)])
        self.assertEqual([row["sku"] for row in auto_write_rows(rows,"Nhóm A")],["1"])
        self.assertEqual([row["sku"] for row in auto_write_rows(rows,"Nhóm B")],["2"])
        self.assertFalse(auto_write_rows(rows,"Nhóm khác"))

    def test_rechecks_saved_article_and_reuses_failed_queue_row(self):
        with TemporaryDirectory() as temp, sqlite3.connect(":memory:") as db:
            path = Path(temp)/"1.json"
            product = {"Mã sản phẩm":"1"}
            path.write_text(json.dumps(product),"utf8")
            sidecar(path).write_text(json.dumps({"source":digest(product),"content":example()}),"utf8")
            worker = Jobs(AUTO_WRITE,[],"","","model")
            worker.store = Mock()
            worker.store.approved.return_value = {}
            worker.client = worker.rate = None
            row = dict(sku="1",path=path,source=digest(product),valid=True,retry_article=True)
            queue = WritingQueue(db)
            task = queue.enqueue("test",AUTO_WRITE,[row])[0]
            queue.transition(task["queue_id"],"failed")
            self.assertEqual(queue.enqueue("test",AUTO_WRITE,[row])[0]["queue_id"],task["queue_id"])
            with patch("auto_upload.ui.desktop_worker.generate",return_value="Đã viết") as generate:
                worker.process(task)
                self.assertTrue(generate.call_args.args[5])
                generate.reset_mock()
                worker.process(dict(task,before=None))
                generate.assert_not_called()

    def test_corrupt_local_article_is_archived_and_does_not_block_generation(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)/"1.json"
            broken = b"{unfinished"
            sidecar(path).write_bytes(broken)
            product = {"Mã sản phẩm":"1"}
            self.assertFalse(reuse(path,product,Path(temp),"key",False))
            with patch("auto_upload.ui.article_preview.export"):
                save(path,product,{"content":example()})
            self.assertEqual(json.loads(sidecar(path).read_text("utf8"))["source"],digest(product))
            backup, = (path.parent/"1_versions").glob("*.invalid.json")
            self.assertEqual(backup.read_bytes(),broken)

    def test_reconcile_preserves_newer_rewrite_and_history(self):
        with TemporaryDirectory() as temp, sqlite3.connect(":memory:") as db:
            row=dict(sku="1",path=Path(temp)/"1.json",source="A",valid=False)
            queue=WritingQueue(db)
            failed=queue.enqueue("a","Viết AI",[row])[0]
            queue.transition(failed["queue_id"],"failed","old error")
            sidecar(row["path"]).write_text("{}","utf8")
            row.update(valid=True,ok=False)
            queue.enqueue("a","Viết lại",[row])
            queue.enqueue("b","Viết AI",[row])
            queue.reconcile("a",[row])
            self.assertEqual([job for job,*_ in queue.recoverable("a")],["Viết lại"])
            self.assertEqual(len(list(queue.recoverable("b"))),1)
            self.assertEqual(db.execute("SELECT state,message FROM writing_queue WHERE id=1").fetchone(),
                             ("superseded","old error"))

    def test_options_persist_and_filter_in_catalogue_order(self):
        import os
        from PySide6.QtWidgets import QApplication,QWidget,QComboBox,QLineEdit
        from auto_upload.ui.writing_dialog import WritingDialog
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        app=QApplication.instance() or QApplication([])
        parent=QWidget()
        parent.model=QComboBox()
        parent.model.addItem("test")
        parent.fallbacks=QLineEdit("fallback")
        parent.items=[dict(sku=str(i),stt=i,source="A",valid=False,path=Path(f"{i}.json"),
                           error="Error" if i%2 else "") for i in range(1,9)]
        dialog=WritingDialog(parent,"Group",parent.items)
        self.assertEqual(len(dialog.chosen),5)
        dialog.failed.setChecked(False)
        dialog.repairs.setCurrentIndex(1)
        dialog.backup.setChecked(False)
        self.assertEqual([r["stt"] for r in dialog.chosen],[2,4,6,8])
        with sqlite3.connect(":memory:") as db:
            q=WritingQueue(db)
            q.enqueue("test",AUTO_WRITE,dialog.chosen)
            restored=[row for _,row,_ in q.recoverable("test")]
            self.assertEqual(len(restored),4)
            self.assertTrue(all(not r["use_fallback"] and r["repairs"]==1 for r in restored))
        dialog.missing.setChecked(False)
        self.assertFalse(dialog.submit.isEnabled())
        dialog.close()
        parent.close()
        app.processEvents()
