import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication
from auto_upload.projects import Projects
from auto_upload.ui import catalogue_app as ui
from auto_upload import catalogue_jobs


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.home=self.root/"state"
        self.projects=Projects(self.home)
        self.raw=self.root/"Ảnh hàng mới"
        self.raw.mkdir()
        self.image=self.raw/"Ảnh 1.PNG"
        Image.new("RGB",(90,70),"red").save(self.image)

    def test_named_output_projects(self):
        from auto_upload.photo_store import upload
        from auto_upload.projects import read
        for bad in ("", "..", "../x", "a/b", "a:b", "a.", "photo-library"):
            with self.assertRaises(ValueError):self.projects.create(bad)
        photos=self.projects.create("Hàng mới")
        root=self.root/"output"/"Hàng mới"
        self.assertEqual(Path(photos["index"]),root/"metadata.json")
        upload(self.projects,photos,[self.image])
        entry=read(root/"progress.json")["files"][self.image.name]
        saved=self.projects.paths(photos,self.image.name,entry)[0]
        self.assertTrue(saved.is_relative_to(root))
        self.assertEqual(saved.read_bytes(),self.image.read_bytes())
        with self.assertRaises(ValueError):self.projects.create("Hàng mới","pdf")
        self.assertTrue(saved.is_file())
        other=Projects(self.root/"fresh")
        self.assertEqual(other.register(root/"metadata.json")["kind"],"folder")

    def test_create_pdf_and_reopen(self):
        from auto_upload.ui.project_panel import CreateProject
        from auto_upload.pdf.engine import run,pdf
        from tests.test_engine import draw
        from PySide6.QtWidgets import QMessageBox,QPushButton
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        app=QApplication.instance() or QApplication([])
        settings=QSettings(str(self.root/"test.ini"),QSettings.IniFormat)
        path=self.root/"input.pdf"
        with pdf.open() as doc:
            draw(doc.new_page(width=400,height=200),[1,3])
            doc.save(path)
        def accept(dialog):
            dialog.name.setText("Bảng giá")
            dialog.kind.setCurrentIndex(1)
            return 1
        with patch.object(ui,"QSettings",return_value=settings),patch.object(ui,"APP",self.root), \
             patch.object(ui,"HOME",self.home),patch.object(catalogue_jobs,"HOME",self.home), \
             patch.object(CreateProject,"exec",accept),patch.object(QMessageBox,"warning") as warn:
            w=ui.Manager()
            try:
                next(b for b in w.picker.findChildren(QPushButton) if b.text()=="+ Tạo dự án").click()
                root=self.root/"output"/"Bảng giá"
                self.assertTrue((root/"metadata.json").exists())
                project=w.project
                self.assertEqual(project["kind"],"pdf")
                w.pdf.load(path)
                self.assertEqual(w.pdf.source,root/"source.pdf")
                self.assertEqual(w.pdf.root,root)
                path.unlink()
                run(w.pdf.source,workers=1)
                w.pdf.refresh(images=True)
                self.assertEqual(len(w.items),2)
                self.assertTrue((root/"progress.sqlite").is_file())
                self.assertFalse((root/"output").exists())
                w.activate(w.projects.create("Ảnh"))
                self.assertTrue(w.imports.tabs[0].isHidden())
                w.activate(project)
                self.assertEqual(w.pdf.source,root/"source.pdf")
                self.assertEqual(len(w.pdf.rows),2)
                warn.assert_not_called()
                with pdf.open() as doc:
                    doc.new_page()
                    doc.save(path)
                w.pdf.load(path)
                warn.assert_called_once()
                self.assertEqual(len(w.pdf.rows),2)
            finally:
                w.close()
                app.processEvents()

    def wait_photos(self,w):
        task=w.imports.board.job
        if task:
            self.assertTrue(task.wait(10000))
            QApplication.processEvents()
            self.assertIsNone(w.imports.board.job)
            self.assertFalse(task.error)

    def test_rescan_and_isolation(self):
        a=self.projects.add(self.raw)
        state=self.projects.progress(a,scan=True)
        item=state["files"][self.image.name]
        item["research"]="Đã có nguồn"
        self.projects.sync(a,[],state)
        self.assertEqual(a,Projects(self.home).add(self.raw))
        self.assertEqual(len(list(self.raw.iterdir())),1)
        other=self.root/"Khác"
        other.mkdir()
        second=other/self.image.name
        second.write_bytes(self.image.read_bytes())
        b=self.projects.add(other)
        self.assertNotEqual(a["index"],b["index"])
        self.assertEqual(self.projects.progress(b,scan=True)["files"][second.name]["research"],"Chưa tìm")
        self.assertEqual(self.projects.progress(a,scan=True)["files"][self.image.name]["research"],"Đã có nguồn")
        Image.new("RGB",(130,70),"blue").save(self.image)
        self.assertEqual(self.projects.progress(a,scan=True)["files"][self.image.name]["research"],"Chưa tìm")
        self.image.rename(self.raw/"new.png")
        state=self.projects.progress(a,scan=True)
        self.assertTrue(state["files"][self.image.name]["missing"])
        self.assertFalse(state["files"]["new.png"]["missing"])

    def test_existing_catalogue(self):
        folder=self.root/"output"/"123"
        group=folder/"001"
        group.mkdir(parents=True)
        (folder/"metadata.json").write_text('[{"json_path":"001/0001.json"}]',encoding="utf8")
        (group/"0001.json").write_text('{"Nguồn":{"PDF":"Test.pdf"}}',encoding="utf8")
        a=self.projects.add(group)
        self.assertEqual(a,self.projects.add(folder))
        self.assertEqual(a["kind"],"pdf")
        self.assertEqual(a["name"],"Test")
        self.assertFalse((folder/"progress.json").exists())

    def test_existing_library(self):
        from auto_upload.content.photo_import import images,save_photo
        index=save_photo(self.root/"photo-library",images([self.image]),"Mẫu A","AA","Đỏ","",{},[])
        project=self.projects.add(index.parent)
        self.assertEqual(project["kind"],"library")
        data=self.projects.progress(project)
        meta=json.loads(index.read_text("utf8"))[0]
        item=dict(path=index.parent/meta["json_path"],photo=index.parent/meta["image_path"],
                  sku="AA",valid=False,ok=False,state="Chưa viết",score="—",research="Nhập tay",remote="")
        self.projects.sync(project,[item],data)
        entry=self.projects.progress(project)["files"][meta["image_path"]]
        self.assertFalse(entry["missing"])
        self.assertEqual(entry["sku"],"AA")
        self.assertEqual(entry["record"],meta["json_path"])

    def test_research_resume_and_saved_article(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        app=QApplication.instance() or QApplication([])
        settings=QSettings(str(self.root/"test.ini"),QSettings.IniFormat)
        with patch.object(ui,"QSettings",return_value=settings),patch.object(ui,"APP",self.root), \
             patch.object(ui,"HOME",self.home),patch.object(catalogue_jobs,"HOME",self.home), \
             patch.object(ui,"QMessageBox") as box:
            w=ui.Manager()
            entry=w.projects.add(self.raw)
            w.activate(entry)
            self.wait_photos(w)
            w.open_photo_file(self.image.name)
            photo=w.imports.photo
            report=dict(label=dict(name="Hộp",code="TEST",facts=["Màu đỏ"],uncertainty=""),
                        sources=[dict(text="Nắp đỏ",links=[])],warning="")
            photo.show_result(report)
            photo.researched.emit(report,"")
            w.close()
            app.processEvents()
            w=ui.Manager()
            try:
                self.assertEqual(w.project,entry)
                w.file_panel.resume()
                photo=w.imports.photo
                self.assertEqual(photo.name.text(),"Hộp")
                self.assertEqual(photo.report,report)
                photo.confirm.click()
                photo.save.click()
                self.assertEqual(w.current()["sku"],"TEST")
                product=w.items[0]
                self.assertEqual(product["research"],"Đã có nguồn")
                product.update(valid=True,ok=True,state="Đã duyệt",score="15/19")
                w.sync_project()
                progress=json.loads(w.projects.progress_path(entry).read_text("utf8"))
                result=progress["files"][self.image.name]
                self.assertTrue(result["written"] and result["approved"])
                self.assertEqual(result["seo"],"15/19")
                box.warning.assert_not_called()
            finally:
                w.close()
                app.processEvents()

    def test_import_tabs(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        app=QApplication.instance() or QApplication([])
        settings=QSettings(str(self.root/"test.ini"),QSettings.IniFormat)
        second=self.raw/"Ảnh 2.png"
        Image.new("RGB",(80,100),"blue").save(second)
        with patch.object(ui,"QSettings",return_value=settings),patch.object(ui,"APP",self.root), \
             patch.object(ui,"HOME",self.home),patch.object(catalogue_jobs,"HOME",self.home), \
             patch.object(ui,"QMessageBox") as box:
            w=ui.Manager()
            try:
                w.activate(w.projects.add(self.raw))
                self.wait_photos(w)
                w.page(0)
                photo=w.imports.photo
                self.assertEqual(photo.selector.count(),2)
                self.assertIsNone(photo.origin)
                self.assertEqual(w.imports.board.current(),self.image.name)
                w.page(1)
                self.assertEqual(len(w.visible),2)
                w.mark(True)
                self.assertFalse(w.picked())
                w.table.setCurrentCell(1,3)
                w.preview()
                self.assertEqual(photo.origin["file"],second.name)
                photo.name.setText("Mẫu xanh")
                photo.sku.setText("MODEL-B")
                photo.notes.setPlainText("Màu xanh")
                photo.confirm.click()
                photo.save.click()
                self.assertEqual(len(w.visible),2)
                self.assertEqual(len(w.items),1)
                board=w.imports.board
                board.filter_by(4)
                board.mark(True)
                self.assertEqual(len(board.checked),1)
                with patch("PySide6.QtWidgets.QMessageBox.question",return_value=16384):
                    board.trash()
                self.assertFalse(w.items)
                board.filter_by(7)
                board.mark(True)
                board.trash()
                self.assertEqual(len(w.items),1)
                board.filter_by(0)
                w.page(2)
                self.assertEqual(len(w.visible),1)
                w.page(0)
                w.choose_photo_name(second.name)
                self.assertEqual(photo.sku.text(),"MODEL-B")
                self.assertFalse(photo.run.isEnabled())
                extra=self.root/"test.png"
                Image.new("RGB",(30,30),"yellow").save(extra)
                photo.load([extra])
                self.assertEqual(photo.selector.count(),3)
                self.assertTrue(photo.run.isEnabled())
                w.page(1)
                self.assertEqual(len(w.visible),3)
                self.assertEqual(len(list(self.raw.iterdir())),2)
                w.close()
                app.processEvents()
                w=ui.Manager()
                w.page(1)
                self.assertEqual(len(w.visible),3)
                w.imports.photo.library_root=self.root/"library"
                w.project=None
                w.imports.photo.load([extra,second])
                self.assertEqual(len(w.imports.photo.photos),2)
                w.page(1)
                self.assertEqual(len(w.visible),1)
                self.assertEqual(w.rows[0]["name"],"test")
                box.warning.assert_not_called()
            finally:
                w.close()
                app.processEvents()

    def test_switch_all_tabs(self):
        from auto_upload.content.photo_import import images, save_photo
        from auto_upload.ui.product_links import ProductLinks
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        app=QApplication.instance() or QApplication([])
        settings=QSettings(str(self.root/"test.ini"),QSettings.IniFormat)
        with patch.object(ui,"QSettings",return_value=settings),patch.object(ui,"APP",self.root), \
             patch.object(ui,"HOME",self.home),patch.object(catalogue_jobs,"HOME",self.home), \
             patch.object(ui,"QMessageBox") as box:
            w=ui.Manager()
            try:
                projects=[]
                for name in ("A","B"):
                    index=save_photo(self.root/name,images([self.image]),name,"shared","Màu đỏ","",{},[])
                    projects.append(w.projects.register(index))
                raw=w.projects.add(self.raw)
                w.store.remember(dict(sku="shared",status="draft",id=1,name="Online"))
                w.store.remember(dict(sku="unrelated",status="draft",id=2,name="Other"))
                w.activate(projects[0])
                w.store.log("shared","Viết AI","Dự án A")
                w.page(1)
                w.query.setText("A")
                w.mark(True)
                w.page(2)
                w.review.filter.setCurrentIndex(3)
                w.page(5)
                w.picker.show_projects()
                w.picker.choose(1)
                self.assertEqual(w.project,projects[1])
                self.assertFalse(w.selected)
                self.assertEqual(w.query.text(),"")
                w.page(0)
                w.imports.board.details()
                self.assertEqual(w.imports.photo.name.text(),"B")
                w.imports.dialog.reject()
                w.page(1)
                self.assertEqual(w.current()["name"],"B")
                self.assertEqual(w.gen_log.table.rowCount(),0)
                w.page(6)
                self.assertIsNone(w.review.current())
                self.assertEqual(w.review.filter.currentIndex(),0)
                w.page(2)
                self.assertEqual(w.current()["name"],"B")
                dlg=ProductLinks(w.store,{"shared":"B"},set(),project_only=True)
                self.assertEqual(len(dlg.records),1)
                dlg.close()
                w.store.log("shared","Viết AI","Dự án B")
                w.page(3)
                self.assertEqual(w.report.rowCount(),1)
                self.assertEqual(w.report.item(0,4).text(),"Dự án B")
                w.activate(raw)
                self.wait_photos(w)
                w.page(0)
                self.assertEqual(w.imports.board.current(),self.image.name)
                self.assertFalse(w.imports.photo.name.text())
                w.page(1)
                self.assertEqual(len(w.visible),1)
                w.page(2)
                self.assertFalse(w.rows)
                w.page(3)
                self.assertEqual(w.report.rowCount(),0)
                w.activate(projects[0])
                w.page(3)
                self.assertEqual(w.report.rowCount(),1)
                self.assertEqual(w.report.item(0,4).text(),"Dự án A")
                self.assertEqual(w.gen_log.table.item(0,3).text(),"Dự án A")
                box.warning.assert_not_called()
            finally:
                w.close()
                app.processEvents()
